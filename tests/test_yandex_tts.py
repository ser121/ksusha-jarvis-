"""Synthetic SpeechKit contract and actual local HTTP; no external audio calls."""
from pathlib import Path
import tempfile
from collections import deque
from fastapi import HTTPException
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs
from urllib.error import HTTPError

from backend import main
from voice.service import AudioSample, VoiceUnavailable, VoiceService
from voice.yandex_tts import YandexSpeechKitTTS, VoiceProviderError, ENDPOINT, MAX_TTS_AUDIO_BYTES
from test_http_integration import env_for, local_api, request

FIXTURE = b"ID3-synthetic-not-a-playable-recording"


class YandexTTSTests(unittest.TestCase):
    def make_provider(self):
        return YandexSpeechKitTTS("synthetic-key", allow_payg=True)

    def test_explicit_config_and_no_network_on_capabilities(self):
        for key, allowed, voice in (("", True, "marina"), ("key", False, "marina"),
                                    ("key", True, "unknown"), ("key\n", True, "marina")):
            with self.assertRaises(VoiceUnavailable):
                YandexSpeechKitTTS(key, allow_payg=allowed, voice=voice)
        with patch("urllib.request.OpenerDirector.open") as send, patch.multiple(
                main, VOICE_PROVIDER="yandex_tts", VOICE_YANDEX_API_KEY="synthetic-key",
                VOICE_YANDEX_ALLOW_PAYG=True, VOICE_YANDEX_VOICE="marina"):
            caps = main.voice_capabilities()
            self.assertTrue(caps["synthesis"] and caps["synthesis_external"])
            self.assertFalse(caps["transcription"])
            self.assertEqual(caps["max_synthesis_chars"], 500)
            send.assert_not_called()

    def test_exact_request_and_response(self):
        provider = self.make_provider()
        response = MagicMock()
        response.__enter__.return_value.headers = {"Content-Type": "application/octet-stream"}
        response.__enter__.return_value.read.return_value = FIXTURE
        with patch.object(provider._opener,"open",return_value=response) as send:
            result = provider.synthesize("Привет, К-01", locale="ru-RU")
        req = send.call_args.args[0]
        self.assertEqual(req.full_url,ENDPOINT)
        self.assertEqual(req.get_header("Authorization"),"Api-Key synthetic-key")
        self.assertEqual(req.get_header("X-data-logging-enabled"),"false")
        self.assertEqual(parse_qs(req.data.decode()), {"text":["Привет, К-01"],"lang":["ru-RU"],
            "voice":["marina"],"format":["mp3"],"speed":["1.0"]})
        self.assertEqual(result,AudioSample(FIXTURE,"audio/mpeg"))
        response.__enter__.return_value.read.assert_called_once_with(MAX_TTS_AUDIO_BYTES+1)
        with self.assertRaises(ValueError):
            result.checked()  # MP3 output is not claimed as supported STT input.

    def test_bad_text_locale_and_bad_response(self):
        provider=self.make_provider()
        with patch.object(provider._opener,"open") as send:
            for text,locale in (("x"*501,"ru-RU"),("x","en-US"),(" ","ru-RU"),("\ud800","ru-RU")):
                with self.assertRaises(ValueError):
                    provider.synthesize(text,locale=locale)
            send.assert_not_called()
        for mime,raw in (("application/json",FIXTURE),("audio/mpeg",b"<html>not audio"),
                         ("audio/mpeg",b"ID3"+b"x"*MAX_TTS_AUDIO_BYTES)):
            response=MagicMock()
            response.__enter__.return_value.headers={"Content-Type":mime}
            response.__enter__.return_value.read.return_value=raw
            with patch.object(provider._opener,"open",return_value=response), self.assertRaises(VoiceProviderError):
                provider.synthesize("Тест",locale="ru-RU")

    def test_no_retry_redirect_error_or_body_leak(self):
        provider=self.make_provider()
        for status in (307,401,429,500):
            error=HTTPError(ENDPOINT,status,"private-token-or-text",{},None)
            with patch.object(provider._opener,"open",side_effect=error) as send, self.assertRaises(VoiceProviderError) as caught:
                provider.synthesize("Тест",locale="ru-RU")
            self.assertEqual(send.call_count,1)
            self.assertNotIn("private",str(caught.exception))

    def test_busy_and_failed_attempt_release_guard(self):
        stub=MagicMock()
        stub.synthesize.side_effect=VoiceProviderError("private-error")
        data=main.VoiceSynthesisRequest(text="Тест",confirm_external=True)
        with patch.multiple(main,_voice_busy=True,_voice_attempts=deque()), \
             patch.object(main,"get_voice_service",return_value=VoiceService(tts=stub)):
            with self.assertRaises(HTTPException) as busy:
                main.synthesize_voice(data)
            self.assertEqual(busy.exception.status_code,429)
            stub.synthesize.assert_not_called()
            main._voice_busy=False
            with self.assertRaises(HTTPException) as failed:
                main.synthesize_voice(data)
            self.assertEqual(failed.exception.status_code,502)
            self.assertNotIn("private",failed.exception.detail)
            self.assertFalse(main._voice_busy)
            stub.synthesize.side_effect=None
            stub.synthesize.return_value=AudioSample(FIXTURE,"audio/mpeg")
            self.assertEqual(main.synthesize_voice(data).body,FIXTURE)
            self.assertEqual(len(main._voice_attempts),2)

    def test_http_disabled_auth_and_enabled_fake_response_rate_limit(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            route="/voice/synthesize"
            body={"text":"Синтетический тест","confirm_external":True}
            with local_api(env_for(root)) as port:
                self.assertEqual(request(port,route,method="POST",body=body,auth=False)[0],401)
                self.assertEqual(request(port,route,method="POST",body=body)[0],503)
                # Disabled synthesis is refused before JSON body parsing.
                self.assertEqual(request(port,route,method="POST",body={**body,"confirm_external":"true"})[0],503)
                self.assertEqual(request(port,route,method="POST",body={**body,"text":"x"*9000})[0],413)
            setup="from backend import main\nfrom voice.service import VoiceService,AudioSample\nclass Stub:\n def synthesize(self,text,*,locale):\n  return AudioSample(b'ID3-synthetic-not-a-playable-recording','audio/mpeg')\nmain.get_voice_service=lambda: VoiceService(tts=Stub(),max_synthesis_chars=500)"
            with local_api(env_for(root),setup_code=setup) as port:
                self.assertEqual(request(port,route,method="POST",body={**body,"confirm_external":False})[0],422)
                self.assertEqual(request(port,route,method="POST",body={**body,"voice":"other"})[0],422)
                for _ in range(6):
                    code,headers,result=request(port,route,method="POST",body=body)
                    self.assertEqual(code,200)
                    self.assertEqual(headers["Cache-Control"],"no-store")
                    self.assertEqual(headers["Content-Type"],"audio/mpeg")
                    self.assertEqual(result,FIXTURE)
                code,headers,_=request(port,route,method="POST",body=body)
                self.assertEqual(code,429)
                self.assertEqual(headers["Retry-After"],"60")
