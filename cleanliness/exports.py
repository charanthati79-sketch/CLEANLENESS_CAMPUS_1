"""Markdown, plain-text and CSV exports."""
import csv
import io
import logging
from datetime import datetime
from pathlib import Path

from . import analytics, charts, insights
from .log import log_event
from .models import FIELDS


def to_csv(reports):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    for report in reports:
        row = report.to_dict()
        for key, value in row.items():
            # Stop spreadsheet programs running user text as a formula.
            if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
                row[key] = "'" + value
        writer.writerow(row)
    return buffer.getvalue()


def _cell(value):
    return "-" if value is None else str(value).replace("|", "\\|")


def _table(rows):
    if not rows:
        return ["No data."]
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
    return lines + ["| " + " | ".join(map(_cell, r.values())) + " |" for r in rows]


def to_markdown(reports):
    s = analytics.summary(reports)
    lines = ["# Campus Cleanliness Summary", "",
             f"Generated: {datetime.now():%Y-%m-%d %H:%M}", "",
             f"- Total reports: {s['total']}",
             f"- Average rating: {s['average']} / 5 ({s['condition']})",
             f"- Unresolved: {s['unresolved']} (overdue: {s['overdue']})",
             f"- Resolution rate: {s['resolution_rate']}%", "", "## Locations", ""]
    lines += _table(analytics.location_summary(reports))
    lines += ["", "## Priority hotspots (where to clean first)", ""]
    lines += _table(insights.rank_hotspots(reports)[:10])
    lines += ["", "## Warnings", ""]
    lines += [f"- {w}" for w in analytics.warnings(reports)] or ["- None"]
    return "\n".join(lines) + "\n"


def to_audit_log(reports):
    lines = [f"AUDIT LOG generated {datetime.now():%Y-%m-%d %H:%M}"]
    for r in sorted(reports, key=lambda r: (r.report_date, r.id)):
        lines.append(f"{r.report_date} | #{r.id} | {r.status} | {r.rating}/5 | "
                     f"{r.location} | {r.category} | {r.reporter} | {r.description}")
    return "\n".join(lines) + "\n"


logger = logging.getLogger(__name__)


def export_all(reports, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files = {"summary.md": to_markdown(reports), "audit_log.txt": to_audit_log(reports),
             "reports.csv": to_csv(reports)}
    written = []
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
        written.append(folder / name)
    for name, figure in charts.build_charts(reports).items():
        path = folder / f"chart_{name}.png"
        path.write_bytes(charts.to_png(figure))
        written.append(path)
    log_event(logger, logging.INFO, "export.completed", files=len(written))
    return written
