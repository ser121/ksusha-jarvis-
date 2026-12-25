"""Private temporary attempt ledgers; no real providers, secrets or user data."""
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from backend import config, core_budget, core_limits
from backend.core_budget import BudgetUnavailable, BudgetExhausted, DurableAttemptBudget, stage_new
from backend.providers import (OpenAICompatibleProvider, YandexChatProvider,
    ProviderRateLimit, ProviderConfigurationError, ProviderTimeout)
from test_http_integration import env_for, local_api, request


class BudgetTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"fixture-budget.sqlite3"
        self.now=100
        self.clock=lambda:self.now

    def stage(self, limit=2):
        stage_new(self.path,limit,(),clock=self.clock)
        return DurableAttemptBudget(self.path,(),clock=self.clock)

    def state(self):
        with sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True) as db:
            return db.execute("SELECT daily_limit,day,attempts,last_epoch FROM core_budget").fetchone()

    def test_create_once_restart_rollover_and_backward_clock(self):
        first=self.stage()
        self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
        self.now=101
        first.reserve()
        restarted=DurableAttemptBudget(self.path,(),clock=self.clock)
        restarted.reserve()
        self.assertEqual(self.state(),(2,0,2,101))
        with self.assertRaises(BudgetExhausted):
            restarted.reserve()
        with self.assertRaises(BudgetUnavailable):
            stage_new(self.path,12,(),clock=self.clock)
        self.assertEqual(self.state(),(2,0,2,101))
        self.now=99
        with self.assertRaises(BudgetUnavailable):
            restarted.reserve()
        self.now=86400
        restarted.reserve()
        self.assertEqual(self.state(),(2,1,1,86400))
        self.now=86399
        with self.assertRaises(BudgetUnavailable):
            restarted.reserve()
        self.assertEqual(self.state(),(2,1,1,86400))

    def test_explicit_cli_create_does_not_activate_or_overwrite(self):
        settings=env_for(self.root)
        command=[sys.executable,"-m","backend.core_budget","--stage-new",str(self.path),"--daily-attempts","3"]
        first=subprocess.run(command,env=settings,capture_output=True,text=True,timeout=10)
        self.assertEqual(first.returncode,0,first.stderr)
        self.assertIn("no provider activated",first.stdout)
        before=self.path.read_bytes()
        again=subprocess.run(command,env=settings,capture_output=True,text=True,timeout=10)
        self.assertEqual(again.returncode,2)
        self.assertEqual(before,self.path.read_bytes())
        self.assertIsNone(core_budget.configured_budget())

    def test_cross_process_attempt_reservation_is_atomic_and_persistent(self):
        self.stage(limit=3)
        source="""
import sys
from backend.core_budget import DurableAttemptBudget,BudgetExhausted
b=DurableAttemptBudget(sys.argv[1],(),clock=lambda:101)
try:
    b.reserve()
except BudgetExhausted:
    print('limited')
else:
    print('reserved')
"""
        workers=[subprocess.Popen([sys.executable,"-c",source,str(self.path)],
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                 for _ in range(7)]
        try:
            outputs=[]
            for worker in workers:
                out,err=worker.communicate(timeout=10)
                self.assertEqual(worker.returncode,0,err)
                outputs.append(out.strip())
            self.assertEqual(outputs.count("reserved"),3)
            self.assertEqual(outputs.count("limited"),4)
            self.assertEqual(self.state(),(3,0,3,101))
        finally:
            for worker in workers:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait()

    def test_guard_invalid_modes_symlink_hardlink_sidecars_and_aliases(self):
        # Missing selected file must not create it or its parent.
        with self.assertRaises(BudgetUnavailable):
            DurableAttemptBudget(self.path,())
        self.assertFalse(self.path.exists())
        protected=self.root/"memory.sqlite3"
        protected.write_bytes(b"synthetic-protected")
        for candidate,paths in ((protected,(protected,)),
            (Path(str(protected)+"-wal"),core_budget._companions(protected)),
            (self.path,(Path(str(self.path)+"-journal"),))):
            with self.subTest(candidate=candidate),self.assertRaises(BudgetUnavailable):
                stage_new(candidate,1,paths)
        self.assertEqual(protected.read_bytes(),b"synthetic-protected")
        self.assertFalse(self.path.exists())
        self.stage()
        saved=self.path.read_bytes()
        symlink=self.root/"link.sqlite3"
        symlink.symlink_to(self.path)
        with self.assertRaises(BudgetUnavailable):
            DurableAttemptBudget(symlink,())
        hardlink=self.root/"hard.sqlite3"
        os.link(self.path,hardlink)
        with self.assertRaises(BudgetUnavailable):
            DurableAttemptBudget(self.path,())
        hardlink.unlink()
        self.path.chmod(0o644)
        with self.assertRaises(BudgetUnavailable):
            DurableAttemptBudget(self.path,())
        self.path.chmod(0o600)
        self.root.chmod(0o755)
        with self.assertRaises(BudgetUnavailable):
            DurableAttemptBudget(self.path,())
        self.root.chmod(0o700)
        wal=Path(str(self.path)+"-wal")
        wal.symlink_to(protected)
        with self.assertRaises(BudgetUnavailable):
            DurableAttemptBudget(self.path,())
        wal.unlink()
        with self.assertRaises(BudgetUnavailable):
            DurableAttemptBudget(self.path,(self.path,))
        self.assertEqual(self.path.read_bytes(),saved)
        self.assertEqual(protected.read_bytes(),b"synthetic-protected")

    def test_schema_or_identity_change_fails_unchanged(self):
        budget=self.stage()
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE unexpected(secret TEXT)")
        before=self.path.read_bytes()
        with self.assertRaises(BudgetUnavailable):
            DurableAttemptBudget(self.path,())
        with self.assertRaises(BudgetUnavailable):
            budget.reserve()
        self.assertEqual(self.path.read_bytes(),before)
        self.path.rename(self.root/"previous.sqlite3")
        stage_new(self.path,2,(),clock=self.clock)
        with self.assertRaises(BudgetUnavailable):
            budget.reserve()
        self.assertEqual(self.state(),(2,0,0,100))

    def test_invalid_cap_and_protected_configuration_all_companions(self):
        for limit in (True,0,121,"12",1.5):
            with self.assertRaises(BudgetUnavailable):
                stage_new(self.path,limit,())
        self.assertFalse(self.path.exists())
        paths={name:str(self.root/name) for name in
               ("MEMORY_DB_PATH","MEMORY_LEGACY_JSON_PATH","AGENT_DB_PATH","SESSION_DB_PATH")}
        with patch.object(config,"AGENT_DB_PATH",""):
            with self.assertRaises(BudgetUnavailable):
                core_budget.configured_protected_paths()
        with patch.multiple(config,**paths):
            protected=core_budget.configured_protected_paths()
            for value in paths.values():
                for suffix in core_budget.SUFFIXES:
                    self.assertIn(Path(value+suffix),protected)
            for suffix in (".worker.lock",".worker-status.json"):
                self.assertIn(Path(paths["AGENT_DB_PATH"]+suffix),protected)

    def test_configured_remote_modes_share_durable_budget_failed_attempt_counted(self):
        self.stage()
        with patch.object(core_budget,"BUDGET_PATH",str(self.path)), \
             patch.object(core_limits,"REMOTE_LIMITER",core_limits.RemoteAttemptLimiter(
                 attempts=12,window_seconds=600,concurrency=2)):
            # Use explicit synthetic clock in budget objects; same file and
            # independent provider constructors reproduce mode/restart isolation.
            a=OpenAICompatibleProvider("https://synthetic.invalid/v1","fixture","fixture",
                                        allow_remote=True,allow_remote_charges=True)
            a._durable_budget.clock=self.clock
            self.now=101
            with patch.object(a._opener,"open",side_effect=TimeoutError()) as send:
                with self.assertRaises(ProviderTimeout):
                    a.complete([])
                send.assert_called_once()
            b=YandexChatProvider("yandex_payg","fixture","gpt://fixture/model","fixture",allow_payg=True)
            b._durable_budget.clock=self.clock
            response=MagicMock()
            response.__enter__.return_value.read.return_value=b'{"choices":[{"message":{"content":"fixture"}}]}'
            with patch.object(b._opener,"open",return_value=response) as send:
                self.assertEqual(b.complete([]),"fixture")
                send.assert_called_once()
            c=YandexChatProvider("yandex_subscription","fixture","gpt://fixture/model","fixture")
            c._durable_budget.clock=self.clock
            with patch.object(c._opener,"open") as send:
                with self.assertRaises(ProviderRateLimit):
                    c.complete([])
                send.assert_not_called()
            self.assertEqual(self.state(),(2,0,2,101))

    def test_selected_invalid_remote_fails_closed_but_loopback_not_affected(self):
        with patch.object(core_budget,"BUDGET_PATH",str(self.path)), \
             patch.multiple(config,AI_PROVIDER="openai_compatible",
                            AI_BASE_URL="https://synthetic.invalid/v1",AI_API_KEY="fixture",
                            AI_MODEL="fixture",AI_OPENAI_ALLOW_REMOTE=True,AI_OPENAI_ALLOW_PAYG=True), \
             patch("urllib.request.OpenerDirector.open") as send:
            self.assertFalse(config.ai_is_configured())
            with self.assertRaises(ProviderConfigurationError):
                OpenAICompatibleProvider(config.AI_BASE_URL,"fixture","fixture",
                                           allow_remote=True,allow_remote_charges=True)
            with patch.object(config,"AI_BASE_URL","http://127.0.0.1:8000/v1"):
                self.assertTrue(config.ai_is_configured())
            send.assert_not_called()
            self.assertFalse(self.path.exists())


class BudgetHttpTests(unittest.TestCase):
    def test_real_loopback_http_429_and_503_no_store_without_remote_network(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            budget=root/"fixture-budget.sqlite3"
            stage_new(budget,1,())
            settings=dict(AI_PROVIDER="openai_compatible",AI_BASE_URL="https://synthetic.invalid/v1",
                          AI_API_KEY="fixture",AI_MODEL="fixture",AI_OPENAI_ALLOW_REMOTE="true",
                          AI_OPENAI_ALLOW_PAYG="true",AI_REMOTE_DURABLE_BUDGET_PATH=str(budget))
            setup="""
from backend.providers import OpenAICompatibleProvider
OpenAICompatibleProvider._send=lambda self, req: "fixture"
"""
            with local_api(env_for(root,**settings),setup_code=setup) as port:
                self.assertTrue(request(port,"/health",auth=False)[2]["ai_configured"])
                self.assertEqual(request(port,"/chat",method="POST",body={"message":"fixture"})[0],200)
            # New app process, same durable file, no transport can proceed.
            setup="""
from backend.providers import OpenAICompatibleProvider
def no_send(self,req):
    raise AssertionError("Unexpected transport")
OpenAICompatibleProvider._send=no_send
"""
            with local_api(env_for(root,**settings),setup_code=setup) as port:
                code,headers,result=request(port,"/chat",method="POST",body={"message":"fixture"})
                self.assertEqual((code,headers["Cache-Control"]),(429,"no-store"))
                self.assertNotIn(str(budget),str(result))
            settings["AI_REMOTE_DURABLE_BUDGET_PATH"]=str(root/"missing.sqlite3")
            with local_api(env_for(root,**settings),setup_code=setup) as port:
                self.assertFalse(request(port,"/health",auth=False)[2]["ai_configured"])
                code,headers,_=request(port,"/chat",method="POST",body={"message":"fixture"})
                self.assertEqual((code,headers["Cache-Control"]),(503,"no-store"))
                self.assertFalse((root/"missing.sqlite3").exists())
