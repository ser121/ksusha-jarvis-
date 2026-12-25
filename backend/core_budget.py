"""Optional, explicitly staged, private UTC-day remote CORE attempt ledger.

No provider requests, credentials, text, URL, money accounting or auto-creation.
Only the owner-controlled process may select the local file.
"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import stat
import time

BUDGET_PATH = os.getenv("AI_REMOTE_DURABLE_BUDGET_PATH", "")
MAX_DAILY_ATTEMPTS = 120
DAY_SECONDS = 86400
MAX_EPOCH = 253402300799  # 9999-12-31 UTC; integer seconds only
MAX_DB_BYTES = 64 * 1024
MAX_JOURNAL_BYTES = 128 * 1024
APPLICATION_ID = 0x4B303142
SCHEMA_VERSION = 1001  # distinct from other K-01 stores; first budget schema
SUFFIXES = ("", "-journal", "-wal", "-shm")
SCHEMA = """CREATE TABLE core_budget (
    id INTEGER PRIMARY KEY CHECK(id=1),
    daily_limit INTEGER NOT NULL CHECK(daily_limit BETWEEN 1 AND 120),
    day INTEGER NOT NULL CHECK(day>=0),
    attempts INTEGER NOT NULL CHECK(attempts BETWEEN 0 AND daily_limit),
    last_epoch INTEGER NOT NULL CHECK(last_epoch>=0)
) STRICT"""


class BudgetUnavailable(Exception):
    pass


class BudgetExhausted(Exception):
    pass


class BudgetStorageConflict(ValueError):
    """Fixed diagnostic for another K-01 store; never reveal either path."""


def require_budget_separation(*paths, agent_worker=False):
    """Guard both directions of database/sidecar aliases, even before creation.

    This is metadata-only; it never opens or validates the selected budget DB.
    The configured budget path is reserved even if missing or invalid.
    """
    if BUDGET_PATH == "":
        return
    try:
        # Check both literal names and resolved names. SQLite may use the
        # canonical pathname for sidecars even if the configured path is a link.
        selected = Path(BUDGET_PATH)
        forbidden = set(_companions(selected)) | set(_companions(selected.resolve()))
        for value in paths:
            candidate = Path(value)
            names = (candidate, candidate.resolve())
            for name in names:
                candidates = list(_companions(name))
                if agent_worker:
                    candidates.extend(Path(str(name) + suffix) for suffix in
                                      (".worker.lock", ".worker-status.json"))
                for own in candidates:
                    if any(_alias(own, other) for other in forbidden):
                        raise BudgetStorageConflict("Storage must be separate from remote CORE attempt budget")
    except (OSError, ValueError, TypeError, RuntimeError):
        raise BudgetStorageConflict("Storage must be separate from remote CORE attempt budget") from None


def _unavailable():
    return BudgetUnavailable("Remote CORE durable attempt budget unavailable")


def _companions(path):
    return tuple(Path(str(path) + suffix) for suffix in SUFFIXES)


def configured_protected_paths():
    # Lazy import avoids providers -> core_budget -> config initialization cycle.
    from . import config
    ordinary = (config.MEMORY_DB_PATH, config.MEMORY_LEGACY_JSON_PATH,
                config.AGENT_DB_PATH, config.SESSION_DB_PATH)
    # Reserve configured staged copies even when the HTTP bridge is disabled;
    # this is metadata only and never opens/creates either file.
    optional = tuple(path for path in (config.AGENT_PLAN_RUNTIME_PATH,
                                       config.AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH) if path!="")
    paths=(*ordinary,*optional)
    try:
        if any(not isinstance(path, str) or not path or not Path(path).name for path in paths):
            raise _unavailable()
        worker_paths=(config.AGENT_DB_PATH,*optional)
        return tuple(p for path in paths for p in _companions(path)) + tuple(
            Path(str(path)+suffix) for path in worker_paths
            for suffix in (".worker.lock",".worker-status.json")
        )
    except (ValueError, TypeError, OSError):
        raise _unavailable() from None


def _alias(first, second):
    if first.resolve() == second.resolve():
        return True
    try:
        return first.samefile(second)
    except FileNotFoundError:
        return False


def _private_file(path, max_bytes):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
            or info.st_size > max_bytes):
        raise _unavailable()
    return info.st_dev, info.st_ino


def _path_guard(path, protected, *, creating=False):
    if os.name != "posix":
        raise _unavailable()
    path = Path(path)
    if (not path.is_absolute() or path != path.resolve()
            or path.is_relative_to(Path(__file__).resolve().parents[1])):
        raise _unavailable()
    parent = path.parent.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid()
            or stat.S_IMODE(parent.st_mode) != 0o700):
        raise _unavailable()
    for own in _companions(path):
        for other in protected:
            if _alias(own, Path(other)):
                raise _unavailable()
    if creating:
        for own in _companions(path):
            try:
                own.lstat()
            except FileNotFoundError:
                continue
            raise _unavailable()
        return path, None
    identity = _private_file(path, MAX_DB_BYTES)
    for own in _companions(path)[1:]:
        try:
            if own.name.endswith(("-wal", "-shm")):
                own.lstat()
                raise _unavailable()
            _private_file(own, MAX_JOURNAL_BYTES)
        except FileNotFoundError:
            pass
    return path, identity


def _connect(path, *, write=False):
    db = sqlite3.connect(path.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                         uri=True, timeout=1)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        if write:
            db.execute("PRAGMA synchronous=FULL")
        return db
    except BaseException:
        db.close()
        raise


def _epoch(clock):
    now = clock()
    if type(now) is not int or not 0 <= now <= MAX_EPOCH:
        raise _unavailable()
    return now


def _read_row(db):
    if (db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
            or db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION
            or db.execute("PRAGMA journal_mode").fetchone()[0] != "delete"
            or db.execute("SELECT type,name,sql FROM sqlite_master ORDER BY name").fetchall()
               != [("table", "core_budget", SCHEMA)]):
        raise _unavailable()
    if db.execute("PRAGMA quick_check(1)").fetchall() != [("ok",)]:
        raise _unavailable()
    rows = db.execute("SELECT id,daily_limit,day,attempts,last_epoch FROM core_budget LIMIT 2").fetchall()
    if len(rows) != 1 or any(type(value) is not int for value in rows[0]):
        raise _unavailable()
    id_, limit, day, attempts, last = rows[0]
    if (id_ != 1 or not 1 <= limit <= MAX_DAILY_ATTEMPTS or not 0 <= last <= MAX_EPOCH
            or day != last // DAY_SECONDS or not 0 <= attempts <= limit):
        raise _unavailable()
    return limit, day, attempts, last


def _wall_clock():
    return int(time.time())


class DurableAttemptBudget:
    def __init__(self, path, protected, *, clock=_wall_clock):
        self.path = Path(path)
        self.protected = tuple(protected)
        self.clock = clock
        try:
            path, identity = _path_guard(self.path, self.protected)
            with closing(_connect(path)) as db:
                db.execute("BEGIN")
                _read_row(db)
            if _path_guard(path, self.protected)[1] != identity:
                raise _unavailable()
            self.identity = identity
        except (OSError, sqlite3.Error, ValueError, RuntimeError):
            raise _unavailable() from None

    def reserve(self):
        """Commit first, then caller may start exactly one transport attempt."""
        try:
            path, identity = _path_guard(self.path, self.protected)
            if identity != self.identity:
                raise _unavailable()
            with closing(_connect(path, write=True)) as db:
                db.execute("BEGIN IMMEDIATE")
                limit, day, attempts, last = _read_row(db)
                now = _epoch(self.clock)
                if now < last:  # no rollover/refund on a backward clock
                    raise _unavailable()
                new_day = now // DAY_SECONDS
                if new_day != day:
                    attempts = 0
                if attempts >= limit:
                    raise BudgetExhausted("Remote CORE durable daily attempt limit reached")
                db.execute("UPDATE core_budget SET day=?,attempts=?,last_epoch=? WHERE id=1",
                           (new_day, attempts + 1, now))
                if _path_guard(path, self.protected)[1] != identity:
                    raise _unavailable()
                db.commit()
        except (OSError, sqlite3.Error, ValueError, RuntimeError):
            raise _unavailable() from None


def configured_budget():
    if BUDGET_PATH == "":
        return None
    return DurableAttemptBudget(BUDGET_PATH, configured_protected_paths())


def observe_selected_budget(*, clock=_wall_clock):
    """Owner-facing current UTC-day projection, never a reserve/reset.

    Read-only standalone SQLite, same schema/alias guards as the actual
    reservation. A new day is projected, not written to the stored row.
    """
    if BUDGET_PATH == "":
        return {"selected":False, "available":False, "daily_limit":None,
                "attempts_remaining":None, "utc_day":None}
    try:
        protected = configured_protected_paths()
        path, identity = _path_guard(BUDGET_PATH, protected)
        with closing(_connect(path)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            limit, day, attempts, last = _read_row(db)
            now = _epoch(clock)
            if now < last:
                raise _unavailable()
            remaining = limit - attempts if now // DAY_SECONDS == day else limit
            current_day = datetime.fromtimestamp(now,timezone.utc).date().isoformat()
            if _path_guard(path, protected)[1] != identity:
                raise _unavailable()
        return {"selected":True, "available":True, "daily_limit":limit,
                "attempts_remaining":remaining, "utc_day":current_day}
    except (OSError, sqlite3.Error, ValueError, RuntimeError, OverflowError):
        raise _unavailable() from None


def stage_new(path, daily_attempts, protected, *, clock=_wall_clock):
    """Explicit create-only operation; never overwrite, migrate or reset."""
    if type(daily_attempts) is not int or not 1 <= daily_attempts <= MAX_DAILY_ATTEMPTS:
        raise _unavailable()
    try:
        path, _ = _path_guard(path, protected, creating=True)
        now = _epoch(clock)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_RDWR | os.O_CLOEXEC, 0o600)
        try:
            info = os.fstat(fd)
            identity = info.st_dev, info.st_ino
        finally:
            os.close(fd)
        if _path_guard(path, protected)[1] != identity:
            raise _unavailable()
        with closing(_connect(path, write=True)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            db.execute(SCHEMA)
            db.execute("INSERT INTO core_budget VALUES(1,?,?,0,?)",
                       (daily_attempts, now // DAY_SECONDS, now))
            _read_row(db)
            if _path_guard(path, protected)[1] != identity:
                raise _unavailable()
            db.commit()
        # Persist creation in the directory. Refuse success if fsync fails.
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except (OSError, sqlite3.Error, ValueError, RuntimeError):
        # A partial new file is left for owner review; never delete existing data.
        raise _unavailable() from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-new", required=True, help="Absolute new file in a private directory")
    parser.add_argument("--daily-attempts", required=True, type=int)
    args = parser.parse_args()
    try:
        stage_new(args.stage_new, args.daily_attempts, configured_protected_paths())
    except BudgetUnavailable:
        parser.exit(2, "Remote CORE durable attempt budget unavailable\n")
    print("Remote CORE durable attempt budget staged; no provider activated")


if __name__ == "__main__":
    main()
