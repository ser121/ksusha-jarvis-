"""Explicit local AGENT worker lifecycle; no service installation or external I/O.

The lock protects automatic worker invocations that use this module in a
trusted, local POSIX queue directory. Manual API/CLI run-one operations still
use SQLite's transactional claim. Heartbeat is observational, never permission
to retry or resolve a running task.
"""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import threading
import uuid

from backend.core_budget import require_budget_separation, BudgetStorageConflict

from agent.backup import verify_agent_backup
from agent.dependency_graph import canonical_id
from agent.queue_schema import DEPENDENCY_VERSION, schema_version
from agent.tasks import TaskStore, due_text

MAX_STATUS_BYTES = 4096
MAX_COUNTER = (1 << 53) - 1
STATES = {"running", "stopped", "error"}
OUTCOMES = {"none", "idle", "succeeded", "failed", "queue_error"}
COUNTERS = ("ticks", "succeeded", "failed", "idle")
STATUS_FIELDS = {"format_version", "worker_id", "state", "previous_state",
                 "started_at", "heartbeat_at", "last_outcome", *COUNTERS}


class ServiceUnavailable(ValueError):
    """Fixed safe diagnostic; no private paths, task data or raw exception."""


def _samefile(first, second):
    a, b = Path(first), Path(second)
    if a.resolve() == b.resolve():
        return True
    try:
        return a.samefile(b)
    except FileNotFoundError:
        return False


def require_separate_paths(queue, *protected):
    """Check proposed path and existing inode aliases, before opening stores."""
    for other in protected:
        if _samefile(queue, other):
            raise ServiceUnavailable("AGENT storage must be separate from protected stores")


def protected_store_paths(*paths):
    # SQLite journals are protected alongside the configured data paths.
    return tuple(Path(str(path) + suffix) for path in paths
                 for suffix in ("", "-wal", "-shm", "-journal"))


def require_separate_store(queue, *protected):
    # Prevent reverse collisions (e.g. SESSION configured as AGENT's journal)
    # as well as direct aliases of the database itself.
    try:
        require_budget_separation(queue, agent_worker=True)
    except BudgetStorageConflict:
        raise ServiceUnavailable("AGENT storage must be separate from protected stores") from None
    for own in protected_store_paths(queue):
        require_separate_paths(own, *protected_store_paths(*protected))


def _private_regular(st, *, allow_unlinked=False):
    return (stat.S_ISREG(st.st_mode) and st.st_uid == os.geteuid()
            and stat.S_IMODE(st.st_mode) == 0o600
            and (st.st_nlink == 1 or (allow_unlinked and st.st_nlink == 0)))


def _identity(st):
    return st.st_dev, st.st_ino


def _validate_private_file(path):
    info = path.lstat()  # Never accept symlinks, including dangling links.
    if not _private_regular(info):
        raise ServiceUnavailable("AGENT worker file must be a private regular file")
    return _identity(info)


def _check_path(path, expected):
    if _validate_private_file(path) != expected:
        raise ServiceUnavailable("AGENT worker file identity changed")


def canonical_queue(path):
    if os.name != "posix":
        raise ServiceUnavailable("AGENT automatic worker requires local POSIX storage")
    candidate = Path(path)
    original_identity = _validate_private_file(candidate)
    queue = candidate.resolve(strict=True)
    _check_path(queue, original_identity)
    parent = queue.parent.stat()
    if parent.st_uid != os.geteuid() or stat.S_IMODE(parent.st_mode) & 0o022:
        raise ServiceUnavailable("AGENT worker directory is not owner-controlled")
    return queue, original_identity


def _validate_sidecars(queue):
    for sidecar in protected_store_paths(queue)[1:]:
        try:
            _validate_private_file(sidecar)
        except FileNotFoundError:
            # SQLite may delete its journal during another authorized commit.
            pass


def _validate_v3(queue, *, full=False):
    # Read-only, including rejection of an empty or legacy queue.
    try:
        if full:
            version = verify_agent_backup(queue)["schema_version"]
        else:
            with closing(sqlite3.connect(queue.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
                db.execute("BEGIN")
                version = schema_version(db)
    except (ValueError, sqlite3.Error, OSError):
        raise ServiceUnavailable("AGENT staged queue validation failed") from None
    if version != DEPENDENCY_VERSION:
        raise ServiceUnavailable("AGENT service requires an existing staged v3 queue")


def _companions(queue, protected):
    lock = queue.with_name(queue.name + ".worker.lock")
    status = queue.with_name(queue.name + ".worker-status.json")
    all_protected = protected_store_paths(queue, *protected)
    require_separate_store(queue, *protected)
    require_separate_paths(lock, *all_protected, status)
    require_separate_paths(status, *all_protected, lock)
    return lock, status


@contextmanager
def automatic_worker_lock(queue, protected=()):
    """Stable inode; deliberately never unlink a lock, even on failure."""
    import fcntl  # POSIX-only automatic modes.
    path, status = _companions(queue, protected)
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not _private_regular(info):
            raise ServiceUnavailable("Invalid AGENT worker lock file")
        identity = _identity(info)
        _check_path(path, identity)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ServiceUnavailable("AGENT automatic worker already active") from None
        _check_path(path, identity)
        # Recheck companion aliases under the lock.
        _companions(queue, protected)
        yield path, identity, status
    finally:
        os.close(fd)  # Kernel releases lock on normal exit or process death.


def _utc():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _validate_status(data):
    if not isinstance(data, dict) or set(data) != STATUS_FIELDS:
        raise ServiceUnavailable("Invalid AGENT worker status")
    if type(data["format_version"]) is not int or data["format_version"] != 1:
        raise ServiceUnavailable("Invalid AGENT worker status version")
    if not canonical_id(data["worker_id"]):
        raise ServiceUnavailable("Invalid AGENT worker status identity")
    if (type(data["state"]) is not str or data["state"] not in STATES or
            type(data["previous_state"]) is not str or data["previous_state"] not in STATES | {"none"} or
            type(data["last_outcome"]) is not str or data["last_outcome"] not in OUTCOMES):
        raise ServiceUnavailable("Invalid AGENT worker status enum")
    for key in ("started_at", "heartbeat_at"):
        if type(data[key]) is not str or len(data[key]) > 64 or due_text(data[key]) != data[key]:
            raise ServiceUnavailable("Invalid AGENT worker status timestamp")
    if any(type(data[key]) is not int or not 0 <= data[key] <= MAX_COUNTER for key in COUNTERS):
        raise ServiceUnavailable("Invalid AGENT worker status counters")
    if data["ticks"] != data["succeeded"] + data["failed"] + data["idle"]:
        raise ServiceUnavailable("Invalid AGENT worker status totals")
    outcome = data["last_outcome"]
    if ((data["state"] == "error") != (outcome == "queue_error") or
            (outcome == "none" and data["ticks"] != 0) or
            (outcome in ("idle", "succeeded", "failed") and not data[outcome])):
        raise ServiceUnavailable("Invalid AGENT worker status outcome")
    return data


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ServiceUnavailable("Invalid AGENT worker status JSON")
        result[key] = value
    return result


def read_status(path):
    """Read bounded, validated status only; no task payload or DB mutation."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return None
    try:
        # A concurrent atomic replace may unlink the already-open old
        # snapshot. Its private FD still holds complete data; never accept
        # a multiply linked file, symlink, or non-regular file.
        if not _private_regular(os.fstat(fd),allow_unlinked=True):
            raise ServiceUnavailable("Invalid AGENT worker status file")
        raw = bytearray()
        while len(raw) <= MAX_STATUS_BYTES:
            chunk = os.read(fd, MAX_STATUS_BYTES + 1 - len(raw))
            if not chunk:
                break
            raw.extend(chunk)
        if len(raw) > MAX_STATUS_BYTES:
            raise ServiceUnavailable("AGENT worker status exceeds bound")
        return _validate_status(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs))
    except (UnicodeError, ValueError, RecursionError):
        raise ServiceUnavailable("Invalid AGENT worker status contents") from None
    finally:
        os.close(fd)


def write_status(path, data):
    """Atomic replacement in an owner-controlled directory; no partial JSON."""
    raw = json.dumps(_validate_status(data), separators=(",", ":"), ensure_ascii=True).encode("ascii")
    if len(raw) > MAX_STATUS_BYTES:
        raise ServiceUnavailable("AGENT worker status exceeds bound")
    # Refuse pre-existing unexpected files or aliases, even before replacement.
    if os.path.lexists(path):
        _validate_private_file(path)
    fd, temporary = tempfile.mkstemp(prefix=".agent-worker-status-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            os.fchmod(file.fileno(), 0o600)
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        # Only our exclusively created temporary inode (if not already moved).
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def service_status(path, protected=()):
    queue, identity = canonical_queue(path)
    _, status = _companions(queue, protected)
    _validate_sidecars(queue)
    _validate_v3(queue)
    _check_path(queue, identity)
    return read_status(status)


def validate_service_interval(interval_seconds):
    if type(interval_seconds) is not int or not 5 <= interval_seconds <= 120:
        raise ValueError("Service interval must be 5–120 seconds")


def run_local_service(path, registry, *, protected=(), interval_seconds=15, stop=None):
    """One explicit, local read-only registry task per tick.

    An error in queue/lock/status ends the process. A task-level failure is
    terminal, counted separately, and never requeued. No sleep precedes the
    first tick; subsequent ticks wait at least interval_seconds, with bounded
    additional idle backoff. Stop requests are honored before the next claim.
    """
    validate_service_interval(interval_seconds)
    stop = stop if stop is not None else threading.Event()
    queue, identity = canonical_queue(path)
    _companions(queue, protected)
    _validate_sidecars(queue)
    _validate_v3(queue)
    with automatic_worker_lock(queue, protected) as (lock, lock_identity, status):
        _check_path(queue, identity)
        _validate_sidecars(queue)
        _validate_v3(queue, full=True)
        _check_path(queue, identity)
        store = TaskStore(queue, require_version=DEPENDENCY_VERSION)
        previous = read_status(status)
        now = _utc()
        data = {"format_version": 1, "worker_id": str(uuid.uuid4()),
                "state": "running", "previous_state": previous["state"] if previous else "none",
                "started_at": now, "heartbeat_at": now, "last_outcome": "none",
                **dict.fromkeys(COUNTERS, 0)}
        idle_streak = 0

        def check_files():
            _check_path(queue, identity)
            _check_path(lock, lock_identity)
            _companions(queue, protected)
            _validate_sidecars(queue)

        def publish():
            check_files()
            data["heartbeat_at"] = _utc()
            write_status(status, data)

        publish()  # If status cannot be published, don't claim a task.
        while not stop.is_set():
            publish()  # Fail closed before each claim if status is unavailable.
            if stop.is_set():
                break
            try:
                task = store.run_one(registry)
            except Exception:
                # Any queue operation exception is terminal to this worker,
                # not an invitation to repeat an uncertain claim.
                data["state"] = "error"
                data["last_outcome"] = "queue_error"
                publish()
                raise ServiceUnavailable("AGENT queue operation failed; worker stopped") from None
            outcome = "idle" if task is None else task.get("status")
            if outcome not in ("idle", "succeeded", "failed"):
                data["state"] = "error"
                data["last_outcome"] = "queue_error"
                publish()
                raise ServiceUnavailable("AGENT unexpected task outcome; worker stopped")
            data["ticks"] += 1
            data[outcome] += 1
            data["last_outcome"] = outcome
            publish()
            idle_streak = min(idle_streak + 1, 4) if outcome == "idle" else 0
            stop.wait(min(120, interval_seconds * (2 ** max(0, idle_streak - 1))))
        data["state"] = "stopped"
        publish()
        return dict(data)
