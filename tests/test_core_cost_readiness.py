"""Owner-only read-only CORE budget observations; synthetic files/loopback only."""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from threading import BoundedSemaphore
from http.cookies import SimpleCookie

from backend import config, core_budget, core_limits, core_readiness
from backend.core_budget import BudgetUnavailable, DurableAttemptBudget, stage_new
from test_http_integration import env_for, local_api, request, PASSWORD


class ReadinessUnitTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"private-budget-fixture.sqlite3"

    def test_disabled_selection_no_io(self):
        with patch.object(core_budget,"BUDGET_PATH",""), \
             patch.object(core_budget,"configured_protected_paths") as paths, \
             patch("sqlite3.connect") as connect:
            self.assertEqual(core_budget.observe_selected_budget(),
                {"selected":False,"available":False,"daily_limit":None,
                 "attempts_remaining":None,"utc_day":None})
            paths.assert_not_called()
            connect.assert_not_called()

    def test_utc_rollover_projection_and_backward_clock_never_mutate(self):
        stage_new(self.path,3,(),clock=lambda:100)
        budget=DurableAttemptBudget(self.path,(),clock=lambda:101)
        budget.reserve()
        budget.reserve()
        before=self.path.read_bytes()
        with patch.object(core_budget,"BUDGET_PATH",str(self.path)), \
             patch.object(core_budget,"configured_protected_paths",return_value=()):
            self.assertEqual(core_budget.observe_selected_budget(clock=lambda:102),
                {"selected":True,"available":True,"daily_limit":3,
                 "attempts_remaining":1,"utc_day":"1970-01-01"})
            self.assertEqual(core_budget.observe_selected_budget(clock=lambda:86400),
                {"selected":True,"available":True,"daily_limit":3,
                 "attempts_remaining":3,"utc_day":"1970-01-02"})
            with self.assertRaises(BudgetUnavailable):
                core_budget.observe_selected_budget(clock=lambda:99)
        self.assertEqual(self.path.read_bytes(),before)
        with sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True) as db:
            self.assertEqual(db.execute("SELECT day,attempts,last_epoch FROM core_budget").fetchone(),(0,2,101))
        for suffix in core_budget.SUFFIXES[1:]:
            self.assertFalse(Path(str(self.path)+suffix).exists())

    def test_alias_guard_before_any_sqlite_read(self):
        stage_new(self.path,3,())
        before=self.path.read_bytes()
        with patch.object(core_budget,"BUDGET_PATH",str(self.path)), \
             patch.object(core_budget,"configured_protected_paths",return_value=(self.path,)), \
             patch("sqlite3.connect") as connect:
            with self.assertRaises(BudgetUnavailable):
                core_budget.observe_selected_budget()
            connect.assert_not_called()
        self.assertEqual(self.path.read_bytes(),before)

    def test_process_observation_does_not_prune_or_reserve(self):
        now=[10.]
        limiter=core_limits.RemoteAttemptLimiter(attempts=3,window_seconds=60,concurrency=2,clock=lambda:now[0])
        with limiter.lease():
            self.assertEqual(limiter.observation(),
                {"available":True,"max_attempts":3,"attempts_remaining":2,
                 "window_seconds":60,"max_concurrency":2,"in_flight":1})
            self.assertEqual(list(limiter._attempts),[10.])
        now[0]=70.
        self.assertEqual(limiter.observation()["attempts_remaining"],3)
        self.assertEqual(limiter.observation()["in_flight"],0)
        self.assertEqual(list(limiter._attempts),[10.])

    def test_nonblocking_slot_and_unknown_mode_redaction(self):
        slot=BoundedSemaphore(1)
        with patch.object(core_readiness,"_slots",slot), \
             patch.object(core_budget,"observe_selected_budget") as observe:
            self.assertTrue(slot.acquire(blocking=False))
            try:
                with self.assertRaises(core_readiness.ReadinessUnavailable):
                    core_readiness.describe_readiness()
                observe.assert_not_called()
            finally:
                slot.release()
        with patch.object(core_budget,"BUDGET_PATH",""), \
             patch.multiple(config,AI_PROVIDER="private-unknown-marker",AI_API_KEY="fixture-secret",
                            AI_BASE_URL="https://synthetic.invalid/private-path"), \
             patch("urllib.request.OpenerDirector.open") as send:
            result=core_readiness.describe_readiness()
            self.assertFalse(result["provider_configured"])
            self.assertEqual(result["provider_mode"],"unknown")
            self.assertEqual(result["transport"],"unverified")
            self.assertNotIn("private-unknown-marker",str(result))
            self.assertNotIn("fixture-secret",str(result))
            self.assertNotIn("private-path",str(result))
            send.assert_not_called()


class ReadinessHttpTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"private-budget-fixture.sqlite3"
        self.route="/core/readiness"

    def test_default_auth_no_store_no_budget_or_memory_create_and_health_unchanged(self):
        setup="""
import urllib.request
def no_open(self,*args,**kwargs):
    raise AssertionError("Unexpected provider network")
urllib.request.OpenerDirector.open=no_open
"""
        with local_api(env_for(self.root),setup_code=setup) as port:
            code,h,_=request(port,self.route,auth=False)
            self.assertEqual((code,h["Cache-Control"]),(401,"no-store"))
            code,h,r=request(port,self.route+"?private=marker")
            self.assertEqual((code,h["Cache-Control"]),(422,"no-store"))
            self.assertNotIn("marker",str(r))
            code,h,r=request(port,self.route)
            self.assertEqual((code,h["Cache-Control"]),(200,"no-store"))
            self.assertFalse(r["provider_configured"])
            self.assertFalse(r["durable_attempt_limit"]["selected"])
            self.assertFalse(r["durable_attempt_limit"]["available"])
            for field in ("provider_billing_verified","currency_cap_verified","provider_connectivity_verified"):
                self.assertIs(r[field],False)
            self.assertEqual(request(port,"/health",auth=False)[2],
                {"status":"healthy","assistant":"Ksyusha K-01","ai_configured":False})
        self.assertFalse((self.root/"memory.sqlite3").exists())
        self.assertFalse((self.root/"agent.sqlite3").exists())
        self.assertFalse((self.root/"sessions.sqlite3").exists())

    def test_exhausted_selected_budget_config_flags_cookie_and_no_provider_call(self):
        stage_new(self.path,1,())
        DurableAttemptBudget(self.path,()).reserve()
        before=self.path.read_bytes()
        settings=env_for(self.root,AI_PROVIDER="openai_compatible",AI_BASE_URL="https://fixture.invalid/private-url",
                         AI_API_KEY="fixture-secret",AI_MODEL="fixture-model-secret",
                         AI_OPENAI_ALLOW_REMOTE="true",AI_OPENAI_ALLOW_PAYG="true",
                         AI_OPENAI_FORWARD_MEMORY="false",AI_YANDEX_ALLOW_PAYG="false",
                         AI_YANDEX_FORWARD_MEMORY="true",AI_REMOTE_DURABLE_BUDGET_PATH=str(self.path))
        setup="""
import urllib.request
def no_open(self,*args,**kwargs):
    raise AssertionError("Unexpected provider network")
urllib.request.OpenerDirector.open=no_open
"""
        with local_api(settings,setup_code=setup) as port:
            code,h,_=request(port,"/auth/session",method="POST",body={"password":PASSWORD},auth=False)
            self.assertEqual(code,200)
            cookie=SimpleCookie()
            cookie.load(h["Set-Cookie"])
            token=cookie["k01_session"].OutputString().split(";",1)[0]
            code,h,result=request(port,self.route,auth=False,cookie=token)
            self.assertEqual((code,h["Cache-Control"]),(200,"no-store"))
            self.assertTrue(result["provider_configured"])
            self.assertEqual(result["provider_mode"],"openai_compatible")
            self.assertEqual(result["transport"],"remote")
            self.assertEqual(result["durable_attempt_limit"]["daily_limit"],1)
            self.assertEqual(result["durable_attempt_limit"]["attempts_remaining"],0)
            self.assertEqual(set(result["durable_attempt_limit"]),
                {"selected","available","daily_limit","attempts_remaining","utc_day"})
            self.assertEqual(result["consent_flags"],{"generic_remote_data":True,
                "generic_possible_charges":True,"generic_saved_memory":False,
                "yandex_payg":False,"yandex_saved_memory":True})
            for hidden in (str(self.path),self.path.name,"fixture-secret","fixture-model-secret","private-url","fixture.invalid"):
                self.assertNotIn(hidden,str(result))
            self.assertTrue(request(port,"/health",auth=False)[2]["ai_configured"])
        self.assertEqual(self.path.read_bytes(),before)
        self.assertFalse((self.root/"memory.sqlite3").exists())

    def test_pre_activation_selected_budget_and_invalid_selected_fail_closed(self):
        stage_new(self.path,2,())
        before=self.path.read_bytes()
        with local_api(env_for(self.root,AI_REMOTE_DURABLE_BUDGET_PATH=str(self.path))) as port:
            code,h,r=request(port,self.route)
            self.assertEqual((code,h["Cache-Control"]),(200,"no-store"))
            self.assertFalse(r["provider_configured"])
            self.assertTrue(r["durable_attempt_limit"]["available"])
            self.assertEqual(r["durable_attempt_limit"]["attempts_remaining"],2)
        self.assertEqual(self.path.read_bytes(),before)
        with local_api(env_for(self.root,AI_REMOTE_DURABLE_BUDGET_PATH=str(self.path),
                               MEMORY_DB_PATH=str(self.path))) as port:
            code,h,r=request(port,self.route)
            self.assertEqual((code,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn(str(self.path),str(r))
        self.assertEqual(self.path.read_bytes(),before)
        missing=self.root/"missing-budget.sqlite3"
        with local_api(env_for(self.root,AI_REMOTE_DURABLE_BUDGET_PATH=str(missing))) as port:
            code,h,r=request(port,self.route)
            self.assertEqual((code,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn(str(missing),str(r))
        self.assertFalse(missing.exists())
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE unexpected(fixture TEXT)")
        corrupt=self.path.read_bytes()
        with local_api(env_for(self.root,AI_REMOTE_DURABLE_BUDGET_PATH=str(self.path))) as port:
            code,h,r=request(port,self.route)
            self.assertEqual((code,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn(str(self.path),str(r))
        self.assertEqual(self.path.read_bytes(),corrupt)
