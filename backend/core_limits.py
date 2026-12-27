"""Bound remote CORE attempts in one process, not a financial or durable quota."""
from collections import deque
from contextlib import contextmanager
import os
import re
from threading import Lock
from time import monotonic

DEFAULT_REMOTE_ATTEMPTS = 12
DEFAULT_REMOTE_WINDOW_SECONDS = 600
DEFAULT_REMOTE_CONCURRENCY = 2


class InvalidRemoteLimits(Exception):
    pass


class RemoteLimitReached(Exception):
    pass


def _integer(env, name, default, minimum, maximum):
    raw = env.get(name, str(default))
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,6}", raw):
        raise InvalidRemoteLimits("Invalid remote CORE limit configuration")
    value = int(raw)
    if not minimum <= value <= maximum:
        raise InvalidRemoteLimits("Invalid remote CORE limit configuration")
    return value


class RemoteAttemptLimiter:
    """Sliding window shared across provider modes, guarded by a short mutex.

    A lease counts conservative transport attempts, including failed attempts.
    It cannot be cancelled by HTTP client disconnect or reset by a change of mode.
    """
    def __init__(self, *, attempts, window_seconds, concurrency, clock=monotonic):
        for value, minimum, maximum in (
            (attempts, 1, 120), (window_seconds, 60, 86400), (concurrency, 1, 4)
        ):
            if type(value) is not int or not minimum <= value <= maximum:
                raise InvalidRemoteLimits("Invalid remote CORE limit configuration")
        self.attempts = attempts
        self.window_seconds = window_seconds
        self.concurrency = concurrency
        self._clock = clock
        self._attempts = deque()
        self._active = 0
        self._lock = Lock()

    @classmethod
    def from_env(cls, env):
        return cls(
            attempts=_integer(env, "AI_REMOTE_MAX_ATTEMPTS", DEFAULT_REMOTE_ATTEMPTS, 1, 120),
            window_seconds=_integer(env, "AI_REMOTE_WINDOW_SECONDS", DEFAULT_REMOTE_WINDOW_SECONDS, 60, 86400),
            concurrency=_integer(env, "AI_REMOTE_MAX_CONCURRENCY", DEFAULT_REMOTE_CONCURRENCY, 1, 4),
        )

    def observation(self):
        """Read a bounded process-local projection without pruning or reserving."""
        with self._lock:
            now = self._clock()
            used = sum(1 for value in self._attempts if now - value < self.window_seconds)
            return {"available":True,"max_attempts":self.attempts,
                    "attempts_remaining":max(0,self.attempts-used),
                    "window_seconds":self.window_seconds,
                    "max_concurrency":self.concurrency,"in_flight":self._active}

    @contextmanager
    def lease(self):
        # No waiting for an available transport slot. Mutex protects only
        # accounting; no I/O takes place while holding it.
        with self._lock:
            now = self._clock()
            while self._attempts and now - self._attempts[0] >= self.window_seconds:
                self._attempts.popleft()
            if self._active >= self.concurrency:
                raise RemoteLimitReached("Remote CORE is busy; try again later")
            if len(self._attempts) >= self.attempts:
                raise RemoteLimitReached("Remote CORE attempt limit reached; try again later")
            self._attempts.append(now)
            self._active += 1
        try:
            yield
        finally:
            with self._lock:
                self._active -= 1


# Load once in the process. Invalid settings disable remote access, not local.
# Restart resets the runtime accounting; do not use this as a billing control.
try:
    REMOTE_LIMITER = RemoteAttemptLimiter.from_env(os.environ)
except InvalidRemoteLimits:
    REMOTE_LIMITER = None
