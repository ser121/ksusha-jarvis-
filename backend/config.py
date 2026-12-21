import os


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
MEMORY_DB_PATH = os.getenv("MEMORY_DB_PATH", "memory/memory.sqlite3")

# Single-user browser session credentials. Configure only in the server environment.
K01_LOGIN_PASSWORD = os.getenv("K01_LOGIN_PASSWORD", "")
APP_SESSION_SECRET = os.getenv("APP_SESSION_SECRET", "")
