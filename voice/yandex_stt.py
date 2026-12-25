"""Strict mono PCM SpeechKit STT. No media conversion or storage."""
import http.client
import json
import re
import struct
import urllib.error
import urllib.parse
import urllib.request

from .service import AudioSample, VoiceUnavailable, MAX_TEXT_CHARS
from .yandex_tts import VoiceProviderError, _NoRedirect, TIMEOUT_SECONDS

STT_ENDPOINT = "https://stt.api.cloud.yandex.net/speech/v1/stt:recognize"
SAMPLE_RATE = 16000
MAX_PCM_BYTES = SAMPLE_RATE * 2 * 30
MAX_WAV_BYTES = 44 + MAX_PCM_BYTES
MAX_STT_RESPONSE_BYTES = 32 * 1024


def pcm_from_wav(audio: AudioSample) -> bytes:
    """Accept only the canonical 44-byte PCM WAV header plus exact samples.

    No metadata chunks, compressed formats, guessed encodings, or resampling.
    This is deliberately narrower than a general WAV decoder.
    """
    raw = audio.data
    if (audio.content_type != "audio/wav" or not isinstance(raw, bytes)
            or not 46 <= len(raw) <= MAX_WAV_BYTES):
        raise ValueError("Expected bounded mono 16 kHz PCM WAV")
    try:
        riff, size, wave, fmt, fmt_size, encoding, channels, rate, byte_rate, align, bits, data, data_size = (
            struct.unpack("<4sI4s4sIHHIIHH4sI", raw[:44]))
    except struct.error:
        raise ValueError("Invalid PCM WAV header") from None
    if ((riff, wave, fmt, fmt_size, encoding, channels, rate, byte_rate, align, bits, data) !=
            (b"RIFF", b"WAVE", b"fmt ", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16, b"data")
            or size != len(raw) - 8 or data_size != len(raw) - 44
            or not 2 <= data_size <= MAX_PCM_BYTES or data_size % 2):
        raise ValueError("Invalid mono 16 kHz PCM WAV")
    return raw[44:]


class YandexSpeechKitSTT:
    def __init__(self, api_key: str, *, allow_payg: bool, allow_stt: bool):
        if (allow_payg is not True or allow_stt is not True or not isinstance(api_key, str)
                or not re.fullmatch(r"[!-~]{1,8192}", api_key)):
            raise VoiceUnavailable("Speech recognition provider is not configured")
        self._api_key = api_key
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def transcribe(self, audio: AudioSample, *, locale: str) -> str:
        if locale != "ru-RU":
            raise ValueError("Unsupported speech locale")
        pcm = pcm_from_wav(audio)
        query = urllib.parse.urlencode({"lang": "ru-RU", "topic": "general",
                                        "format": "lpcm", "sampleRateHertz": SAMPLE_RATE})
        request = urllib.request.Request(
            STT_ENDPOINT + "?" + query, data=pcm, method="POST",
            headers={"Authorization": f"Api-Key {self._api_key}",
                     "Content-Type": "application/octet-stream", "Accept": "application/json",
                     "x-data-logging-enabled": "false"},
        )
        try:
            with self._opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                if response.headers.get("Content-Type","").split(";",1)[0].strip().lower() != "application/json":
                    raise VoiceProviderError("Invalid speech recognition response")
                raw = response.read(MAX_STT_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as error:
            error.close()
            raise VoiceProviderError("Speech recognition provider request failed") from None
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
            raise VoiceProviderError("Speech recognition provider unavailable") from None
        if len(raw) > MAX_STT_RESPONSE_BYTES:
            raise VoiceProviderError("Invalid speech recognition response")
        try:
            result = json.loads(raw.decode("utf-8"))["result"]
            if not isinstance(result, str) or not 1 <= len(result.strip()) <= MAX_TEXT_CHARS:
                raise ValueError
            result.encode("utf-8")  # no unpaired surrogate in response
        except (ValueError, KeyError, TypeError, RecursionError):
            raise VoiceProviderError("Invalid or empty speech recognition response") from None
        return result.strip()
