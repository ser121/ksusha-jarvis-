"""Loopback HTTP tests of read-only durable terminal metadata observations."""
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from urllib.parse import urlencode

from agent.queue_controls import stage_queue_controls, stage_queue_dependencies
from agent.tasks import TaskStore, due_text
from test_agent_controls import fingerprint
from test_http_integration import env_for, local_api, request, PASSWORD

PAGE="/agent/notifications/page"
SECRET="synthetic private task payload and reminder text"


class NotificationHTTPTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.v0,self.v2,self.v3=[self.root/f"queue-{v}.db" for v in (0,2,3)]
        TaskStore(self.v0)
        stage_queue_controls(self.v0,self.v2)
        stage_queue_dependencies(self.v2,self.v3)
        self.store=TaskStore(self.v3)
        self.now=datetime.now(timezone.utc)
        self.past=self.now-timedelta(days=1)

    def api(self,path=None,setup_code=None,**extra):
        return local_api(env_for(self.root,AGENT_DB_PATH=str(path or self.v3),**extra),
                         setup_code=setup_code)

    def terminal(self,state,tool="memory.search_count"):
        args={"query":SECRET} if tool=="memory.search_count" else {"text":SECRET} if tool=="reminder.local" else {}
        job=self.store.schedule(tool,args,self.past,now=self.past-timedelta(hours=1))
        if state=="cancelled":
            return self.store.cancel(job["id"])
        claim=self.store.claim_due()
        self.assertEqual(claim["id"],job["id"])
        return self.store.finish(job["id"],result={"synthetic":SECRET},failed=(state=="failed"))

    def fixture(self):
        completed=[self.terminal("succeeded") for _ in range(22)]
        completed += [self.terminal("failed"),self.terminal("cancelled"),
                      self.terminal("succeeded","reminder.local")]
        running=self.store.schedule("clock.now",{},self.past)
        self.store.claim_due()
        queued=self.store.schedule("clock.now",{},self.now+timedelta(days=1))
        # Equal-time tie fixture exercises deterministic secondary key.
        db=sqlite3.connect(self.v3)
        db.execute("UPDATE agent_tasks_v3 SET finished_at=? WHERE status IN ('succeeded','failed','cancelled')",
                   (due_text(self.now),))
        db.commit();db.close()
        return completed,running,queued

    def test_owner_auth_pagination_dedup_refresh_restart_and_exact_scope(self):
        completed,running,queued=self.fixture()
        before=fingerprint(self.v3)
        expected_ids=sorted((x["id"] for x in completed),reverse=True)
        with self.api() as port:
            c,h,body=request(port,PAGE,auth=False)
            self.assertEqual((c,h["Cache-Control"]),(401,"no-store"))
            self.assertNotIn("items",body)
            c,h,_=request(port,"/auth/session",method="POST",body={"password":PASSWORD},auth=False)
            jar=SimpleCookie();jar.load(h["Set-Cookie"])
            cookie=jar["k01_session"].OutputString().split(";",1)[0]
            c,h,a=request(port,PAGE,auth=False,cookie=cookie)
            self.assertEqual((c,h["Cache-Control"],len(a["items"]),a["filter"]),(200,"no-store",20,"all"))
            self.assertEqual(set(a),{"available","migration_required","schema_version","filter","after","next_after","items","observed_at"})
            self.assertIsNone(a["after"])
            expected_cursor=f'all|{a["items"][-1]["finished_at"]}|{a["items"][-1]["task_id"]}'
            self.assertEqual(a["next_after"],expected_cursor)
            b=request(port,PAGE+"?"+urlencode({"after":expected_cursor}))[2]
            self.assertEqual((b["after"],b["next_after"]),(expected_cursor,None))
            items=a["items"]+b["items"]
            self.assertEqual([x["task_id"] for x in items],expected_ids)
            keys=[x["event_key"] for x in items]
            self.assertEqual(len(keys),len(set(keys)))
            for row in items:
                self.assertEqual(set(row),{"event_key","task_id","tool","status","finished_at"})
                self.assertEqual(row["event_key"],row["task_id"]+":"+row["status"])
                self.assertEqual(row["finished_at"],due_text(self.now))
                self.assertIn(row["status"],("succeeded","failed","cancelled"))
            self.assertNotIn(running["id"],json.dumps(items))
            self.assertNotIn(queued["id"],json.dumps(items))
            self.assertNotIn(SECRET,json.dumps(items))
            self.assertEqual(request(port,PAGE)[2]["items"],a["items"])
            for state in ("failed","cancelled"):
                response=request(port,PAGE+"?filter="+state)[2]
                self.assertEqual(len(response["items"]),1)
                self.assertEqual(response["items"][0]["status"],state)
            for params in ({"filter":"running"},{"after":"bad"},{"filter":"failed","after":expected_cursor},
                           {"limit":"21"},{"profile":"other"},{"after":"all|2026-01-01|bad"}):
                c,h,body=request(port,PAGE+"?"+urlencode(params))
                self.assertEqual((c,h["Cache-Control"]),(422,"no-store"))
                self.assertNotIn("items",body)
            self.assertEqual(request(port,PAGE+"?filter=all&filter=failed")[0],422)
        # Reopen the real server against the same staged DB: no new events,
        # no read/unread state, no lock/status files and unchanged DB bytes.
        with self.api() as port:
            self.assertEqual(request(port,PAGE)[2]["items"],a["items"])
            self.assertEqual(request(port,PAGE+"?"+urlencode({"after":expected_cursor}))[2]["items"],b["items"])
        self.assertEqual(fingerprint(self.v3),before)
        self.assertFalse(Path(str(self.v3)+".worker-status.json").exists())
        self.assertFalse(Path(str(self.v3)+".worker.lock").exists())

    def test_newest_completion_orders_before_older_and_client_refresh(self):
        old=self.terminal("succeeded")
        with self.api() as port:
            old_event=request(port,PAGE)[2]["items"][0]
            # New terminal row arrives while a client is open.
            new=self.terminal("failed")
            items=request(port,PAGE)[2]["items"]
            self.assertEqual([x["task_id"] for x in items],[new["id"],old["id"]])
            self.assertEqual(items[1],old_event)

    def test_private_columns_never_read_even_with_invalid_payload(self):
        job=self.terminal("succeeded","reminder.local")
        db=sqlite3.connect(self.v3)
        db.execute("UPDATE agent_tasks_v3 SET arguments_json=?,result_json=?,error_code=? WHERE id=?",
                   (SECRET,SECRET,SECRET,job["id"]))
        db.commit();db.close()
        before=fingerprint(self.v3)
        # SQLite-level authorizer proves no query projects or filters over a
        # private payload column; a mere response assertion would not prove it.
        setup="""
import sqlite3
original_connect=sqlite3.connect
def guarded_connect(*a,**kw):
    db=original_connect(*a,**kw)
    db.set_authorizer(lambda action,t,col,*other:
        sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and col in
        ('arguments_json','result_json','error_code') else sqlite3.SQLITE_OK)
    return db
sqlite3.connect=guarded_connect
"""
        with self.api(setup_code=setup) as port:
            c,h,body=request(port,PAGE)
            self.assertEqual((c,h["Cache-Control"],len(body["items"])),(200,"no-store",1))
            self.assertNotIn(SECRET,json.dumps(body))
        self.assertEqual(fingerprint(self.v3),before)

    def test_legacy_missing_protected_alias_and_wal_no_writes(self):
        for path,version in ((self.v0,0),(self.v2,2)):
            before=fingerprint(path)
            with self.api(path) as port:
                c,h,body=request(port,PAGE)
                self.assertEqual((c,h["Cache-Control"],body["available"],body["migration_required"],body["schema_version"],body["items"]),
                                 (200,"no-store",False,True,version,[]))
            self.assertEqual(fingerprint(path),before)
        missing=self.root/"missing.db"
        with self.api(missing) as port:
            self.assertEqual(request(port,PAGE)[0],503)
        self.assertFalse(missing.exists())
        before=fingerprint(self.v3)
        for protected in ("SESSION_DB_PATH","MEMORY_DB_PATH","MEMORY_LEGACY_JSON_PATH"):
            with self.api(**{protected:str(self.v3)}) as port:
                c,h,body=request(port,PAGE)
                self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
                self.assertNotIn(str(self.v3),str(body))
        self.assertEqual(fingerprint(self.v3),before)
        db=sqlite3.connect(self.v3);self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0],"wal");db.close()
        original=self.v3.read_bytes()
        with self.api() as port:
            self.assertEqual(request(port,PAGE)[0],503)
        self.assertEqual(self.v3.read_bytes(),original)
        for suffix in ("-wal","-shm","-journal"):
            self.assertFalse(Path(str(self.v3)+suffix).exists())

    def test_invalid_terminal_timestamp_not_hidden_by_other_filter_or_cursor(self):
        job=self.terminal("cancelled")
        db=sqlite3.connect(self.v3)
        for bad in (None,SECRET*10000,"2026-10-01T10:00:00Z"):
            db.execute("UPDATE agent_tasks_v3 SET finished_at=? WHERE id=?",(bad,job["id"]))
            db.commit()
            before=fingerprint(self.v3)
            with self.api() as port:
                c,h,body=request(port,PAGE+"?filter=succeeded")
                self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
                self.assertNotIn(SECRET,str(body))
            self.assertEqual(fingerprint(self.v3),before)
        db.close()

    def test_budget_refusal_has_no_partial_events(self):
        for _ in range(120):
            self.terminal("succeeded","clock.now")
        before=fingerprint(self.v3)
        with self.api(setup_code="import agent.owner_status as module; module.MAX_VM_STEPS=2000") as port:
            c,h,body=request(port,PAGE)
            self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn("items",body)
        self.assertEqual(fingerprint(self.v3),before)


if __name__=="__main__":
    unittest.main()
