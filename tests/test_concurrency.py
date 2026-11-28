import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from cleanliness.locking import FileLock, LockTimeout
from cleanliness.models import ValidationError
from cleanliness.storage import Repository

ROOT = Path(__file__).resolve().parent.parent
GOOD = {"report_date": "2026-11-01", "location": "Library", "category": "Litter",
        "rating": "2", "reporter": "Asha", "description": "Wrappers on floor"}


def test_two_stale_repositories_do_not_overwrite_each_other(tmp_path):
    path = tmp_path / "r.json"
    first, second = Repository(path), Repository(path)   # both loaded an empty file
    first.add(GOOD)
    second.add({**GOOD, "location": "Canteen"})
    final = Repository(path).reports
    assert sorted(r.id for r in final) == [1, 2]          # old code lost one report


def test_status_update_sees_report_added_by_someone_else(tmp_path):
    path = tmp_path / "r.json"
    stale = Repository(path)
    Repository(path).add(GOOD)
    stale.update_status(1, "In Progress")                  # stale copy never saw #1
    assert Repository(path).reports[0].status == "In Progress"


def test_update_missing_report_still_raises(tmp_path):
    with pytest.raises(ValidationError):
        Repository(tmp_path / "r.json").update_status(5, "Resolved")


def test_many_threads_get_unique_ids_and_lose_nothing(tmp_path):
    path = tmp_path / "r.json"
    Repository(path)
    errors = []

    def worker():
        try:
            repo = Repository(path)
            for _ in range(10):
                repo.add(GOOD)
        except Exception as exc:          # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert sorted(r.id for r in Repository(path).reports) == list(range(1, 81))


ADDER = """
import sys
from cleanliness.storage import Repository
repo = Repository(sys.argv[1])
for _ in range(10):
    repo.add({"report_date": "2026-11-01", "location": "Library", "category": "Litter",
              "rating": "2", "reporter": "Asha", "description": "Wrappers on floor"})
"""


def test_separate_processes_do_not_corrupt_or_lose_data(tmp_path):
    path = tmp_path / "r.json"
    Repository(path)
    procs = [subprocess.Popen([sys.executable, "-c", ADDER, str(path)], cwd=ROOT)
             for _ in range(4)]
    assert all(p.wait(timeout=60) == 0 for p in procs)
    assert sorted(r.id for r in Repository(path).reports) == list(range(1, 41))


HOLDER = """
import sys, time
from cleanliness.locking import FileLock
with FileLock(sys.argv[1]):
    print("held", flush=True)
    time.sleep(3)
"""


def test_lock_held_by_another_process_times_out(tmp_path):
    lock_path = tmp_path / "x.lock"
    holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(lock_path)], cwd=ROOT,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        started = time.monotonic()
        with pytest.raises(LockTimeout):
            with FileLock(lock_path, timeout=0.3):
                pass
        assert time.monotonic() - started < 2
    finally:
        holder.kill()
        holder.wait()
    with FileLock(lock_path, timeout=2):      # released when the holder died
        pass


def test_lock_held_by_another_thread_times_out(tmp_path):
    path = tmp_path / "t.lock"
    ready, done = threading.Event(), threading.Event()

    def hold():
        with FileLock(path):
            ready.set()
            done.wait(5)

    thread = threading.Thread(target=hold)
    thread.start()
    ready.wait(5)
    try:
        with pytest.raises(LockTimeout):
            FileLock(path, timeout=0.2).acquire()
    finally:
        done.set()
        thread.join()


def test_lock_is_reentrant(tmp_path):
    lock = FileLock(tmp_path / "r.lock", timeout=1)
    with lock:
        with lock:
            pass
    with lock:
        pass
