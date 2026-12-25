"""VOICE contracts. No speech provider is configured or called by default."""
from dataclasses import dataclass
from typing import Protocol


MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_RECORD_SECONDS = 30
MAX_TEXT_CHARS = 2000
INPUT_TYPES = ("audio/webm", "audio/mp4", "audio/ogg", "audio/wav")


class VoiceUnavailable(Exception):
    pass


@dataclass(frozen=True)
class AudioSample:
    data: bytes
    content_type: str

    def checked(self, *, output: bool = False):
        if not isinstance(self.content_type, str):
            raise ValueError("Unsupported audio type")
        mime = self.content_type.split(";", 1)[0].strip().lower()
        allowed = (*INPUT_TYPES, "audio/mpeg") if output else INPUT_TYPES
        if mime not in allowed or not isinstance(self.data, bytes) or not 1 <= len(self.data) <= MAX_AUDIO_BYTES:
            raise ValueError("Unsupported audio type or size")
        signatures = {
            "audio/webm": self.data.startswith(b"\x1a\x45\xdf\xa3"),
            "audio/mp4": self.data[4:8] == b"ftyp",
            "audio/ogg": self.data.startswith(b"OggS"),
            "audio/wav": self.data.startswith(b"RIFF") and self.data[8:12] == b"WAVE",
            "audio/mpeg": len(self.data) >= 10 and (self.data.startswith(b"ID3") or
                          (self.data[0] == 0xff and self.data[1] & 0xe0 == 0xe0)),
        }
        if not signatures[mime]:
            raise ValueError("Audio container signature does not match declared type")
        return AudioSample(self.data, mime)


class SpeechToText(Protocol):
    def transcribe(self, audio: AudioSample, *, locale: str) -> str: ...


class TextToSpeech(Protocol):
    def synthesize(self, text: str, *, locale: str) -> AudioSample: ...


class VoiceService:
    def __init__(self, *, stt: SpeechToText | None = None, tts: TextToSpeech | None = None,
                 max_synthesis_chars: int = MAX_TEXT_CHARS):
        self._stt = stt
        self._tts = tts
        self._max_synthesis_chars = max_synthesis_chars

    def capabilities(self) -> dict:
        return {
            "transcription": self._stt is not None,
            # The pure speaker policy contract is not a recognition model.
            "speaker_verification": False,
            "continuous_listening": False,
            "synthesis": self._tts is not None,
            "locale": "ru-RU",
            "audio_types": list(INPUT_TYPES),
            "max_audio_bytes": MAX_AUDIO_BYTES,
            "max_record_seconds": MAX_RECORD_SECONDS,
            "max_text_chars": MAX_TEXT_CHARS,
            "max_synthesis_chars": self._max_synthesis_chars,
        }

    def transcribe(self, audio: AudioSample, *, locale: str = "ru-RU") -> str:
        if self._stt is None:
            raise VoiceUnavailable("Speech recognition provider is not configured")
        text = self._stt.transcribe(audio.checked(), locale=locale)
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TEXT_CHARS:
            raise ValueError("Invalid transcript")
        return text.strip()

    def synthesize(self, text: str, *, locale: str = "ru-RU") -> AudioSample:
        if self._tts is None:
            raise VoiceUnavailable("Speech synthesis provider is not configured")
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= self._max_synthesis_chars:
            raise ValueError("Invalid synthesis text length")
        audio = self._tts.synthesize(text.strip(), locale=locale)
        if not isinstance(audio, AudioSample):
            raise ValueError("Invalid provider audio result")
        return audio.checked(output=True)
