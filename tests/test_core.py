from datetime import date

import pytest

from cleanliness import analytics, exports
from cleanliness.models import ValidationError, make_report, validate_date, validate_rating
from cleanliness.storage import Repository

GOOD = {"report_date": "2026-11-01", "location": "main   canteen", "category": "litter",
        "rating": "2", "reporter": "Asha", "description": "Wrappers on floor"}


@pytest.mark.parametrize("value", ["0", "6", "2.5", "abc", "", None, "²"])
def test_bad_rating(value):
    with pytest.raises(ValidationError):
        validate_rating(value)


@pytest.mark.parametrize("value", ["2026-02-30", "26-11-2026", "", "2019-12-31", "2026-11-27"])
def test_bad_date(value):
    with pytest.raises(ValidationError):
        validate_date(value, today=date(2026, 11, 26))


def test_persistence_and_normalising(tmp_path):
    path = tmp_path / "r.json"
    Repository(path).add(GOOD)
    saved = Repository(path).reports[0]
    assert (saved.location, saved.category) == ("Main Canteen", "Litter")


def test_status_update_persists(tmp_path):
    path = tmp_path / "r.json"
    repo = Repository(path)
    repo.add(GOOD)
    repo.update_status(1, "resolved")
    assert Repository(path).reports[0].status == "Resolved"


@pytest.mark.parametrize("content", [b"{broken", b"{}", b"\xff\xfe\x00"])
def test_corrupt_file_is_backed_up(tmp_path, content):
    path = tmp_path / "r.json"
    path.write_bytes(content)
    repo = Repository(path)
    assert repo.reports == [] and repo.warnings
    assert next(tmp_path.glob("*.bak")).read_bytes() == content


def test_bad_record_skipped_original_kept(tmp_path):
    path = tmp_path / "r.json"
    path.write_text('[42, {"id": "x"}]')
    repo = Repository(path)
    assert repo.reports == [] and len(repo.warnings) == 3
    assert list(tmp_path.glob("*.bak"))


def test_import_errors_and_duplicates(tmp_path):
    repo = Repository(tmp_path / "r.json")
    header = "report_date,location,category,rating,reporter,description\n"
    row = "2026-11-01,Library,Litter,3,Asha,Wrappers on floor\n"
    added, errors = repo.import_csv(header + row + row + row.replace(",3,", ",8,"))
    assert added == 1 and len(errors) == 2
    assert repo.import_csv("a,b\n1,2\n")[0] == 0


def test_recurring_and_summary():
    reports = [make_report(i, GOOD) for i in (1, 2, 3)]
    today = date(2026, 11, 26)
    assert analytics.location_summary(reports, today)[0]["Recurring"] == "Yes"
    assert analytics.location_summary(reports, date(2027, 3, 1))[0]["Recurring"] == "No"
    s = analytics.summary(reports, today)
    assert (s["total"], s["average"], s["condition"], s["overdue"]) == (3, 2.0, "CRITICAL", 3)


def test_empty_data(tmp_path):
    assert analytics.summary([])["condition"] == "NO DATA"
    assert analytics.weekly_trend([]) == []
    assert exports.export_all([], tmp_path)


def test_csv_formula_is_neutralised():
    report = make_report(1, {**GOOD, "description": "=SUM(A1:A9)"})
    assert "'=SUM" in exports.to_csv([report])
