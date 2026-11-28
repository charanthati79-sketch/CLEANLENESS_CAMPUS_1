"""Advisory lock shared by threads and by separate processes (CLI + web app).

* Threads in one process queue on a re-entrant ``threading.RLock``.
* Separate processes are excluded with an OS file lock (``fcntl.flock`` on
  macOS/Linux, ``msvcrt.locking`` on Windows). The OS releases it automatically
  if a process crashes, so a stale lock file can never block anyone.
* The lock is re-entrant: ``load()`` may be called while a transaction holds it.
"""
import logging
import os
import threading
import time
from pathlib import Path

from .log import log_event

try:                                  # macOS / Linux
    import fcntl
    msvcrt = None
except ImportError:                   # Windows
    fcntl = None
    import msvcrt

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 10.0   # seconds to wait before giving up
POLL_INTERVAL = 0.02
CONTENDED_AFTER = 0.25   # log lock waits longer than this


class LockTimeout(OSError):
    """The lock could not be obtained in time (another writer is busy)."""


class _Shared:
    """State shared by every FileLock object that points at the same file."""

    def __init__(self):
        self.thread_lock = threading.RLock()
        self.depth = 0
        self.handle = None


_REGISTRY = {}
_REGISTRY_GUARD = threading.Lock()


def _shared_for(path):
    key = os.path.abspath(path)
    with _REGISTRY_GUARD:
        return _REGISTRY.setdefault(key, _Shared())


def _try_lock(handle):
    """Take the OS lock without blocking. Raises BlockingIOError/PermissionError if busy."""
    if fcntl:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)


def _unlock(handle):
    if fcntl:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    else:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


class FileLock:
    """Use as ``with FileLock(path): ...``."""

    def __init__(self, path, timeout=DEFAULT_TIMEOUT, poll=POLL_INTERVAL):
        self.path = Path(path)
        self.timeout = timeout
        self.poll = poll
        self._shared = _shared_for(self.path)

    def acquire(self):
        shared = self._shared
        started = time.monotonic()
        deadline = started + self.timeout
        if not shared.thread_lock.acquire(timeout=max(self.timeout, 0)):
            self._timed_out(started)
        try:
            if shared.depth == 0:
                shared.handle = self._lock_file(deadline, started)
            shared.depth += 1
        except BaseException:
            shared.thread_lock.release()
            raise
        waited = time.monotonic() - started
        if waited >= CONTENDED_AFTER:
            log_event(logger, logging.INFO, "lock.contended", wait_ms=round(waited * 1000))

    def release(self):
        shared = self._shared
        shared.depth -= 1
        if shared.depth == 0:
            handle, shared.handle = shared.handle, None
            try:
                _unlock(handle)
            finally:
                handle.close()
        shared.thread_lock.release()

    def _lock_file(self, deadline, started):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+b")
        try:
            if msvcrt and os.fstat(handle.fileno()).st_size == 0:
                handle.write(b"0")            # Windows needs a byte to lock
                handle.flush()
            while True:
                try:
                    _try_lock(handle)
                    return handle
                except (BlockingIOError, PermissionError):
                    if time.monotonic() >= deadline:
                        self._timed_out(started)
                    time.sleep(self.poll)
        except BaseException:
            handle.close()
            raise

    def _timed_out(self, started):
        waited = round((time.monotonic() - started) * 1000)
        log_event(logger, logging.ERROR, "lock.timeout", path=self.path.name, wait_ms=waited)
        raise LockTimeout(f"Data file is busy (waited {waited / 1000:.1f}s). Try again.")

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc_info):
        self.release()
