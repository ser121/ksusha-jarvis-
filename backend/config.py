import os
from pathlib import Path

from .providers import create_chat_provider, ProviderError


AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_BASE_URL = os.getenv("AI_BASE_URL", "")
AI_MODEL = os.getenv("AI_MODEL", "")
AI_PROVIDER = os.getenv("AI_PROVIDER", "openai_compatible")
# Generic external CORE requires two independent approvals, and a third for memory.
AI_OPENAI_ALLOW_REMOTE = os.getenv("AI_OPENAI_ALLOW_REMOTE", "") == "true"
AI_OPENAI_ALLOW_PAYG = os.getenv("AI_OPENAI_ALLOW_PAYG", "") == "true"
AI_OPENAI_FORWARD_MEMORY = os.getenv("AI_OPENAI_FORWARD_MEMORY", "") == "true"
AI_YANDEX_FOLDER_ID = os.getenv("AI_YANDEX_FOLDER_ID", "")
AI_YANDEX_IAM_TOKEN = os.getenv("AI_YANDEX_IAM_TOKEN", "")
AI_YANDEX_ALLOW_PAYG = os.getenv("AI_YANDEX_ALLOW_PAYG", "") == "true"
AI_YANDEX_FORWARD_MEMORY = os.getenv("AI_YANDEX_FORWARD_MEMORY", "") == "true"
APP_API_TOKEN = os.getenv("APP_API_TOKEN", "")


def ai_is_configured():
    # Local configuration validation only: health never calls a model.
    try:
        create_chat_provider(AI_PROVIDER, AI_BASE_URL, AI_API_KEY, AI_MODEL,
                             yandex_folder=AI_YANDEX_FOLDER_ID,
                             yandex_iam_token=AI_YANDEX_IAM_TOKEN,
                             allow_yandex_payg=AI_YANDEX_ALLOW_PAYG,
                             allow_generic_remote=AI_OPENAI_ALLOW_REMOTE,
                             allow_generic_charges=AI_OPENAI_ALLOW_PAYG)
    except ProviderError:
        return False
    return True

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

# Separate explicit offline v5 bridge; ordinary AGENT_DB_PATH stays unchanged.
# No path is opened unless mode is explicitly observe or confirmed and owner requests it.
AGENT_PLAN_RUNTIME_MODE = os.getenv("AGENT_PLAN_RUNTIME_MODE", "disabled")
AGENT_PLAN_RUNTIME_PATH = os.getenv("AGENT_PLAN_RUNTIME_PATH", "")
AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH = os.getenv("AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH", "")

# Browser-session hash allowlist; must be separate and persistent.
SESSION_DB_PATH = os.getenv("SESSION_DB_PATH", str(_MEMORY_DIR.parent / "backend" / "sessions.sqlite3"))

# Voice billing and credential are separate from CORE. Disabled by default.
VOICE_PROVIDER = os.getenv("VOICE_PROVIDER", "disabled")
VOICE_YANDEX_API_KEY = os.getenv("VOICE_YANDEX_API_KEY", "")
VOICE_YANDEX_ALLOW_PAYG = os.getenv("VOICE_YANDEX_ALLOW_PAYG", "") == "true"
VOICE_YANDEX_VOICE = os.getenv("VOICE_YANDEX_VOICE", "marina")
VOICE_YANDEX_ALLOW_STT = os.getenv("VOICE_YANDEX_ALLOW_STT", "") == "true"
