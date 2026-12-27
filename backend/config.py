import json
import os
from pathlib import Path

from .providers import create_chat_provider, ProviderError


AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_BASE_URL = os.getenv("AI_BASE_URL", "")
AI_MODEL = os.getenv("AI_MODEL", "")
AI_PROVIDER = os.getenv("AI_PROVIDER", "openai_compatible")
# Optional non-private, versioned operator-selected style profile; never arbitrary prompt text.
AI_PERSONA_PROFILE = os.getenv("AI_PERSONA_PROFILE", "")
# Generic external CORE requires two independent approvals, and a third for memory.
AI_OPENAI_ALLOW_REMOTE = os.getenv("AI_OPENAI_ALLOW_REMOTE", "") == "true"
AI_OPENAI_ALLOW_PAYG = os.getenv("AI_OPENAI_ALLOW_PAYG", "") == "true"
AI_OPENAI_FORWARD_MEMORY = os.getenv("AI_OPENAI_FORWARD_MEMORY", "") == "true"
AI_YANDEX_FOLDER_ID = os.getenv("AI_YANDEX_FOLDER_ID", "")
AI_YANDEX_IAM_TOKEN = os.getenv("AI_YANDEX_IAM_TOKEN", "")
AI_YANDEX_ALLOW_PAYG = os.getenv("AI_YANDEX_ALLOW_PAYG", "") == "true"
AI_YANDEX_FORWARD_MEMORY = os.getenv("AI_YANDEX_FORWARD_MEMORY", "") == "true"
APP_API_TOKEN = os.getenv("APP_API_TOKEN", "")


DEFAULT_PERSONA_PROMPT = (
    "Ты Ксюша K-01, персональный искусственный "
    "интеллектуальный помощник. "
    "Общайся на русском языке, если пользователь "
    "не попросил другой язык. "
    "Отвечай естественно, понятно и по существу. "
    "Не выдумывай факты."
)
MAX_PERSONA_PROFILE_BYTES = 512
_PERSONA_TONE = {
    "natural": "",
    "warm": "Используй доброжелательный, спокойный тон.",
    "formal": "Используй сдержанный деловой тон.",
}
_PERSONA_DETAIL = {
    "balanced": "",
    "brief": "Предпочитай краткие ответы, сохраняя необходимые условия и факты.",
    "detailed": "При необходимости объясняй важные детали последовательно.",
}
_PERSONA_GRAMMAR = {
    "neutral": "",
    "feminine": "При рассказе о себе используй женский род в русском языке.",
}
# v2 is presentation advice, not a classifier, an internal mood or a capability grant.
_PERSONA_EXPRESSION = {
    "plain": "",
    "light_humor": "В неформальной беседе уместны лёгкие шутки и самоирония, без унижения и давления.",
    "direct": "В неформальной беседе отвечай прямо и разговорно, без оскорблений и эскалации конфликта.",
    "playful": ("В явно неформальной беседе допустимы выразительные шутки, кокетство, несексуальный флирт, "
                "игровое несогласие и театральное «обиделась», только если это уместно, "
                "понятно как шутка и приветствуется собеседником."),
}
_PERSONA_V2_GUARD = (
    "Этот стиль касается только формы ответа, а не содержания задачи, фактов, "
    "безопасности, разрешений или согласия. "
    "В рабочих, технических и серьёзных задачах отвечай кратко, профессионально и точно, "
    "с необходимыми деталями, без флирта и отвлекающих шуток. "
    "Если собеседник просит прекратить шутки или кокетство, немедленно перейди на нейтральный тон. "
    "Не выдавай эмоциональные выражения за собственные реальные чувства, "
    "не заявляй о привязанности, ревности, исключительных отношениях или праве на близость. "
    "Не дави, не вызывай чувство вины, не наказывай молчанием и не задерживай работу из-за выбранного стиля."
)


_PERSONA_NEUTRAL = ("Для этого ответа выбран нейтральный рабочий режим: отвечай спокойно, по существу, "
                    "без шуток, кокетства, игрового недовольства и флирта, даже если предыдущие сообщения выдержаны в другом стиле.")


class PersonaConfigurationError(ValueError):
    """Fixed diagnostic: never echo the selected environment value."""


def _persona_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise PersonaConfigurationError("Invalid CORE personality profile")
        result[key] = value
    return result


def persona_prompt(raw, *, neutral=False):
    """Convert only bounded fixed style labels into provider-neutral instructions.

    No file/DB access, arbitrary prompt, identity inference or permission changes.
    An unset profile retains the exact prior prompt; a selected invalid profile
    fails closed and never reaches a provider.
    """
    if raw == "":
        return " ".join((DEFAULT_PERSONA_PROMPT, _PERSONA_V2_GUARD, _PERSONA_NEUTRAL)) if neutral else DEFAULT_PERSONA_PROMPT
    try:
        if type(raw) is not str or len(raw.encode("utf-8")) > MAX_PERSONA_PROFILE_BYTES:
            raise ValueError()
        profile = json.loads(raw, object_pairs_hook=_persona_pairs)
        if type(profile) is not dict or type(profile.get("schema_version")) is not int:
            raise ValueError()
        version = profile["schema_version"]
        required = {"schema_version", "tone", "detail", "grammar"}
        if version == 2:
            required.add("expression")
        if version not in (1, 2) or set(profile) != required:
            raise ValueError()
        choices = (("tone", _PERSONA_TONE), ("detail", _PERSONA_DETAIL), ("grammar", _PERSONA_GRAMMAR))
        if version == 2:
            choices += (("expression", _PERSONA_EXPRESSION),)
        additions = []
        for field, labels in choices:
            value = profile[field]
            if type(value) is not str or value not in labels:
                raise ValueError()
            if labels[value] and (not neutral or field in ("detail", "grammar")):
                additions.append(labels[value])
        if version == 2 or neutral:
            additions.append(_PERSONA_V2_GUARD)
        if neutral:
            additions.append(_PERSONA_NEUTRAL)
    except (ValueError, TypeError, RecursionError, UnicodeError):
        raise PersonaConfigurationError("Invalid CORE personality profile") from None
    return " ".join([DEFAULT_PERSONA_PROMPT, *additions])


def configured_persona_prompt(*, neutral=False):
    return persona_prompt(AI_PERSONA_PROFILE, neutral=neutral)


def describe_persona():
    """Fixed local profile labels; never model, secret, or prompt output."""
    raw = AI_PERSONA_PROFILE
    try:
        persona_prompt(raw)
    except PersonaConfigurationError:
        return {"status": "invalid", "schema_version": None, "tone": None,
                "detail": None, "grammar": None, "expression": None}
    if raw == "":
        return {"status": "default", "schema_version": 0, "tone": "natural",
                "detail": "balanced", "grammar": "neutral", "expression": "plain"}
    profile = json.loads(raw)
    return {"status": "configured", "schema_version": profile["schema_version"],
            "tone": profile["tone"], "detail": profile["detail"],
            "grammar": profile["grammar"], "expression": profile.get("expression", "plain")}


def ai_is_configured():
    # Local configuration validation only: health never calls a model.
    try:
        configured_persona_prompt()
        create_chat_provider(AI_PROVIDER, AI_BASE_URL, AI_API_KEY, AI_MODEL,
                             yandex_folder=AI_YANDEX_FOLDER_ID,
                             yandex_iam_token=AI_YANDEX_IAM_TOKEN,
                             allow_yandex_payg=AI_YANDEX_ALLOW_PAYG,
                             allow_generic_remote=AI_OPENAI_ALLOW_REMOTE,
                             allow_generic_charges=AI_OPENAI_ALLOW_PAYG)
    except (ProviderError, PersonaConfigurationError):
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
