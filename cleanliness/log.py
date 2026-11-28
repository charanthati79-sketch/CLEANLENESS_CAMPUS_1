"""Structured (JSON-lines) logging for monitoring.

Library modules only call ``log_event``. The entry points (cli.py, app.py) call
``configure_logging()`` once; it is safe to call again (Streamlit re-runs the
script on every click).

Environment variables
    CAMPUS_LOG_LEVEL   DEBUG | INFO (default) | WARNING | ERROR
    CAMPUS_LOG_FILE    path of the log file (default: logs/campus.log)
    CAMPUS_LOG_STDERR  set to 1 to also print log lines to the terminal

Privacy: events record IDs, counts and timings, never reporter names or
free-text descriptions.
"""
import json
import logging
import os
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

ROOT_NAME = "cleanliness"
DEFAULT_LOG_FILE = Path(__file__).resolve().parent.parent / "logs" / "campus.log"
_MARK = "_campus_handler"
_current_key = None


class JsonFormatter(logging.Formatter):
    """One JSON object per line: easy to grep, ship or load into a log tool."""

    def format(self, record):
        stamp = datetime.fromtimestamp(record.created, timezone.utc)
        entry = {"ts": stamp.isoformat(timespec="milliseconds"),
                 "level": record.levelname,
                 "logger": record.name,
                 "event": record.getMessage()}
        for key, value in getattr(record, "fields", {}).items():
            entry.setdefault(key, value)     # custom fields never overwrite core keys
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str, ensure_ascii=False)


def log_event(logger, level, event, /, **fields):
    """Log a named event with machine-readable fields."""
    logger.log(level, event, extra={"fields": fields})


def _remove_handlers(root):
    for handler in list(root.handlers):
        if getattr(handler, _MARK, False):
            root.removeHandler(handler)
            handler.close()


def reset_logging():
    """Detach handlers added by configure_logging (used by tests)."""
    global _current_key
    _remove_handlers(logging.getLogger(ROOT_NAME))
    _current_key = None


def configure_logging(level=None, log_file=None, to_stderr=None):
    """Attach a rotating JSON file handler. Never raises: logging must not break the app."""
    global _current_key
    level_name = (level or os.environ.get("CAMPUS_LOG_LEVEL", "INFO")).upper()
    path = Path(log_file or os.environ.get("CAMPUS_LOG_FILE") or DEFAULT_LOG_FILE)
    if to_stderr is None:
        to_stderr = os.environ.get("CAMPUS_LOG_STDERR") == "1"
    key = (level_name, str(path), bool(to_stderr))
    if key == _current_key:
        return logging.getLogger(ROOT_NAME)

    root = logging.getLogger(ROOT_NAME)
    _remove_handlers(root)
    root.setLevel(getattr(logging, level_name, logging.INFO))
    root.propagate = False                   # avoid duplicates under Streamlit

    handlers = []
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3,
                                            encoding="utf-8"))
    except OSError:
        to_stderr = True                     # log file unusable: fall back to the terminal
    if to_stderr:
        handlers.append(logging.StreamHandler(sys.stderr))
    for handler in handlers:
        handler.setFormatter(JsonFormatter())
        setattr(handler, _MARK, True)
        root.addHandler(handler)
    _current_key = key
    return root
