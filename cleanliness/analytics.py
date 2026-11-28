"""Search, summaries, recurring areas and warnings."""
from collections import Counter, defaultdict
from datetime import date, timedelta

from .insights import rank_hotspots

RECURRING_MIN = 3   # reports at one location within the window
RECURRING_DAYS = 30
OVERDUE_DAYS = 3    # unresolved for longer than this


def search(reports, keyword="", category=None, status=None, location=None):
    word = keyword.strip().casefold()
    return [r for r in reports
            if (not word or word in f"{r.location} {r.description} {r.reporter}".casefold())
            and (not category or r.category == category)
            and (not status or r.status == status)
            and (not location or r.location.casefold() == location.casefold())]


def indicator(average):
    if average < 2.5:
        return "CRITICAL"
    if average < 3.5:
        return "NEEDS ATTENTION"
    return "GOOD"


def is_overdue(report, today=None):
    age = ((today or date.today()) - date.fromisoformat(report.report_date)).days
    return report.status != "Resolved" and age > OVERDUE_DAYS


def location_summary(reports, today=None):
    """One row per location, worst first. 'Recurring' uses the recent window."""
    today = today or date.today()
    cutoff = (today - timedelta(days=RECURRING_DAYS - 1)).isoformat()
    groups = defaultdict(list)
    for r in reports:
        groups[r.location.casefold()].append(r)
    rows = []
    for items in groups.values():
        average = sum(r.rating for r in items) / len(items)
        recent = sum(cutoff <= r.report_date <= today.isoformat() for r in items)
        rows.append({
            "Location": items[0].location,
            "Reports": len(items),
            f"Last {RECURRING_DAYS} days": recent,
            "Unresolved": sum(r.status != "Resolved" for r in items),
            "Avg rating": round(average, 2),
            "Top issue": Counter(r.category for r in items).most_common(1)[0][0],
            "Recurring": "Yes" if recent >= RECURRING_MIN else "No",
            "Condition": indicator(average),
        })
    return sorted(rows, key=lambda row: (row["Avg rating"], -row["Reports"], row["Location"]))


def weekly_trend(reports):
    """[(week start date, report count, average rating)], including empty weeks."""
    weeks = defaultdict(list)
    for r in reports:
        day = date.fromisoformat(r.report_date)
        weeks[day - timedelta(days=day.weekday())].append(r.rating)
    if not weeks:
        return []
    result, current = [], min(weeks)
    while current <= max(weeks):
        ratings = weeks.get(current, [])
        average = sum(ratings) / len(ratings) if ratings else None
        result.append((current.isoformat(), len(ratings), average))
        current += timedelta(days=7)
    return result


def summary(reports, today=None):
    total = len(reports)
    average = sum(r.rating for r in reports) / total if total else 0.0
    resolved = sum(r.status == "Resolved" for r in reports)
    return {
        "total": total,
        "average": round(average, 2),
        "condition": indicator(average) if total else "NO DATA",
        "unresolved": total - resolved,
        "resolution_rate": round(100 * resolved / total, 1) if total else 0.0,
        "overdue": sum(is_overdue(r, today) for r in reports),
        "categories": dict(Counter(r.category for r in reports).most_common()),
    }


def warnings(reports, today=None):
    messages = []
    for r in reports:
        if r.rating == 1 and r.status != "Resolved":
            messages.append(f"CRITICAL: #{r.id} {r.location} is rated 1/5 and unresolved.")
    overdue = [r for r in reports if is_overdue(r, today)]
    if overdue:
        oldest = min(overdue, key=lambda r: r.report_date)
        messages.append(f"OVERDUE: {len(overdue)} reports open over {OVERDUE_DAYS} days "
                        f"(oldest #{oldest.id}, {oldest.report_date}).")
    for row in location_summary(reports, today):
        if row["Recurring"] == "Yes":
            messages.append(f"RECURRING: {row['Location']} has "
                            f"{row[f'Last {RECURRING_DAYS} days']} reports in {RECURRING_DAYS} days.")
    for row in rank_hotspots(reports, today):
        if row["Trend"] == "Worsening" and row["Level"] != "LOW":
            messages.append(f"WORSENING: {row['Location']} is getting dirtier "
                            f"(priority {row['Priority']}, {row['Level']}).")
    return messages
