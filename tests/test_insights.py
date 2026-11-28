from datetime import date, timedelta

from cleanliness import analytics, exports
from cleanliness.insights import rank_hotspots, severity, trend
from cleanliness.models import make_report

TODAY = date(2026, 11, 26)


def report(i, rating, age=0, location="Library", status="Open"):
    return make_report(i, {
        "report_date": (TODAY - timedelta(days=age)).isoformat(), "location": location,
        "category": "Litter", "rating": rating, "status": status,
        "reporter": "Asha", "description": "Wrappers on floor"})


def score(reports, location="Library"):
    return next(r for r in rank_hotspots(reports, TODAY) if r["Location"] == location)["Priority"]


def test_severity_scale():
    assert (severity(1), severity(3), severity(5)) == (1.0, 0.5, 0.0)


def test_clean_location_scores_zero_and_dirty_one_ranks_first():
    reports = [report(1, 5, location="Clean"), report(2, 1, location="Dirty"),
               report(3, 1, 1, location="Dirty")]
    rows = rank_hotspots(reports, TODAY)
    assert [r["Location"] for r in rows] == ["Dirty", "Clean"]
    assert rows[1]["Priority"] == 0 and rows[1]["Main drivers"] == "none"


def test_scores_stay_between_0_and_100():
    worst = [report(i, 1, age=i % 40) for i in range(1, 200)]
    assert 0 < score(worst) <= 100


def test_recent_problems_outrank_old_ones():
    assert score([report(1, 1, age=0)]) > score([report(1, 1, age=60)])


def test_repeated_problem_outranks_single_report():
    one = score([report(1, 1)])
    three = score([report(i, 1) for i in (1, 2, 3)])
    assert three > one


def test_unresolved_neglect_raises_priority_and_resolved_does_not():
    open_old = score([report(1, 1, age=20)])
    in_progress = score([report(1, 1, age=20, status="In Progress")])
    resolved = score([report(1, 1, age=20, status="Resolved")])
    assert open_old > in_progress > resolved


def test_worsening_improving_and_stable_trends():
    worsening = [report(i, r, age) for i, (r, age) in enumerate([(5, 28), (4, 21), (3, 14), (2, 7), (1, 0)], 1)]
    improving = [report(i, r, age) for i, (r, age) in enumerate([(1, 28), (2, 21), (3, 14), (4, 7), (5, 0)], 1)]
    stable = [report(i, 3, age) for i, age in enumerate([28, 21, 14, 7, 0], 1)]
    assert trend(worsening, TODAY)[0] == "Worsening"
    assert trend(improving, TODAY)[0] == "Improving"
    assert trend(stable, TODAY)[0] == "Stable"


def test_trend_needs_enough_spread_data():
    assert trend([report(1, 1), report(2, 5, 7)], TODAY) == ("Not enough data", None)
    assert trend([report(i, 1) for i in (1, 2, 3)], TODAY) == ("Not enough data", None)  # same day
    assert trend([report(1, 1, 200), report(2, 2, 190), report(3, 3, 180)], TODAY)[0] == "Not enough data"


def test_worsening_hotspot_raises_a_warning():
    reports = [report(i, r, age) for i, (r, age) in enumerate([(4, 21), (3, 14), (2, 7), (1, 0)], 1)]
    assert any(w.startswith("WORSENING: Library") for w in analytics.warnings(reports, TODAY))


def test_empty_data_and_markdown_section():
    assert rank_hotspots([]) == []
    assert "Priority hotspots" in exports.to_markdown([report(1, 1)])
