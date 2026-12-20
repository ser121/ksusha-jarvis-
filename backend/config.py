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
