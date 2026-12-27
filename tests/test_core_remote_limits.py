"""Remote attempt accounting; all outbound transports patched or blocked."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch, MagicMock

from backend import config, core_limits
from backend.providers import (OpenAICompatibleProvider, YandexChatProvider,
    ProviderRateLimit, ProviderConfigurationError, ProviderTimeout, ProviderInputError)
from test_http_integration import env_for, local_api, request


class RemoteLimitTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.limiter = core_limits.RemoteAttemptLimiter(
            attempts=3, window_seconds=60, concurrency=1, clock=lambda: self.now)
        p = patch.object(core_limits, "REMOTE_LIMITER", self.limiter)
        p.start()
        self.addCleanup(p.stop)

    def generic(self, **kw):
        return OpenAICompatibleProvider("https://synthetic.invalid/v1", "fixture-key", "fixture-model",
            allow_remote=True, allow_remote_charges=True, **kw)

    @staticmethod
    def yandex(mode):
        return YandexChatProvider(mode, "fixture", "gpt://fixture/model", "fixture-key",
                                  allow_payg=True)

    @staticmethod
    def response():
        result = MagicMock()
        result.__enter__.return_value.read.return_value = b'{"choices":[{"message":{"content":"fixture"}}]}'
        return result

    def test_strict_limits_env(self):
        default = core_limits.RemoteAttemptLimiter.from_env({})
        self.assertEqual((default.attempts, default.window_seconds, default.concurrency), (12,600,2))
        for key,bad in (
            ("AI_REMOTE_MAX_ATTEMPTS", ("", "0", "121", "10.0", " 12", "true", "-1", "9"*20)),
            ("AI_REMOTE_WINDOW_SECONDS", ("59", "86401", "60\n", "６０")),
            ("AI_REMOTE_MAX_CONCURRENCY", ("0", "5", "1.0", "True")),
        ):
            for value in bad:
                with self.subTest(key=key,value=value), self.assertRaises(core_limits.InvalidRemoteLimits):
                    core_limits.RemoteAttemptLimiter.from_env({key:value})
        with self.assertRaises(core_limits.InvalidRemoteLimits):
            core_limits.RemoteAttemptLimiter(attempts=True,window_seconds=60,concurrency=1)

    def test_shared_all_remote_modes_attempts_failures_no_retry_or_mode_fallback(self):
        first=self.generic()
        with patch.object(first._opener,"open", side_effect=TimeoutError("fixture secret")) as send:
            with self.assertRaises(ProviderTimeout):
                first.complete([])
            send.assert_called_once()
        second=self.yandex("yandex_payg")
        with patch.object(second._opener,"open", return_value=self.response()) as send:
            self.assertEqual(second.complete([]),"fixture")
            send.assert_called_once()
        third=self.yandex("yandex_subscription")
        with patch.object(third._opener,"open", return_value=self.response()) as send:
            self.assertEqual(third.complete([]),"fixture")
            send.assert_called_once()
        # A new provider instance and billing mode share the same depleted quota.
        new=self.generic()
        with patch.object(new._opener,"open", return_value=self.response()) as send:
            with self.assertRaises(ProviderRateLimit):
                new.complete([])
            send.assert_not_called()
            self.now+=59.9
            with self.assertRaises(ProviderRateLimit):
                new.complete([])
            self.now=160.0
            self.assertEqual(new.complete([]),"fixture")
            send.assert_called_once()

    def test_concurrent_rejection_without_attempt_or_premature_slot_release(self):
        first=self.generic()
        second=self.yandex("yandex_subscription")
        entered, release = Event(), Event()
        def slow(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise AssertionError("fixture release timeout")
            return self.response()
        with patch.object(first._opener,"open",side_effect=slow) as send_first, \
             patch.object(second._opener,"open",return_value=self.response()) as send_second, \
             ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(first.complete,[])
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaisesRegex(ProviderRateLimit,"busy"):
                    second.complete([])
                send_second.assert_not_called()
                # Window expires while first attempt still active: do not free an active slot.
                self.now+=61
                with self.assertRaisesRegex(ProviderRateLimit,"busy"):
                    second.complete([])
                send_second.assert_not_called()
            finally:
                release.set()
            self.assertEqual(future.result(timeout=5),"fixture")
            send_first.assert_called_once()
            for _ in range(3):
                self.assertEqual(second.complete([]),"fixture")
            with self.assertRaisesRegex(ProviderRateLimit,"attempt limit"):
                second.complete([])
            self.assertEqual(send_second.call_count,3)

    def test_invalid_input_not_charged_and_loopback_unaffected(self):
        provider=self.generic()
        with patch.object(provider._opener,"open",return_value=self.response()) as send:
            with self.assertRaises(ProviderInputError):
                provider.complete([{"role":"user","content":"x"*70000}])
            send.assert_not_called()
            for _ in range(3):
                self.assertEqual(provider.complete([]),"fixture")
            self.assertEqual(send.call_count,3)
        local=OpenAICompatibleProvider("http://127.0.0.1:8000/v1","fixture-key","fixture")
        with patch.object(local._opener,"open",return_value=self.response()) as send:
            for _ in range(4):
                self.assertEqual(local.complete([]),"fixture")
            self.assertEqual(send.call_count,4)

    def test_invalid_config_fails_closed_health_local_exemption(self):
        with patch.object(core_limits,"REMOTE_LIMITER",None), patch("urllib.request.OpenerDirector.open") as send:
            with self.assertRaises(ProviderConfigurationError):
                self.generic()
            with self.assertRaises(ProviderConfigurationError):
                self.yandex("yandex_payg")
            with self.assertRaises(ProviderConfigurationError):
                self.yandex("yandex_subscription")
            with patch.multiple(config,AI_PROVIDER="openai_compatible",AI_BASE_URL="https://synthetic.invalid/v1",
                                AI_API_KEY="fixture",AI_MODEL="fixture",
                                AI_OPENAI_ALLOW_REMOTE=True,AI_OPENAI_ALLOW_PAYG=True):
                self.assertFalse(config.ai_is_configured())
                with patch.object(config,"AI_BASE_URL","http://127.0.0.1:8000/v1"):
                    self.assertTrue(config.ai_is_configured())
            send.assert_not_called()


class RemoteLimitHttpTests(unittest.TestCase):
    def test_malformed_provider_failure_spends_attempt_and_readiness_stays_read_only(self):
        # Actual owner HTTP endpoint; no remote transport, just a malformed fixture.
        setup = """
import sys, urllib.request
from unittest.mock import MagicMock
sys.stderr = sys.stdout
attempts=0
def fixture_open(self, *args, **kwargs):
    global attempts
    attempts += 1
    assert attempts == 1, 'Unexpected retry after a malformed provider response'
    response = MagicMock()
    response.__enter__.return_value.read.return_value = b'{"choices":[{"message":{"content":"PRIVATE_PROVIDER_FIXTURE"}}],"nested":'+b'['*20000+b']'*20000+b'}'
    return response
urllib.request.OpenerDirector.open = fixture_open
"""
        from backend.core_budget import stage_new
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            ledger=root/"budget.sqlite3"
            stage_new(ledger,1,())
            settings=dict(AI_PROVIDER="openai_compatible",AI_BASE_URL="https://synthetic.invalid/v1",
                          AI_API_KEY="fixture",AI_MODEL="fixture",AI_OPENAI_ALLOW_REMOTE="true",
                          AI_OPENAI_ALLOW_PAYG="true",AI_REMOTE_MAX_ATTEMPTS="1",
                          AI_REMOTE_WINDOW_SECONDS="60",AI_REMOTE_MAX_CONCURRENCY="1",
                          AI_REMOTE_DURABLE_BUDGET_PATH=str(ledger))
            with tempfile.TemporaryFile(mode="w+") as access,local_api(env_for(root,**settings),setup_code=setup,access_log=access) as port:
                code,headers,before=request(port,"/core/readiness")
                self.assertEqual((code,headers["Cache-Control"]),(200,"no-store"))
                self.assertEqual(before["process_attempt_limit"]["attempts_remaining"],1)
                self.assertEqual(before["durable_attempt_limit"]["attempts_remaining"],1)
                code,headers,result=request(port,"/chat",method="POST",body={"message":"PRIVATE_OWNER_FIXTURE"})
                self.assertEqual((code,headers["Cache-Control"]),(502,"no-store"))
                self.assertEqual(result,{"detail":"Invalid response from AI provider"})
                for _ in range(2):
                    code,headers,after=request(port,"/core/readiness")
                    self.assertEqual((code,headers["Cache-Control"]),(200,"no-store"))
                    self.assertEqual(after["process_attempt_limit"]["attempts_remaining"],0)
                    self.assertEqual(after["durable_attempt_limit"]["attempts_remaining"],0)
                    self.assertEqual(after["process_attempt_limit"]["in_flight"],0)
                    self.assertFalse(after["provider_connectivity_verified"])
                code,headers,_=request(port,"/chat",method="POST",body={"message":"synthetic retry"})
                self.assertEqual((code,headers["Cache-Control"]),(429,"no-store"))
                for status in ("pending","approved","rejected"):
                    code,_,proposals=request(port,"/v2/memory/suggestions?status="+status)
                    self.assertEqual((code,proposals),(200,[]))
                access.seek(0)
                logs=access.read()
                self.assertNotIn("PRIVATE_OWNER_FIXTURE",logs)
                self.assertNotIn("PRIVATE_PROVIDER_FIXTURE",logs)
                self.assertNotIn("Traceback",logs)

    def test_owner_http_429_and_503_are_no_store_without_any_remote_network(self):
        # Actual HTTP /chat and health in subprocess; every urllib open is
        # replaced by a synthetic result, no DNS/remote sockets.
        setup = """
import urllib.request
from unittest.mock import MagicMock
def fixture_open(self, *args, **kwargs):
    response = MagicMock()
    response.__enter__.return_value.read.return_value = b'{"choices":[{"message":{"content":"fixture"}}]}'
    return response
urllib.request.OpenerDirector.open = fixture_open
"""
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            settings=dict(AI_PROVIDER="openai_compatible",AI_BASE_URL="https://synthetic.invalid/v1",
                          AI_API_KEY="fixture",AI_MODEL="fixture",AI_OPENAI_ALLOW_REMOTE="true",
                          AI_OPENAI_ALLOW_PAYG="true",AI_REMOTE_MAX_ATTEMPTS="1",
                          AI_REMOTE_WINDOW_SECONDS="60",AI_REMOTE_MAX_CONCURRENCY="1")
            with local_api(env_for(root,**settings),setup_code=setup) as port:
                self.assertTrue(request(port,"/health",auth=False)[2]["ai_configured"])
                self.assertEqual(request(port,"/chat",method="POST",body={"message":"fixture"},auth=False)[0],401)
                self.assertEqual(request(port,"/chat",method="POST",body={"message":"fixture"})[0],200)
                code,headers,result=request(port,"/chat",method="POST",body={"message":"private-marker"})
                self.assertEqual((code,headers["Cache-Control"]),(429,"no-store"))
                self.assertNotIn("private-marker",str(result))
            settings["AI_REMOTE_MAX_ATTEMPTS"]="0"
            with local_api(env_for(root,**settings),setup_code=setup) as port:
                self.assertFalse(request(port,"/health",auth=False)[2]["ai_configured"])
                code,headers,_=request(port,"/chat",method="POST",body={"message":"fixture"})
                self.assertEqual((code,headers["Cache-Control"]),(503,"no-store"))
