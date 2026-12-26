"""Private, durable allowlist of issued browser sessions (token hashes only)."""
from contextlib import contextmanager, closing
import hashlib
import os
from pathlib import Path
import sqlite3

from .core_budget import require_budget_separation


@contextmanager
def _db(path: Path):
    require_budget_separation(path)
    with closing(sqlite3.connect(path, timeout=5)) as connection:
        with connection:
            yield connection


class SessionStore:
    """An absent/empty store rejects all previously issued cookies, fail closed."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        require_budget_separation(self.path)
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with _db(self.path) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS browser_sessions (
                    token_hash TEXT PRIMARY KEY,
                    expires_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS browser_sessions_expiry ON browser_sessions(expires_at);
                """
            )

    @staticmethod
    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode("ascii")).hexdigest()

    def register(self, token: str, expires_at: int, now: int) -> None:
        if expires_at <= now:
            raise ValueError("Cannot register expired browser session")
        with _db(self.path) as connection:
            connection.execute("DELETE FROM browser_sessions WHERE expires_at <= ?", (now,))
            connection.execute(
                "INSERT INTO browser_sessions(token_hash, expires_at) VALUES (?, ?)",
                (self._hash(token), expires_at),
            )

    def is_active(self, token: str, now: int) -> bool:
        with _db(self.path) as connection:
            row = connection.execute(
                "SELECT 1 FROM browser_sessions WHERE token_hash=? AND expires_at>?",
                (self._hash(token), now),
            ).fetchone()
        return row is not None

    def revoke(self, token: str, now: int) -> None:
        with _db(self.path) as connection:
            connection.execute("DELETE FROM browser_sessions WHERE token_hash=? OR expires_at<=?", (self._hash(token), now))


def open_session_store(path, *protected_paths) -> SessionStore:
    candidate = Path(path)
    for value in protected_paths:
        protected = Path(value)
        if candidate.resolve() == protected.resolve() or (
            candidate.exists() and protected.exists() and candidate.samefile(protected)
        ):
            raise ValueError("Session storage must be separate from other data files")
    return SessionStore(candidate)
