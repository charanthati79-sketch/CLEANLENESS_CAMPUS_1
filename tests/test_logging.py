import json
import logging

import pytest

from cleanliness.log import configure_logging, log_event, reset_logging
from cleanliness.models import ValidationError
from cleanliness.storage import Repository

GOOD = {"report_date": "2026-11-01", "location": "Library", "category": "Litter",
        "rating": "2", "reporter": "SecretName", "description": "Private words here"}


def read_log(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_events_are_json_lines_with_fields(tmp_path):
    log_file = tmp_path / "app.log"
    configure_logging(log_file=log_file, to_stderr=False)
    try:
        repo = Repository(tmp_path / "r.json")
        repo.add(GOOD)
        repo.update_status(1, "Resolved")
        with pytest.raises(ValidationError):
            repo.add({**GOOD, "rating": "9"})
    finally:
        reset_logging()
    events = {e["event"]: e for e in read_log(log_file)}
    assert events["report.added"]["report_id"] == 1
    assert events["report.status_changed"]["new"] == "Resolved"
    assert events["report.rejected"]["level"] == "INFO"
    assert {"ts", "level", "logger", "event"} <= set(events["report.added"])


def test_personal_text_is_never_logged(tmp_path):
    log_file = tmp_path / "app.log"
    configure_logging(log_file=log_file, to_stderr=False)
    try:
        Repository(tmp_path / "r.json").add(GOOD)
    finally:
        reset_logging()
    text = log_file.read_text(encoding="utf-8")
    assert "SecretName" not in text and "Private words" not in text


def test_configure_twice_does_not_duplicate_lines(tmp_path):
    log_file = tmp_path / "app.log"
    try:
        configure_logging(log_file=log_file, to_stderr=False)
        configure_logging(log_file=log_file, to_stderr=False)
        log_event(logging.getLogger("cleanliness.test"), logging.INFO, "once")
    finally:
        reset_logging()
    assert [e["event"] for e in read_log(log_file)] == ["once"]


def test_custom_fields_cannot_overwrite_core_keys(tmp_path):
    log_file = tmp_path / "app.log"
    configure_logging(log_file=log_file, to_stderr=False)
    try:
        log_event(logging.getLogger("cleanliness.test"), logging.INFO, "real", event="fake",
                  note="line1\nline2")
    finally:
        reset_logging()
    (entry,) = read_log(log_file)                  # newline stayed inside one JSON line
    assert entry["event"] == "real" and entry["note"] == "line1\nline2"


def test_unwritable_log_file_does_not_crash(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    try:
        configure_logging(log_file=blocker / "sub" / "app.log", to_stderr=False)
        Repository(tmp_path / "r.json").add(GOOD)
    finally:
        reset_logging()
