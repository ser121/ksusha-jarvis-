"""Opt-in SpeechKit v1 TTS; no network during construction or capability checks."""
import http.client
import re
import urllib.error
import urllib.parse
import urllib.request

from .service import AudioSample, VoiceUnavailable

ENDPOINT = "https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize"
MAX_TTS_CHARS = 500
MAX_TTS_FORM_BYTES = 8 * 1024
MAX_TTS_AUDIO_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 20
RUSSIAN_VOICES = frozenset({"marina", "jane", "omazh"})


class VoiceProviderError(Exception):
    """Sanitized upstream failure: never include remote response or credentials."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class YandexSpeechKitTTS:
    def __init__(self, api_key: str, *, allow_payg: bool, voice: str = "marina"):
        if (allow_payg is not True or voice not in RUSSIAN_VOICES
                or not isinstance(api_key, str) or not re.fullmatch(r"[!-~]{1,8192}", api_key)):
            raise VoiceUnavailable("Speech synthesis provider is not configured")
        self._api_key = api_key
        self._voice = voice
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def synthesize(self, text: str, *, locale: str) -> AudioSample:
        if locale != "ru-RU" or not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TTS_CHARS:
            raise ValueError("Invalid synthesis text or locale")
        try:
            body = urllib.parse.urlencode({"text": text.strip(), "lang": "ru-RU",
                                          "voice": self._voice, "format": "mp3", "speed": "1.0"}).encode("ascii")
        except UnicodeError:
            raise ValueError("Invalid synthesis text") from None
        if len(body) > MAX_TTS_FORM_BYTES:
            raise ValueError("Synthesis request too large")
        request = urllib.request.Request(
            ENDPOINT, data=body, method="POST",
            headers={"Authorization": f"Api-Key {self._api_key}",
                     "Content-Type": "application/x-www-form-urlencoded",
                     "Accept": "audio/mpeg, application/octet-stream",
                     "x-data-logging-enabled": "false"},
        )
        try:
            with self._opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                mime = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if mime not in {"audio/mpeg", "audio/mp3", "application/octet-stream"}:
                    raise VoiceProviderError("Invalid speech synthesis response")
                raw = response.read(MAX_TTS_AUDIO_BYTES + 1)
        except urllib.error.HTTPError as error:
            error.close()
            raise VoiceProviderError("Speech synthesis provider request failed") from None
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
            raise VoiceProviderError("Speech synthesis provider unavailable") from None
        if len(raw) > MAX_TTS_AUDIO_BYTES:
            raise VoiceProviderError("Invalid speech synthesis response")
        try:
            return AudioSample(raw, "audio/mpeg").checked(output=True)
        except ValueError:
            raise VoiceProviderError("Invalid speech synthesis response") from None
