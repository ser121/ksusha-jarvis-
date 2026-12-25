"""Authenticated bounded chat lifecycle; loopback API and synthetic workers only."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
import http.client
from pathlib import Path
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend import main
from backend.chat_capacity import ChatCapacity, ChatCapacityUnavailable
from test_http_integration import env_for, local_api, request, TOKEN


class CapacityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.capacity = ChatCapacity(1)
        self.addCleanup(self.capacity.shutdown)
        p=patch.object(main,"CHAT_CAPACITY",self.capacity)
        p.start()
        self.addCleanup(p.stop)

    async def wait_for_event(self,event):
        async with asyncio.timeout(3):
            while not event.is_set():
                await asyncio.sleep(.005)

    async def wait_for_slot(self):
        async with asyncio.timeout(3):
            while True:
                lease=self.capacity.try_acquire()
                if lease is not None:
                    lease.close()
                    return
                await asyncio.sleep(.005)

    async def test_cancel_during_read_releases_unsubmitted_slot(self):
        entered=asyncio.Event()
        async def hold(_):
            entered.set()
            await asyncio.Event().wait()
        with patch.object(main,"read_chat_request",side_effect=hold),patch.object(main,"chat") as work:
            pending=asyncio.create_task(main.chat_http(None))
            await asyncio.wait_for(entered.wait(),timeout=3)
            self.assertIsNone(self.capacity.try_acquire())
            with self.assertRaises(HTTPException) as limited:
                await main.chat_http(None)
            self.assertEqual(limited.exception.status_code,429)
            pending.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await pending
            work.assert_not_called()
            await self.wait_for_slot()

    async def test_running_worker_keeps_slot_after_asyncio_cancellation(self):
        entered,release=Event(),Event()
        marker=ContextVar("fixture_marker",default="missing")
        marker.set("copied")
        observed=[]
        def hold(_):
            observed.append(marker.get())
            entered.set()
            if not release.wait(5):
                raise AssertionError("fixture wait expired")
            return {"answer":"fixture"}
        with patch.object(main,"read_chat_request",return_value=main.ChatRequest(message="fixture")), \
             patch.object(main,"chat",side_effect=hold) as work:
            pending=asyncio.create_task(main.chat_http(None))
            try:
                await self.wait_for_event(entered)
                self.assertEqual(observed,["copied"])
                pending.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await pending
                self.assertIsNone(self.capacity.try_acquire())
                with self.assertRaises(HTTPException) as limited:
                    await main.chat_http(None)
                self.assertEqual(limited.exception.status_code,429)
                work.assert_called_once()
            finally:
                release.set()
            await self.wait_for_slot()

    async def test_body_and_worker_errors_and_submission_failure_release(self):
        with patch.object(main,"read_chat_request",side_effect=HTTPException(422,"fixture")):
            with self.assertRaises(HTTPException):
                await main.chat_http(None)
            await self.wait_for_slot()
        with patch.object(main,"read_chat_request",return_value=main.ChatRequest(message="fixture")):
            with patch.object(main,"chat",side_effect=HTTPException(503,"fixture")):
                with self.assertRaises(HTTPException):
                    await main.chat_http(None)
                await self.wait_for_slot()
            with patch.object(main,"chat",return_value={"answer":"fixture"}):
                self.assertEqual(await main.chat_http(None),{"answer":"fixture"})
            await self.wait_for_slot()
            queued=[]
            def submit_then_fail(callback):
                queued.append(callback)
                raise RuntimeError("private")
            with patch.object(self.capacity._executor,"submit",side_effect=submit_then_fail), \
                 patch.object(main,"chat") as work:
                with self.assertRaises(HTTPException) as failure:
                    await main.chat_http(None)
                self.assertEqual(failure.exception.status_code,503)
                self.assertNotIn("private",failure.exception.detail)
                # Reproduce an executor failure after enqueue, before start.
                self.assertEqual(len(queued),1)
                self.assertIsNone(queued[0]())
                work.assert_not_called()
                with self.assertRaises(ChatCapacityUnavailable):
                    self.capacity.try_acquire()
                with self.assertRaises(HTTPException) as failure:
                    await main.chat_http(None)
                self.assertEqual(failure.exception.status_code,503)
                work.assert_not_called()


class LeaseTests(unittest.TestCase):
    def test_default_capacity_two_and_double_close_not_overrelease(self):
        capacity=ChatCapacity()
        try:
            a,b=capacity.try_acquire(),capacity.try_acquire()
            self.assertIsNotNone(a)
            self.assertIsNotNone(b)
            self.assertIsNone(capacity.try_acquire())
            a.close()
            a.close()
            c=capacity.try_acquire()
            self.assertIsNotNone(c)
            self.assertIsNone(capacity.try_acquire())
            b.close()
            c.close()
        finally:
            capacity.shutdown()


class CapacityHttpTests(unittest.TestCase):
    def test_busy_before_body_processing_and_auth_priority_timeout_recovers(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            setup="import backend.main as m; from backend.chat_capacity import ChatCapacity; m.CHAT_CAPACITY=ChatCapacity(1); m.CHAT_BODY_TIMEOUT_SECONDS=1.5"
            with local_api(env_for(root),setup_code=setup) as port:
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                try:
                    conn.putrequest("POST","/chat")
                    conn.putheader("Content-Type","application/json")
                    conn.putheader("Content-Length","100")
                    conn.putheader("X-API-Key",TOKEN)
                    conn.endheaders()
                    conn.send(b"{")
                    start=time.monotonic()
                    while True:
                        # If admitted before the first connection enters, this
                        # would fail model config; once blocked, it must be 429.
                        code,headers,result=request(port,"/chat",method="POST",body={"message":"fixture"})
                        if code==429:
                            break
                        self.assertEqual(code,503)
                        self.assertLess(time.monotonic()-start,1)
                        time.sleep(.01)
                    self.assertEqual(headers["Cache-Control"],"no-store")
                    self.assertEqual(result["detail"],"Chat temporarily busy")
                    self.assertEqual(request(port,"/chat",method="POST",body={"message":"fixture"},auth=False)[0],401)
                    response=conn.getresponse()
                    self.assertEqual((response.status,response.headers["Cache-Control"]),(408,"no-store"))
                    response.read()
                finally:
                    conn.close()
                self.assertEqual(request(port,"/chat",method="POST",body={"message":"fixture"})[0],503)
            self.assertFalse((root/"memory.sqlite3").exists())

    def test_memory_and_provider_steps_hold_same_slot_then_release(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            setup=f"""
import backend.main as m
from backend.chat_capacity import ChatCapacity
from backend.providers import OpenAICompatibleProvider
import time
from pathlib import Path
m.CHAT_CAPACITY=ChatCapacity(1)
root=Path({str(root)!r})
def hold(stage):
    (root/(stage+"-entered")).touch()
    deadline=time.monotonic()+4
    while not (root/(stage+"-release")).exists():
        if time.monotonic()>deadline:
            raise RuntimeError("fixture timeout")
        time.sleep(.005)
def fixture_memory(self, profile):
    hold("memory")
    return []
def fixture_provider(self, req):
    hold("provider")
    return "synthetic"
m.MemoryStore.list_chat_candidates=fixture_memory
OpenAICompatibleProvider._send=fixture_provider
"""
            with local_api(env_for(root,AI_API_KEY="fixture",AI_MODEL="fixture",
                                   AI_BASE_URL="http://127.0.0.1:8000/v1"),setup_code=setup) as port, \
                 ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(request,port,"/chat",method="POST",body={"message":"fixture"})
                try:
                    for stage in ("memory","provider"):
                        start=time.monotonic()
                        while not (root/(stage+"-entered")).exists():
                            self.assertLess(time.monotonic()-start,3)
                            time.sleep(.005)
                        code,headers,_=request(port,"/chat",method="POST",body={"message":"fixture"})
                        self.assertEqual((code,headers["Cache-Control"]),(429,"no-store"))
                        (root/(stage+"-release")).touch()
                    code,_,result=future.result(timeout=5)
                    self.assertEqual((code,result["answer"]),(200,"synthetic"))
                    self.assertEqual(request(port,"/chat",method="POST",body={"message":"fixture"})[0],200)
                finally:
                    for stage in ("memory","provider"):
                        (root/(stage+"-release")).touch()
