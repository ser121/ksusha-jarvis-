"""STT uses canonical synthetic PCM fixtures and mock transport only."""
import json
import http.client
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.parse import urlsplit, parse_qs

from backend import main
from voice.service import AudioSample, VoiceUnavailable
from voice.yandex_tts import VoiceProviderError
from voice.yandex_stt import YandexSpeechKitSTT, pcm_from_wav, STT_ENDPOINT, MAX_PCM_BYTES, MAX_WAV_BYTES
from test_http_integration import env_for, local_api, request, OPENER, TOKEN
import urllib.request


def wav(pcm=b"\0\0"*80, rate=16000, channels=1, bits=16):
    align=channels*bits//8
    return struct.pack("<4sI4s4sIHHIIHH4sI",b"RIFF",36+len(pcm),b"WAVE",b"fmt ",16,
                       1,channels,rate,rate*align,align,bits,b"data",len(pcm))+pcm


def raw_request(port, raw, *, confirm="true", mime="audio/wav", auth=True):
    headers={"Content-Type":mime,"X-Voice-Confirm":confirm}
    if auth: headers["X-API-Key"]=TOKEN
    req=urllib.request.Request(f"http://127.0.0.1:{port}/voice/transcribe",data=raw,headers=headers)
    try: resp=OPENER.open(req,timeout=5)
    except HTTPError as error: resp=error
    with resp:
        return resp.status, resp.headers, json.loads(resp.read())


class YandexSTTTests(unittest.TestCase):
    def make_provider(self):
        return YandexSpeechKitSTT("fixture-key",allow_payg=True,allow_stt=True)

    def test_strict_wav_validation_and_exact_max(self):
        self.assertEqual(pcm_from_wav(AudioSample(wav(),"audio/wav")),b"\0\0"*80)
        self.assertEqual(len(pcm_from_wav(AudioSample(wav(b"\0"*MAX_PCM_BYTES),"audio/wav"))),MAX_PCM_BYTES)
        for raw,mime in ((wav(rate=44100),"audio/wav"),(wav(channels=2),"audio/wav"),
                         (wav(bits=8),"audio/wav"),(wav(b"1"),"audio/wav"),
                         (wav(b""),"audio/wav"),(wav()+b"junk","audio/wav"),
                         (wav()[:-1],"audio/wav"),(wav(),"audio/mp4"),
                         (b"\x00\x00\x00\x20ftypmp4","audio/wav"),
                         (wav(b"\0"*(MAX_PCM_BYTES+2)),"audio/wav")):
            with self.subTest(mime=mime,size=len(raw)),self.assertRaises(ValueError):
                pcm_from_wav(AudioSample(raw,mime))

    def test_explicit_config_no_network_and_separate_stt_flag(self):
        for payg,stt,key in ((False,True,"fixture"),(True,False,"fixture"),(True,True,"\n")):
            with self.assertRaises(VoiceUnavailable):
                YandexSpeechKitSTT(key,allow_payg=payg,allow_stt=stt)
        with patch("urllib.request.OpenerDirector.open") as send,patch.multiple(
                main,VOICE_PROVIDER="yandex_speechkit",VOICE_YANDEX_API_KEY="fixture",
                VOICE_YANDEX_ALLOW_PAYG=True,VOICE_YANDEX_ALLOW_STT=False):
            self.assertFalse(main.voice_capabilities()["transcription"])
            with patch.object(main,"VOICE_YANDEX_ALLOW_STT",True):
                caps=main.voice_capabilities()
                self.assertTrue(caps["transcription"])
                self.assertEqual(caps["transcription_audio_type"],"audio/wav")
                self.assertEqual(caps["transcription_max_audio_bytes"],MAX_WAV_BYTES)
            send.assert_not_called()

    def test_exact_lpcm_transport_and_bounded_result(self):
        provider=self.make_provider();res=MagicMock()
        res.__enter__.return_value.headers={"Content-Type":"application/json"}
        res.__enter__.return_value.read.return_value=json.dumps({"result":"Привет"}).encode()
        with patch.object(provider._opener,"open",return_value=res) as send:
            self.assertEqual(provider.transcribe(AudioSample(wav(),"audio/wav"),locale="ru-RU"),"Привет")
        req=send.call_args.args[0]
        self.assertEqual(req.full_url.split("?")[0],STT_ENDPOINT)
        self.assertEqual(parse_qs(urlsplit(req.full_url).query),{"lang":["ru-RU"],"topic":["general"],
                          "format":["lpcm"],"sampleRateHertz":["16000"]})
        self.assertEqual(req.data,b"\0\0"*80)
        self.assertEqual(req.get_header("Authorization"),"Api-Key fixture-key")
        self.assertEqual(req.get_header("X-data-logging-enabled"),"false")
        res.__enter__.return_value.read.assert_called_once_with(32769)

    def test_malformed_and_oversize_response_no_retry(self):
        provider=self.make_provider()
        with patch.object(provider._opener,"open") as send,self.assertRaises(ValueError):
            provider.transcribe(AudioSample(wav(channels=2),"audio/wav"),locale="ru-RU")
        send.assert_not_called()
        for raw in (b"{}" ,b'{"result":""}',b'{"result":1}',b'{"result":"\\ud800"}',b"x"*32769):
            res=MagicMock();res.__enter__.return_value.headers={"Content-Type":"application/json"}
            res.__enter__.return_value.read.return_value=raw
            with patch.object(provider._opener,"open",return_value=res),self.assertRaises(VoiceProviderError):
                provider.transcribe(AudioSample(wav(),"audio/wav"),locale="ru-RU")
        err=HTTPError(STT_ENDPOINT,307,"private",{},None)
        with patch.object(provider._opener,"open",side_effect=err) as send,self.assertRaises(VoiceProviderError):
            provider.transcribe(AudioSample(wav(),"audio/wav"),locale="ru-RU")
        self.assertEqual(send.call_count,1)

    def test_actual_http_requires_auth_confirmation_format_and_shared_quota(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with local_api(env_for(root)) as port:
                self.assertEqual(raw_request(port,wav(),auth=False)[0],401)
                self.assertEqual(raw_request(port,wav(),confirm="false")[0],422)
                self.assertEqual(raw_request(port,wav(),mime="audio/mp4")[0],415)
                self.assertEqual(raw_request(port,wav())[0],503)
            setup="from backend import main\nfrom voice.service import VoiceService, AudioSample\nclass Stub:\n def transcribe(self,audio,*,locale):\n  return 'fixture transcript'\n def synthesize(self,text,*,locale):\n  return AudioSample(b'ID3-synthetic-not-a-playable-recording','audio/mpeg')\nstub=Stub()\nmain.get_voice_service=lambda: VoiceService(stt=stub,tts=stub,max_synthesis_chars=500)"
            with local_api(env_for(root),setup_code=setup) as port:
                self.assertEqual(raw_request(port,wav(channels=2))[0],422)
                # With pre-body declared-length refusal, do not attempt to
                # transmit the oversized payload while server closes it.
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                try:
                    conn.putrequest("POST","/voice/transcribe")
                    conn.putheader("Content-Type","audio/wav")
                    conn.putheader("X-Voice-Confirm","true")
                    conn.putheader("X-API-Key",TOKEN)
                    conn.putheader("Content-Length",str(MAX_WAV_BYTES+1))
                    conn.endheaders()
                    oversized=conn.getresponse()
                    self.assertEqual((oversized.status,oversized.headers["Cache-Control"]),(413,"no-store"))
                    oversized.read()
                finally:
                    conn.close()
                for _ in range(5):
                    code, headers, result=raw_request(port,wav())
                    self.assertEqual(code,200)
                    self.assertEqual(headers["Cache-Control"],"no-store")
                    self.assertEqual(result,{"text":"fixture transcript"})
                self.assertEqual(request(port,"/voice/synthesize",method="POST",
                        body={"text":"fixture","confirm_external":True})[0],200)
                code,headers,_=raw_request(port,wav())
                self.assertEqual(code,429)
                self.assertEqual(headers["Retry-After"],"60")
