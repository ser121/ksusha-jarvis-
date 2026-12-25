"""Actual loopback HTTP and synthetic voice lifecycle; no recorded speech or network."""
import asyncio
from collections import deque
import http.client
import json
from pathlib import Path
import tempfile
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, MagicMock

from fastapi import HTTPException
from starlette.datastructures import Headers
from backend import main
from backend.chat_capacity import ChatCapacity
from voice.service import AudioSample, VoiceService
from voice.yandex_stt import MAX_WAV_BYTES
from test_yandex_stt import wav
from test_http_integration import env_for, local_api, request, TOKEN

TTS="/voice/synthesize"
STT="/voice/transcribe"
JSON_BODY=b'{"text":"fixture","confirm_external":true}'
FIXTURE_AUDIO=b"ID3-synthetic-not-a-playable-recording"
SETUP="""
from backend import main
from voice.service import VoiceService, AudioSample
class Stub:
 def transcribe(self,audio,*,locale):
  return "fixture transcript"
 def synthesize(self,text,*,locale):
  return AudioSample(b"ID3-synthetic-not-a-playable-recording","audio/mpeg")
stub=Stub()
main.get_voice_service=lambda: VoiceService(stt=stub,tts=stub,max_synthesis_chars=500)
"""


def headers_for(path, *, auth=True):
    headers={"Content-Type":"application/json" if path==TTS else "audio/wav"}
    if path==STT:
        headers["X-Voice-Confirm"]="true"
    if auth:
        headers["X-API-Key"]=TOKEN
    return headers


def raw(port,path,body,*,chunked=False,**extra):
    headers=headers_for(path)
    headers.update(extra)
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
    try:
        conn.request("POST",path,body=body,headers=headers,encode_chunked=chunked)
        response=conn.getresponse()
        payload=response.read()
        if response.headers.get("Content-Type","").startswith("application/json"):
            payload=json.loads(payload)
        return response.status,response.headers,payload
    finally:
        conn.close()


def incomplete(port,path,*,auth=True,declared=100,extra=None):
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=4)
    conn.putrequest("POST",path)
    headers=headers_for(path,auth=auth)
    headers["Content-Length"]=str(declared)
    headers.update(extra or {})
    for k,v in headers.items():
        conn.putheader(k,v)
    conn.endheaders()
    conn.send(b"{")
    return conn


class VoiceHeaderTests(unittest.TestCase):
    def req(self,values):
        return SimpleNamespace(headers=Headers(raw=[(k.encode(),v.encode()) for k,v in values]))

    def test_strict_header_values_and_ambiguous_framing(self):
        for media,values,expected in (
            ("application/json",[("content-type","application/json"),("content-type","text/plain")],415),
            ("application/json",[("content-type","application/json; charset=utf-16")],415),
            ("application/json",[("content-type","application/json; charset=utf-8; charset=utf-8")],415),
            ("audio/wav",[("content-type","audio/wav; charset=utf-8")],415),
            ("application/json",[("content-type","application/json"),("content-encoding","gzip")],415),
            ("application/json",[("content-type","application/json"),("content-encoding","identity"),("content-encoding","identity")],415),
            ("application/json",[("content-type","application/json"),("content-length","-1")],400),
            ("application/json",[("content-type","application/json"),("content-length","1,1")],400),
            ("application/json",[("content-type","application/json"),("content-length","1"),("content-length","1")],400),
            ("application/json",[("content-type","application/json"),("transfer-encoding","chunked"),("content-length","1")],400),
            ("application/json",[("content-type","application/json"),("transfer-encoding","gzip")],400),
            ("application/json",[("content-type","application/json"),("content-length","8193")],413),
        ):
            with self.subTest(values=values),self.assertRaises(HTTPException) as error:
                main.validate_voice_headers(self.req(values),media,8192)
            self.assertEqual(error.exception.status_code,expected)
        self.assertEqual(main.validate_voice_headers(self.req([("content-type","application/json; charset=UTF-8"),
                                                            ("content-length","99")]),"application/json",8192),99)
        self.assertIsNone(main.validate_voice_headers(self.req([("content-type","audio/wav"),
                                                              ("transfer-encoding","chunked")]),"audio/wav",MAX_WAV_BYTES))


class VoiceBoundsHttpTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)

    def test_auth_and_disabled_refuse_incomplete_body_before_read_and_declared_oversize(self):
        with local_api(env_for(self.root)) as port:
            for path,limit in ((TTS,main.VOICE_REQUEST_BYTES),(STT,MAX_WAV_BYTES)):
                for auth,declared,expected in ((False,100,401),(True,100,503),(True,limit+1,413)):
                    with self.subTest(path=path,auth=auth,expected=expected):
                        conn=incomplete(port,path,auth=auth,declared=declared)
                        try:
                            result=conn.getresponse()
                            self.assertEqual((result.status,result.headers["Cache-Control"]),(expected,"no-store"))
                            result.read()
                        finally:
                            conn.close()

    def test_bounds_strict_utf8_and_invalid_payloads_do_not_consume_transport_quota(self):
        with local_api(env_for(self.root),setup_code=SETUP) as port:
            for body,extra,expected in (
                (b'{"text":"private-marker","confirm_external":true,"text":"duplicate"}',{},422),
                (b'{"text":"\xff","confirm_external":true}',{},422),
                ('{"text":"fixture","confirm_external":true}'.encode("utf-16"),{},422),
                (JSON_BODY,{"Content-Encoding":"gzip"},415),
                (JSON_BODY,{"Content-Type":"application/json; charset=utf-16"},415),
                (JSON_BODY,{},200),
            ):
                code,h,result=raw(port,TTS,body,**extra)
                self.assertEqual((code,h["Cache-Control"]),(expected,"no-store"))
                if code!=200:
                    self.assertNotIn("private-marker",str(result))
            for path,limit in ((TTS,main.VOICE_REQUEST_BYTES),(STT,MAX_WAV_BYTES)):
                code,h,_=raw(port,path,[b"x"*limit,b"x"],chunked=True)
                self.assertEqual((code,h["Cache-Control"]),(413,"no-store"))
            self.assertEqual(raw(port,STT,wav(),**{"Content-Encoding":"gzip"})[0],415)
            self.assertEqual(raw(port,STT,wav(),**{"X-Voice-Confirm":"false"})[0],422)
            self.assertEqual(raw(port,STT,wav(channels=2))[0],422)
            # One valid TTS above + five valid STT; invalid requests spent no transport attempts.
            for _ in range(5):
                self.assertEqual(raw(port,STT,wav())[0],200)
            self.assertEqual(raw(port,TTS,JSON_BODY)[0],429)

    def test_shared_prebody_admission_and_both_body_timeouts(self):
        setup=SETUP+f"""
root=__import__("pathlib").Path({str(self.root)!r})
original=main.read_voice_body
main.VOICE_JSON_BODY_TIMEOUT_SECONDS=1.5
main.VOICE_AUDIO_BODY_TIMEOUT_SECONDS=1.5
async def observed(*args,**kwargs):
 (root/"body-entered").touch()
 return await original(*args,**kwargs)
main.read_voice_body=observed
"""
        with local_api(env_for(self.root),setup_code=setup) as port:
            for first,second,body in ((TTS,STT,wav()),(STT,TTS,JSON_BODY)):
                marker=self.root/"body-entered"
                marker.unlink(missing_ok=True)
                conn=incomplete(port,first)
                try:
                    deadline=time.monotonic()+2
                    while not marker.exists() and time.monotonic()<deadline:
                        time.sleep(.005)
                    self.assertTrue(marker.exists())
                    code,h,_=raw(port,second,body)
                    self.assertEqual((code,h["Cache-Control"]),(429,"no-store"))
                    response=conn.getresponse()
                    self.assertEqual((response.status,response.headers["Cache-Control"]),(408,"no-store"))
                    response.read()
                finally:
                    conn.close()
            # Body timeouts and busy refusal do not consume attempt quota.
            for _ in range(6):
                self.assertEqual(raw(port,STT,wav())[0],200)
            self.assertEqual(raw(port,TTS,JSON_BODY)[0],429)


class VoiceCancellationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.capacity=ChatCapacity(1)
        self.addCleanup(self.capacity.shutdown)
        p=patch.multiple(main,VOICE_CAPACITY=self.capacity,_voice_busy=False,_voice_attempts=deque())
        p.start()
        self.addCleanup(p.stop)

    def req(self,path,body,*,stream=None):
        async def ordinary():
            yield body
        return SimpleNamespace(headers=Headers(headers_for(path)),stream=stream or ordinary)

    async def wait_for_event(self,event):
        async with asyncio.timeout(3):
            while not event.is_set():
                await asyncio.sleep(.005)

    async def test_cancel_before_body_completion_releases_without_transport(self):
        entered=asyncio.Event()
        async def partial():
            entered.set()
            yield b"{"
            await asyncio.Event().wait()
        stub=MagicMock()
        with patch.object(main,"get_voice_service",return_value=VoiceService(tts=stub,stt=stub)):
            pending=asyncio.create_task(main.synthesize_voice_http(self.req(TTS,b"",stream=partial)))
            await asyncio.wait_for(entered.wait(),timeout=3)
            self.assertIsNone(self.capacity.try_acquire())
            pending.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await pending
            lease=self.capacity.try_acquire()
            self.assertIsNotNone(lease)
            lease.close()
            stub.synthesize.assert_not_called()
            self.assertEqual(len(main._voice_attempts),0)

    async def test_cancel_during_provider_call_retains_admission_and_transport_slots(self):
        entered,release=Event(),Event()
        stub=MagicMock()
        def hold(text,*,locale):
            entered.set()
            if not release.wait(5):
                raise AssertionError("fixture timeout")
            return AudioSample(FIXTURE_AUDIO,"audio/mpeg")
        stub.synthesize.side_effect=hold
        stub.transcribe.return_value="fixture transcript"
        with patch.object(main,"get_voice_service",return_value=VoiceService(tts=stub,stt=stub,max_synthesis_chars=500)):
            pending=asyncio.create_task(main.synthesize_voice_http(self.req(TTS,JSON_BODY)))
            try:
                await self.wait_for_event(entered)
                pending.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await pending
                self.assertTrue(main._voice_busy)
                self.assertIsNone(self.capacity.try_acquire())
                async def no_read():
                    raise AssertionError("busy request read body")
                    yield b""
                with self.assertRaises(HTTPException) as error:
                    await main.transcribe_voice_http(self.req(STT,b"",stream=no_read))
                self.assertEqual(error.exception.status_code,429)
                stub.transcribe.assert_not_called()
            finally:
                release.set()
            async with asyncio.timeout(3):
                while True:
                    lease=self.capacity.try_acquire()
                    if lease is not None:
                        lease.close()
                        break
                    await asyncio.sleep(.005)
            self.assertFalse(main._voice_busy)
            self.assertEqual(await main.transcribe_voice_http(self.req(STT,wav())),
                             {"text":"fixture transcript"})
            self.assertEqual(len(main._voice_attempts),2)
