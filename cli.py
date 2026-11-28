"""Menu-driven terminal interface. Run: python cli.py"""
import logging
from datetime import date
from pathlib import Path

from cleanliness import analytics, exports, insights
from cleanliness.models import (CATEGORIES, STATUSES, ValidationError, validate_date,
                                validate_location, validate_rating, validate_text)
from cleanliness.log import configure_logging, log_event
from cleanliness.storage import Repository

ROOT = Path(__file__).resolve().parent
logger = logging.getLogger("cleanliness.cli")
BOLD, RED, GREEN, YELLOW, END = "\033[1m", "\033[91m", "\033[92m", "\033[93m", "\033[0m"
PAGE_SIZE = 10


def ask(prompt, validator):
    """Repeat the question until the validator accepts the answer."""
    while True:
        try:
            return validator(input(prompt))
        except ValidationError as exc:
            print(f"{RED}  {exc}{END}")


def number_in(low, high):
    def check(text):
        text = text.strip()
        if text.isascii() and text.isdigit() and len(text) <= 9 and low <= int(text) <= high:
            return int(text)
        raise ValidationError(f"Enter a number from {low} to {high}.")
    return check


def pick(title, options, allow_all=False):
    print(title)
    if allow_all:
        print("  0. All")
    for number, option in enumerate(options, 1):
        print(f"  {number}. {option}")
    choice = ask("Choice: ", number_in(0 if allow_all else 1, len(options)))
    return options[choice - 1] if choice else None


def print_table(rows):
    if not rows:
        print("No records found.")
        return
    headers = list(rows[0])
    widths = [min(28, max(len(h), *(len("-" if r[h] is None else str(r[h])) for r in rows)))
              for h in headers]

    def line(values):
        return " | ".join(f"{('-' if v is None else str(v))[:w]:<{w}}" for v, w in zip(values, widths))

    for start in range(0, len(rows), PAGE_SIZE):
        print(BOLD + line(headers) + END)
        print("-+-".join("-" * w for w in widths))
        for row in rows[start:start + PAGE_SIZE]:
            print(line(row.values()))
        if start + PAGE_SIZE < len(rows):
            if input("Enter = next page, q = stop: ").strip().lower() == "q":
                break


def add_report(repo):
    today = date.today().isoformat()
    data = {
        "location": ask("Location: ", validate_location),
        "category": pick("Category:", CATEGORIES),
        "rating": ask("Rating (1 = very dirty, 5 = very clean): ", validate_rating),
        "report_date": ask(f"Date YYYY-MM-DD [{today}]: ",
                           lambda t: validate_date(t.strip() or today)),
        "reporter": ask("Your name: ", lambda t: validate_text(t, "Reporter", 2, 40)),
        "description": ask("Description: ",
                           lambda t: validate_text(t, "Description", 5, 200)),
    }
    report = repo.add(data)
    print(f"{GREEN}Saved report #{report.id}.{END}")


def search_reports(repo):
    keyword = input("Keyword (blank for any): ")
    category = pick("Category:", CATEGORIES, allow_all=True)
    status = pick("Status:", STATUSES, allow_all=True)
    found = analytics.search(repo.reports, keyword, category, status)
    print(f"{len(found)} match(es). Descriptions may be shortened.")
    columns = ["id", "report_date", "location", "category", "rating", "status", "description"]
    print_table([{c: getattr(r, c) for c in columns} for r in found])


def update_status(repo):
    report_id = ask("Report ID: ", number_in(1, 999_999_999))
    if not any(r.id == report_id for r in repo.reports):
        print(f"{RED}No report with ID {report_id}.{END}")
        return
    repo.update_status(report_id, pick("New status:", STATUSES))
    print(f"{GREEN}Status updated.{END}")


def show_summary(repo):
    s = analytics.summary(repo.reports)
    print(f"{BOLD}Total {s['total']} | Average {s['average']}/5 ({s['condition']}) | "
          f"Unresolved {s['unresolved']} | Overdue {s['overdue']} | "
          f"Resolved {s['resolution_rate']}%{END}\n")
    print_table(analytics.location_summary(repo.reports))
    if s["categories"]:
        print("\nBy category: " + ", ".join(f"{k}: {v}" for k, v in s["categories"].items()))
    trend = analytics.weekly_trend(repo.reports)[-6:]
    if trend:
        print("Recent weeks: " + ", ".join(f"{week}: {count}" for week, count, _ in trend))
    show_warnings(repo)


def show_warnings(repo):
    for message in analytics.warnings(repo.reports):
        colour = RED if message.startswith("CRITICAL") else YELLOW
        print(f"{colour}! {message}{END}")


def show_hotspots(repo):
    rows = insights.rank_hotspots(repo.reports)
    if not rows:
        print("No records found.")
        return
    print(f"{BOLD}Priority hotspots: where to clean first (score 0-100){END}")
    print_table([{k: v for k, v in r.items() if k != "Main drivers"} for r in rows])
    for row in rows[:3]:
        print(f"  {row['Location']}: {row['Main drivers']}")


def import_file(repo):
    path = input("CSV path [data/legacy_import.csv]: ").strip().strip('"')
    path = Path(path) if path else ROOT / "data" / "legacy_import.csv"
    try:
        added, errors = repo.import_csv(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        print(f"{RED}Could not read file: {exc}{END}")
        return
    print(f"{GREEN}Imported {added}.{END} Problems: {len(errors)}")
    for error in errors:
        print("  " + error)


def export_reports(repo):
    for path in exports.export_all(repo.reports, ROOT / "exports"):
        print(f"{GREEN}Created {path}{END}")


MENU = [("Add report", add_report), ("Search reports", search_reports),
        ("Update status", update_status), ("Summary and recurring areas", show_summary),
        ("Priority hotspots and trends", show_hotspots), ("Bulk import CSV", import_file), ("Export reports and charts", export_reports)]


def main():
    configure_logging()
    log_event(logger, logging.INFO, "cli.started")
    print(f"{BOLD}{GREEN}\n=== CAMPUS CLEANLINESS REPORTER ==={END}")
    try:
        while True:
            repo = Repository()  # pick up changes made in the web app
            for message in repo.warnings:
                print(f"{YELLOW}{message}{END}")
            print()
            for number, (label, _) in enumerate(MENU, 1):
                print(f" {number}. {label}")
            print(" 0. Exit")
            choice = ask("Select: ", number_in(0, len(MENU)))
            if choice == 0:
                break
            try:
                MENU[choice - 1][1](repo)
            except (OSError, ValidationError) as exc:
                print(f"{RED}Operation failed: {exc}{END}")
            except Exception:  # keep the menu alive; the traceback goes to the log
                logger.exception("cli.unexpected_error")
                print(f"{RED}Unexpected error. Details were written to the log file.{END}")
    except (KeyboardInterrupt, EOFError):
        print()
    except OSError as exc:
        log_event(logger, logging.ERROR, "cli.data_file_unavailable", error=str(exc))
        print(f"{RED}Cannot access the data file: {exc}{END}")
    log_event(logger, logging.INFO, "cli.stopped")
    print("Goodbye!")


if __name__ == "__main__":
    main()
