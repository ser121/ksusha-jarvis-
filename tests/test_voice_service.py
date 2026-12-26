import unittest
from unittest.mock import Mock

from backend import main
from voice.service import AudioSample, MAX_AUDIO_BYTES, MAX_TEXT_CHARS, VoiceService, VoiceUnavailable


class VoiceServiceTests(unittest.TestCase):
    def test_disabled_default_does_not_accept_audio_or_text(self):
        service = VoiceService()
        self.assertFalse(service.capabilities()["transcription"])
        self.assertFalse(service.capabilities()["synthesis"])
        self.assertFalse(service.capabilities()["speaker_verification"])
        self.assertFalse(service.capabilities()["continuous_listening"])
        with self.assertRaises(VoiceUnavailable):
            service.transcribe(AudioSample(b"", "audio/webm"))
        with self.assertRaises(VoiceUnavailable):
            service.synthesize("synthetic text")

    def test_input_checks_before_call_to_fake_provider(self):
        stub = Mock()
        stub.transcribe.return_value = "synthetic transcript"
        service = VoiceService(stt=stub)
        for sample in (AudioSample(b"not audio", "audio/wav"), AudioSample(b"OggS", "audio/webm"),
                       AudioSample(b"OggS" + b"x" * MAX_AUDIO_BYTES, "audio/ogg")):
            with self.assertRaises(ValueError):
                service.transcribe(sample)
        stub.transcribe.assert_not_called()
        # Header-only fixture: not an actual or playable recording.
        sample = AudioSample(b"OggS-test-fixture", "audio/ogg; codecs=opus")
        self.assertEqual(service.transcribe(sample), "synthetic transcript")
        stub.transcribe.assert_called_once_with(AudioSample(sample.data, "audio/ogg"), locale="ru-RU")

    def test_synthesis_rejects_bad_text_without_calling_provider(self):
        stub = Mock()
        service = VoiceService(tts=stub)
        for text in ("", " " * 3, "x" * (MAX_TEXT_CHARS + 1)):
            with self.assertRaises(ValueError):
                service.synthesize(text)
        stub.synthesize.assert_not_called()

    def test_capability_route_is_auth_required_and_disabled(self):
        self.assertFalse(main.voice_capabilities()["transcription"])
        route = next(route for route in main.app.routes if route.path == "/voice/capabilities")
        self.assertIn(main.require_api_token, [dependency.call for dependency in route.dependant.dependencies])


if __name__ == "__main__":
    unittest.main()
