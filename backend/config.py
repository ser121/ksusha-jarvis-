import os
from pathlib import Path


AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_BASE_URL = os.getenv("AI_BASE_URL", "")
AI_MODEL = os.getenv("AI_MODEL", "")
APP_API_TOKEN = os.getenv("APP_API_TOKEN", "")


def ai_is_configured():
    return bool(
        AI_API_KEY
        and AI_BASE_URL
        and AI_MODEL
    )

# SQLite Memory Engine 2.0 database location. Keep outside the public repository in production.
_MEMORY_DIR = Path(__file__).resolve().parents[1] / "memory"
MEMORY_DB_PATH = os.getenv("MEMORY_DB_PATH", str(_MEMORY_DIR / "memory.sqlite3"))
# Both API startup and the migration CLI must inspect the same legacy file.
MEMORY_LEGACY_JSON_PATH = os.getenv("MEMORY_LEGACY_JSON_PATH", str(_MEMORY_DIR / "data.json"))

# Single-user browser session credentials. Configure only in the server environment.
K01_LOGIN_PASSWORD = os.getenv("K01_LOGIN_PASSWORD", "")
APP_SESSION_SECRET = os.getenv("APP_SESSION_SECRET", "")

# Separate durable AGENT queue; never store this file in Git.
AGENT_DB_PATH = os.getenv("AGENT_DB_PATH", str(_MEMORY_DIR.parent / "agent" / "tasks.sqlite3"))

# Browser-session hash allowlist; must be separate and persistent.
SESSION_DB_PATH = os.getenv("SESSION_DB_PATH", str(_MEMORY_DIR.parent / "backend" / "sessions.sqlite3"))
