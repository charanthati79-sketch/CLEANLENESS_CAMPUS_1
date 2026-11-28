"""JSON persistence and bulk CSV import.

Every change is a *transaction*: take the lock, re-read the file (so changes made
by another user, thread or program are never overwritten), apply the change, save
atomically, release the lock.
"""
import csv
import io
import json
import logging
import os
import shutil
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .locking import DEFAULT_TIMEOUT, FileLock
from .log import log_event
from .models import FIELDS, ValidationError, make_report, validate_choice, STATUSES

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "reports.json"
logger = logging.getLogger(__name__)


class Repository:
    def __init__(self, path=DEFAULT_PATH, lock_timeout=DEFAULT_TIMEOUT):
        self.path = Path(path)
        self.warnings = []
        self.reports = []
        self._lock = FileLock(self.path.with_name(self.path.name + ".lock"),
                              timeout=lock_timeout)
        self.load()

    # ---------- reading and writing ----------
    def _backup(self):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = self.path.with_name(f"{self.path.name}.{stamp}.bak")
        shutil.copy2(self.path, target)
        return target.name

    def load(self):
        """Read the data file. Damaged content is backed up, never silently lost."""
        with self._lock:
            self.warnings = []
            self._read()

    def _read(self):
        """Re-read the file. The caller must hold the lock."""
        self.reports = []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, list):
                raise ValueError("top level must be a list")
        except FileNotFoundError:
            self._write()
            log_event(logger, logging.INFO, "storage.created", file=self.path.name)
            return
        except (ValueError, RecursionError):  # bad JSON or bad encoding
            name = self._backup()
            self._write()
            self.warnings.append(f"Data file was corrupted. Saved as {name}; started a new file.")
            log_event(logger, logging.ERROR, "storage.corrupt_file", backup=name)
            return

        seen, errors = set(), []
        for number, item in enumerate(raw, 1):
            try:
                if not isinstance(item, dict):
                    raise ValidationError("record is not an object")
                report = make_report(item.get("id"), item)
                if report.id in seen:
                    raise ValidationError(f"duplicate ID {report.id}")
                seen.add(report.id)
                self.reports.append(report)
            except ValidationError as exc:
                errors.append(f"Record {number} skipped: {exc}")
        if errors:
            name = self._backup()
            self._write()
            self.warnings.extend(errors + [f"Original file kept as {name}."])
            log_event(logger, logging.WARNING, "storage.records_skipped",
                      skipped=len(errors), backup=name)
        log_event(logger, logging.DEBUG, "storage.loaded", reports=len(self.reports))

    def save(self):
        with self._lock:
            self._write()

    def _write(self):
        """Write to a temporary file first, then swap it in (crash safe)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump([r.to_dict() for r in self.reports], file, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)

    @contextmanager
    def _transaction(self):
        """Exclusive access to the freshest data for one read-modify-write."""
        with self._lock:
            self._read()
            yield

    # ---------- operations ----------
    def next_id(self):
        return max((r.id for r in self.reports), default=0) + 1

    def add(self, data):
        try:
            with self._transaction():
                report = make_report(self.next_id(), data)
                self.reports.append(report)
                self._write()
        except ValidationError as exc:
            log_event(logger, logging.INFO, "report.rejected", reason=str(exc))
            raise
        log_event(logger, logging.INFO, "report.added", report_id=report.id,
                  category=report.category, rating=report.rating)
        return report

    def update_status(self, report_id, status):
        status = validate_choice(status, STATUSES, "Status")
        with self._transaction():
            for report in self.reports:
                if report.id == report_id:
                    old, report.status = report.status, status
                    self._write()
                    log_event(logger, logging.INFO, "report.status_changed",
                              report_id=report_id, old=old, new=status)
                    return report
        log_event(logger, logging.INFO, "report.not_found", report_id=report_id)
        raise ValidationError(f"No report with ID {report_id}.")

    def import_csv(self, text):
        """Import CSV text. Returns (number_added, row_errors). IDs are reassigned."""
        required = set(FIELDS) - {"id", "status"}
        added, errors = 0, []
        with self._transaction():
            existing = {self._key(r) for r in self.reports}
            try:
                reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
                headers = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
                missing = required - set(headers)
                if missing:
                    log_event(logger, logging.WARNING, "csv.rejected",
                              missing=sorted(missing))
                    return 0, [f"Missing columns: {', '.join(sorted(missing))}"]
                reader.fieldnames = headers
                for row in reader:
                    line = reader.line_num
                    try:
                        if None in row:
                            raise ValidationError("too many columns")
                        report = make_report(self.next_id(), row)
                        if self._key(report) in existing:
                            raise ValidationError("duplicate of an existing report")
                        existing.add(self._key(report))
                        self.reports.append(report)
                        added += 1
                    except ValidationError as exc:
                        errors.append(f"Line {line}: {exc}")
            except csv.Error as exc:
                errors.append(f"CSV could not be read further: {exc}")
            if added:
                self._write()
        log_event(logger, logging.INFO, "csv.imported", added=added, row_errors=len(errors))
        return added, errors

    @staticmethod
    def _key(r):
        return (r.report_date, r.location.casefold(), r.category,
                r.reporter.casefold(), r.description.casefold())
