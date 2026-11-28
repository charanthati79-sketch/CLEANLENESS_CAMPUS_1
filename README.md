# Campus Cleanliness Reporter

Record cleanliness reports by location and find recurring problem areas.
Pure Python: Streamlit web app plus a terminal menu. No HTML, CSS or JavaScript files.
Needs Python 3.10 or newer.

## Setup

    python -m venv .venv
    .venv\Scripts\activate          # Windows
    source .venv/bin/activate       # macOS / Linux
    pip install -r requirements.txt

Dependencies use bounded version ranges (`streamlit>=1.40,<2`, `matplotlib>=3.8,<4`) so a
future major release cannot break the app. To record the *exact* versions you tested with:

    pip freeze > requirements.lock     # later: pip install -r requirements.lock

## Run

    streamlit run app.py            # web interface
    python cli.py                   # terminal menu (works without Streamlit)

## Sample data and tests

    python make_sample_data.py      # 40 fresh reports dated up to today (OVERWRITES data)
    pip install -r requirements-dev.txt
    python -m pytest

## Rules

| Item      | Rule |
|-----------|------|
| Rating    | 1 (very dirty) to 5 (very clean) |
| Condition | average below 2.5 CRITICAL, below 3.5 NEEDS ATTENTION, else GOOD |
| Recurring | 3 or more reports at one location in the last 30 days (includes resolved) |
| Overdue   | not resolved after more than 3 days |
| Critical  | rating 1 and not resolved |
| Priority  | 0-100 score: HIGH from 60, MEDIUM from 30, else LOW (see below) |
| Trend     | weekly change in severity over the last 42 days: above +0.05 Worsening, below -0.05 Improving |

These thresholds are in `cleanliness/analytics.py` (condition, recurring, overdue) and
`cleanliness/insights.py` (priority and trend).

## Priority hotspots (where to clean first)

Counting reports cannot say *where to go first*: one filthy report from yesterday matters
more than a mildly dirty one from two months ago. `cleanliness/insights.py` scores each
location from three explainable parts (all constants live in `PriorityConfig`):

| Part     | Meaning |
|----------|---------|
| volume   | recent dirt evidence: each report adds `(5 - rating) / 4`, weighted by `0.5 ** (age / 14 days)`, then squashed to 0-1 |
| severity | recency-weighted average dirtiness, shrunk toward "clean" so ONE bad report ranks below a repeated problem |
| backlog  | neglect: unresolved dirty reports gain weight as they age (In Progress counts half) |

`priority = 100 * (0.45 * volume + 0.35 * severity + 0.20 * backlog)`. The result also shows
the **main drivers** of each score and a **trend** (least-squares slope of severity), which
raises a `WORSENING` warning before the average rating crosses a threshold.

## Concurrency and data safety

Every change (add, status update, CSV import) is a transaction: take a lock, re-read the file,
apply the change, write atomically (temp file + fsync + replace), release the lock.
Threads, the CLI and the web app can therefore run at the same time without losing reports
or reusing an ID. The lock is `data/reports.json.lock` (macOS/Linux `flock`, Windows
`msvcrt`); the OS frees it if a program crashes. If another writer holds it for more than
10 seconds the user sees a "data file is busy" message instead of a hang.

## Logging and monitoring

Events are written as JSON lines to `logs/campus.log` (rotating, 1 MB x 3 files), for example
`report.added`, `report.status_changed`, `csv.imported`, `storage.corrupt_file`,
`lock.contended`, `lock.timeout`, `export.completed`. Reporter names and descriptions are never
logged. Settings via environment variables:

    CAMPUS_LOG_LEVEL=DEBUG     # DEBUG | INFO (default) | WARNING | ERROR
    CAMPUS_LOG_FILE=path.log   # default logs/campus.log
    CAMPUS_LOG_STDERR=1        # also print to the terminal

    grep '"level": "ERROR"' logs/campus.log

## Structure

    app.py                 web interface
    cli.py                 terminal interface
    cleanliness/           validation, storage, locking, logging, analytics, insights, charts, exports
    data/                  reports.json, sample_reports.csv, legacy_import.csv
    tests/                 automated tests

## Demo script

1. Run `python cli.py`, choose Add report, type rating `9` to show validation.
2. Show Summary and recurring areas.
3. Exit, relaunch and search for your report to show it was saved.
4. Run `streamlit run app.py` and show the Dashboard.
5. Bulk import `data/legacy_import.csv` to show row-by-row errors.
6. Export the reports and charts.

## Limitation

Concurrent writers are now safe on one machine (or a shared disk with working file locks;
network drives such as NFS/SMB may not honour them). The JSON file is still re-read and
rewritten in full on every change, so it suits thousands of reports, not millions. For a
larger or multi-server deployment, move `Repository` onto a database such as SQLite or PostgreSQL.
