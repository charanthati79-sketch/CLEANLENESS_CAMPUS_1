"""Hotspot priority score and trend detection.

Counting reports (what ``analytics.location_summary`` does) treats a rating-1 report
from yesterday the same as a rating-4 report from two months ago. Cleaning crews
need a ranking that answers "where should we go FIRST?", so each location gets a
0-100 priority score built from three explainable parts:

  volume    how much recent dirt evidence there is
            Every report adds ``severity = (5 - rating) / 4`` (0 = spotless, 1 = filthy)
            multiplied by a recency weight ``0.5 ** (age / half_life)``. Evidence is
            squashed with ``1 - exp(-x / scale)`` so the part saturates smoothly.
  severity  how bad the recent reports are on average. A "prior" pseudo-report of
            zero severity shrinks the average, so ONE bad report ranks below a
            repeated problem (a simple Bayesian shrinkage toward "clean").
  backlog   neglect: unresolved dirty reports gain weight as they age (the
            opposite of recency), "In Progress" counts half.

  priority = 100 * (w_volume * volume + w_severity * severity + w_backlog * backlog)

The trend is the least-squares slope of severity over the last few weeks, so the
dashboard can say "getting worse" before the average rating crosses a threshold.
Everything is plain arithmetic with named constants, so every score can be explained.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from math import exp


@dataclass(frozen=True)
class PriorityConfig:
    half_life_days: float = 14.0     # a report's influence halves every 14 days
    evidence_scale: float = 2.0      # volume reaches 63% at 2 "fully dirty" recent reports
    prior_weight: float = 1.0        # pseudo-reports of zero severity (shrinkage)
    backlog_cap_days: int = 30       # unresolved age beyond this adds no extra pressure
    backlog_scale: float = 2.0
    in_progress_factor: float = 0.5  # someone is already working on it
    w_volume: float = 0.45
    w_severity: float = 0.35
    w_backlog: float = 0.20
    high_at: float = 60.0
    medium_at: float = 30.0
    trend_window_days: int = 42
    trend_min_reports: int = 3
    trend_threshold: float = 0.05    # severity change per week that counts as real


DEFAULT_CONFIG = PriorityConfig()


def severity(rating):
    """1 (very dirty) -> 1.0, 5 (very clean) -> 0.0."""
    return (5 - rating) / 4


def _age(report, today):
    return max(0, (today - date.fromisoformat(report.report_date)).days)


def priority_parts(items, today, config=DEFAULT_CONFIG):
    """Return {'volume', 'severity', 'backlog'}: each part's contribution in points (0-100 total)."""
    weight_sum = evidence = pressure = 0.0
    for report in items:
        age, sev = _age(report, today), severity(report.rating)
        weight = 0.5 ** (age / config.half_life_days)
        weight_sum += weight
        evidence += weight * sev
        if report.status != "Resolved":
            factor = config.in_progress_factor if report.status == "In Progress" else 1.0
            pressure += factor * sev * min(age, config.backlog_cap_days) / config.backlog_cap_days
    return {
        "volume": 100 * config.w_volume * (1 - exp(-evidence / config.evidence_scale)),
        "severity": 100 * config.w_severity * evidence / (weight_sum + config.prior_weight),
        "backlog": 100 * config.w_backlog * (1 - exp(-pressure / config.backlog_scale)),
    }


def trend(items, today, config=DEFAULT_CONFIG):
    """Return (label, slope per week). Slope is None when there is too little data."""
    points = [(-_age(r, today) / 7, severity(r.rating)) for r in items
              if _age(r, today) < config.trend_window_days]
    if len(points) < config.trend_min_reports:
        return "Not enough data", None
    mean_x = sum(x for x, _ in points) / len(points)
    mean_y = sum(y for _, y in points) / len(points)
    spread = sum((x - mean_x) ** 2 for x, _ in points)
    if spread < 1e-9:                      # every report on the same day
        return "Not enough data", None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / spread
    if slope > config.trend_threshold:
        return "Worsening", slope
    if slope < -config.trend_threshold:
        return "Improving", slope
    return "Stable", slope


def level(score, config=DEFAULT_CONFIG):
    if score >= config.high_at:
        return "HIGH"
    return "MEDIUM" if score >= config.medium_at else "LOW"


def rank_hotspots(reports, today=None, config=DEFAULT_CONFIG):
    """One row per location, highest priority first."""
    today = today or date.today()
    groups = defaultdict(list)
    for r in reports:
        groups[r.location.casefold()].append(r)
    rows = []
    for items in groups.values():
        parts = priority_parts(items, today, config)
        score = sum(parts.values())
        label, slope = trend(items, today, config)
        main = [f"{name} {round(100 * value / score)}%"
                for name, value in sorted(parts.items(), key=lambda p: -p[1])[:2]
                if score > 0 and value > 0]
        rows.append({
            "Location": items[0].location,
            "Priority": round(score, 1),
            "Level": level(score, config),
            "Trend": label,
            "Trend/week": None if slope is None else round(slope, 3),
            "Unresolved": sum(r.status != "Resolved" for r in items),
            "Main drivers": ", ".join(main) or "none",
        })
    return sorted(rows, key=lambda row: (-row["Priority"], row["Location"]))
