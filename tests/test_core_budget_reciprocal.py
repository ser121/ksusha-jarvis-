"""Reciprocal storage guard tests using only synthetic private files and loopback."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from backend import core_budget, main
from backend.core_budget import BudgetStorageConflict, require_budget_separation, stage_new
from backend.sessions import SessionStore
from agent.local_service import ServiceUnavailable, require_separate_store
from agent.tasks import TaskStore
from memory.sqlite_store import MemoryStore
from test_http_integration import env_for, local_api, request, PASSWORD


class ReciprocalUnitTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"private-budget-fixture.sqlite3"
        stage_new(self.path,2,())

    def test_metadata_only_disabled_and_all_companion_directions(self):
        with patch.object(core_budget,"BUDGET_PATH",""), patch.object(core_budget,"_alias") as alias:
            require_budget_separation(self.path)
            alias.assert_not_called()
        missing=self.root/"selected-missing.sqlite3"
        with patch.object(core_budget,"BUDGET_PATH",str(missing)), patch("sqlite3.connect") as connect:
            for suffix in core_budget.SUFFIXES:
                with self.assertRaises(BudgetStorageConflict):
                    require_budget_separation(Path(str(missing)+suffix))
            connect.assert_not_called()
            self.assertFalse(missing.exists())
        # Reverse direction: the candidate's would-be SQL or worker
        # companion is the selected budget filename.
        candidate=self.root/"queue"
        for suffix in (*core_budget.SUFFIXES[1:],".worker.lock",".worker-status.json"):
            with patch.object(core_budget,"BUDGET_PATH",str(candidate)+suffix):
                with self.assertRaises(BudgetStorageConflict):
                    require_budget_separation(candidate,agent_worker=True)
        self.assertFalse(candidate.exists())

    def test_direct_and_hardlink_symlink_aliases_rejected_before_connection(self):
        hard=self.root/"hard-alias"
        sym=self.root/"symlink-alias"
        os.link(self.path,hard)
        sym.symlink_to(self.path)
        before=self.path.read_bytes()
        with patch.object(core_budget,"BUDGET_PATH",str(self.path)), patch("sqlite3.connect") as connect:
            for alias in (self.path,hard,sym):
                for factory in (MemoryStore,SessionStore,TaskStore):
                    with self.subTest(alias=alias.name,factory=factory.__name__),self.assertRaises(BudgetStorageConflict):
                        factory(alias)
            connect.assert_not_called()
        self.assertEqual(self.path.read_bytes(),before)
        # Even if the selected configuration is itself an invalid symlink,
        # its resolved sidecar names stay reserved.
        with patch.object(core_budget,"BUDGET_PATH",str(sym)):
            with self.assertRaises(BudgetStorageConflict):
                require_budget_separation(Path(str(self.path)+"-journal"))

    def test_already_opened_store_rechecks_and_agent_worker_companion_guard(self):
        for factory, operation in ((MemoryStore,lambda s:s.list_items("sergio")),
                                   (SessionStore,lambda s:s.is_active("fixture",0)),
                                   (TaskStore,lambda s:s.list())):
            path=self.root/(factory.__name__+".sqlite3")
            store=factory(path)
            before=path.read_bytes()
            # Configured ledger need not be valid: runtime must not open it.
            with patch.object(core_budget,"BUDGET_PATH",str(path)), patch("sqlite3.connect") as connect:
                with self.assertRaises(BudgetStorageConflict):
                    operation(store)
                connect.assert_not_called()
            self.assertEqual(path.read_bytes(),before)
        queue=self.root/"agent.sqlite3"
        TaskStore(queue)
        status=Path(str(queue)+".worker-status.json")
        os.link(self.path,status)
        with patch.object(core_budget,"BUDGET_PATH",str(self.path)):
            with self.assertRaises(ServiceUnavailable):
                require_separate_store(queue)
        status.unlink()

    def test_cached_memory_and_legacy_refused_before_any_open(self):
        ordinary=self.root/"ordinary.sqlite3"
        cached=MemoryStore(ordinary)
        with patch.object(core_budget,"BUDGET_PATH",str(ordinary)), patch.multiple(
                main,_memory_store=cached,MEMORY_DB_PATH=str(self.root/"unrelated"),
                MEMORY_LEGACY_JSON_PATH=str(self.root/"unrelated-legacy")),patch("sqlite3.connect") as connect:
            with self.assertRaises(main.HTTPException) as error:
                main.get_memory_store()
            self.assertEqual(error.exception.status_code,503)
            connect.assert_not_called()
        with patch.object(core_budget,"BUDGET_PATH",str(self.path)),patch.multiple(
                main,_memory_store=None,MEMORY_DB_PATH=str(self.root/"not-created"),
                MEMORY_LEGACY_JSON_PATH=str(self.path)),patch("sqlite3.connect") as connect:
            with self.assertRaises(main.HTTPException) as error:
                main.get_memory_store()
            self.assertEqual(error.exception.status_code,503)
            connect.assert_not_called()
            self.assertFalse((self.root/"not-created").exists())


class ReciprocalHttpTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"private-budget-fixture.sqlite3"
        stage_new(self.path,2,())
        self.before=self.path.read_bytes()

    def settings(self,**other):
        return env_for(self.root,AI_REMOTE_DURABLE_BUDGET_PATH=str(self.path),**other)

    def rejected(self,port,route,**kwargs):
        code,headers,result=request(port,route,**kwargs)
        self.assertEqual((code,headers["Cache-Control"]),(503,"no-store"),(route,result))
        self.assertNotIn(str(self.path),str(result))
        self.assertNotIn(self.path.name,str(result))
        return headers

    def unchanged(self):
        self.assertEqual(self.path.read_bytes(),self.before)
        for suffix in core_budget.SUFFIXES[1:]:
            self.assertFalse(Path(str(self.path)+suffix).exists())

    def test_memory_primary_and_legacy_aliases_rejected_before_sqlite_or_legacy_audit(self):
        link=self.root/"memory-hardlink"
        os.link(self.path,link)
        with local_api(self.settings(MEMORY_DB_PATH=str(link))) as port:
            for route in ("/memory","/v2/memory","/v2/memory/folders/capabilities",
                          "/v2/memory/attachments/capabilities","/v2/memory/links/capabilities"):
                self.rejected(port,route)
        link.unlink()
        self.unchanged()
        with local_api(self.settings(MEMORY_LEGACY_JSON_PATH=str(self.path))) as port:
            self.rejected(port,"/memory")
        self.assertFalse((self.root/"memory.sqlite3").exists())
        self.unchanged()

    def test_session_login_cookie_authorization_and_logout_alias_rejected(self):
        link=self.root/"session-link"
        link.symlink_to(self.path)
        settings=self.settings(SESSION_DB_PATH=str(link))
        with patch.object(main,"APP_SESSION_SECRET",settings["APP_SESSION_SECRET"]):
            cookie="k01_session="+main.create_session_token()
        with local_api(settings) as port:
            headers=self.rejected(port,"/auth/session",method="POST",body={"password":PASSWORD},auth=False)
            self.assertIsNone(headers.get("Set-Cookie"))
            self.rejected(port,"/auth/session",auth=False,cookie=cookie)
            self.rejected(port,"/auth/session",method="DELETE",auth=False,cookie=cookie)
        self.unchanged()

    def test_agent_runtime_observation_worker_cli_and_missing_sidecar_refused(self):
        hard=self.root/"agent-hardlink"
        os.link(self.path,hard)
        settings=self.settings(AGENT_DB_PATH=str(hard))
        with local_api(settings) as port:
            for route in ("/agent/tasks","/agent/reminders","/agent/task-controls/capabilities",
                          "/agent/queue/page","/agent/notifications/page","/agent/worker/status"):
                self.rejected(port,route)
            self.rejected(port,"/agent/tasks/run-one",method="POST")
        for mode in ("--once","--status","--serve"):
            command=[sys.executable,"-m","agent.worker",mode]
            if mode=="--serve":
                command.append("--confirm-local-worker")
            result=subprocess.run(command,env=settings,capture_output=True,text=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn(self.path.name,result.stdout+result.stderr)
        hard.unlink()
        self.unchanged()
        missing=Path(str(self.path)+"-journal")
        with local_api(self.settings(AGENT_DB_PATH=str(missing))) as port:
            self.rejected(port,"/agent/tasks")
        self.assertFalse(missing.exists())
        self.unchanged()

    def test_distinct_valid_stores_unchanged_budget(self):
        with local_api(self.settings()) as port:
            self.assertEqual(request(port,"/memory")[0],200)
            self.assertEqual(request(port,"/agent/tasks")[0],200)
            self.assertEqual(request(port,"/auth/session",method="POST",body={"password":PASSWORD},auth=False)[0],200)
        self.unchanged()
