
import os


AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_BASE_URL = os.getenv("AI_BASE_URL", "")
AI_MODEL = os.getenv("AI_MODEL", "")


def ai_is_configured():
    return bool(
        AI_API_KEY
        and AI_BASE_URL
        and AI_MODEL
    )
