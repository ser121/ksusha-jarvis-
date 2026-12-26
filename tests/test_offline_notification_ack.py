"""Actual isolated persistent v3 acknowledgement CLI; synthetic metadata only."""
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agent.notifications import notifications_page
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies
from agent.tasks import TaskStore,due_text
from agent.tools import ToolRegistry
from offline.notification_ack import AckRefused,TRIGGERS,acknowledge,inspect_ledger,init_ledger

PAST=datetime(2020,1,1,tzinfo=timezone.utc)
SECRET="synthetic private reminder Ω"


def fingerprint(path):
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
            (path,Path(str(path)+"-wal"),Path(str(path)+"-journal"),Path(str(path)+"-shm"))
            if p.exists()}


class OfflineNotificationAckTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.source_dir=self.root/"source";self.source_dir.mkdir(mode=0o700)
        self.ledger_dir=self.root/"receipts";self.ledger_dir.mkdir(mode=0o700)
        self.ordinary=self.root/"ordinary";self.ordinary.mkdir(mode=0o700)
        self.sentinel=self.ordinary/"memory.db";self.sentinel.write_bytes(b"untouched")
        self.v0,self.v2,self.queue=[self.source_dir/f"queue{v}.db" for v in (0,2,3)]
        self.ledger=self.ledger_dir/"receipts.sqlite3";self.lock=Path(str(self.ledger)+".ack.lock")
        TaskStore(self.v0);stage_queue_controls(self.v0,self.v2);stage_queue_dependencies(self.v2,self.queue)
        store=TaskStore(self.queue)
        self.queued=store.schedule("clock.now",{},datetime(2099,1,1,tzinfo=timezone.utc))["id"]
        store.schedule("reminder.local",{"text":SECRET},PAST+timedelta(days=1),now=PAST)
        completed=store.run_one(ToolRegistry())
        self.first=next(x for x in notifications_page(self.queue)["items"] if x["task_id"]==completed["id"])
        pending=store.schedule("clock.now",{},PAST);store.cancel(pending["id"])
        self.second=next(x for x in notifications_page(self.queue)["items"] if x["task_id"]==pending["id"])
        self.originals={p:fingerprint(p) for p in (self.v0,self.v2,self.queue)}
        self.env={"PATH":os.defpath,"HOME":str(self.root),"TMPDIR":str(self.root),"LANG":"C.UTF-8",
                  "PYTHONDONTWRITEBYTECODE":"1","MEMORY_DB_PATH":str(self.sentinel),
                  "MEMORY_LEGACY_JSON_PATH":str(self.ordinary/"legacy.json"),
                  "AGENT_DB_PATH":str(self.ordinary/"agent.db"),"SESSION_DB_PATH":str(self.ordinary/"session.db"),
                  "AI_REMOTE_DURABLE_BUDGET_PATH":str(self.ordinary/"budget.db"),
                  "AGENT_PLAN_RUNTIME_PATH":str(self.ordinary/"runtime.db"),
                  "AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH":str(self.ordinary/"runtime-copy.db")}

    def tearDown(self):
        self.assertEqual(self.sentinel.read_bytes(),b"untouched")
        self.assertEqual(set(self.ordinary.iterdir()),{self.sentinel})
        for p,value in self.originals.items():self.assertEqual(fingerprint(p),value)

    def cli(self,action,*,queue=None,ledger=None,extra=(),env=None):
        return subprocess.run([sys.executable,"-m","offline.notification_ack",action,"--queue",
                 str(queue or self.queue),"--ledger",str(ledger or self.ledger),*extra],
                 env=env or self.env,capture_output=True,timeout=10)

    def refusal(self,result):
        self.assertEqual((result.returncode,result.stdout),(2,b""))
        self.assertNotIn(str(self.root).encode(),result.stderr)
        self.assertNotIn(SECRET.encode(),result.stderr)

    def good(self,result):
        self.assertEqual((result.returncode,result.stderr),(0,b""))
        value=json.loads(result.stdout)
        for flag in ("queue_mutated","delivery_attempted","delivery_verified","execution_enabled"):self.assertFalse(value[flag])
        self.assertTrue(value["persisted"])
        self.assertNotIn(str(self.root).encode(),result.stdout)
        self.assertNotIn(SECRET.encode(),result.stdout)
        return value

    def init(self):return self.good(self.cli("init",extra=("--confirm-init",)))
    def ack(self,event,**kwargs):
        extra=kwargs.pop("extra",())
        return self.cli("ack",extra=("--event-key",event["event_key"],"--finished-at",event["finished_at"],"--confirm-ack",*extra),**kwargs)
    def inspect(self):return self.good(self.cli("inspect",extra=("--confirm-read",)))

    def test_explicit_actual_cli_ack_restart_and_first_timestamp(self):
        initial=self.init();self.assertEqual(initial["receipt_count"],0)
        first=self.good(self.ack(self.first))
        self.assertEqual(first["status"],"acknowledged")
        self.assertEqual(first["receipt"]["event_key"],self.first["event_key"])
        self.assertEqual(first["receipt"]["finished_at"],self.first["finished_at"])
        before=fingerprint(self.ledger);inode=self.lock.stat().st_ino
        replay=self.good(self.ack(self.first))
        self.assertEqual(replay["status"],"already_acknowledged")
        self.assertEqual(replay["receipt"],first["receipt"])
        self.assertEqual(fingerprint(self.ledger),before)
        report=self.inspect();self.assertEqual(report["receipts"],[first["receipt"]])
        self.assertEqual(report["ledger_id"],initial["ledger_id"])
        self.assertEqual(fingerprint(self.ledger),before)
        second=self.good(self.ack(self.second,extra=("--filter","cancelled")))
        self.assertEqual(second["status"],"acknowledged")
        self.assertEqual(self.inspect()["receipt_count"],2)
        self.assertEqual(set(self.ledger_dir.iterdir()),{self.ledger,self.lock})
        self.assertEqual(self.lock.stat().st_ino,inode)
        self.assertEqual(self.ledger.stat().st_mode&0o777,0o600)
        self.assertEqual(self.lock.stat().st_mode&0o777,0o600)
        with sqlite3.connect(self.ledger) as db:
            for sql in ("UPDATE acknowledgement_receipts SET acknowledged_at='x'",
                        "DELETE FROM acknowledgement_receipts",
                        "INSERT OR REPLACE INTO acknowledgement_receipts SELECT * FROM acknowledgement_receipts LIMIT 1"):
                with self.assertRaises(sqlite3.IntegrityError):db.execute(sql)

    def test_refusals_before_init_and_exact_page_selection(self):
        for result in (self.cli("init"),self.ack(self.first),self.cli("inspect",extra=("--confirm-read",)),
                       self.cli("init",queue=self.v0,extra=("--confirm-init",)),
                       self.cli("init",queue=self.v2,extra=("--confirm-init",)),
                       self.cli("init",queue=self.source_dir/"missing.db",extra=("--confirm-init",)),
                       self.cli("init",ledger=self.source_dir/"receipt.sqlite3",extra=("--confirm-init",)),
                       self.cli("init",ledger=self.ordinary/"other.sqlite3",extra=("--confirm-init",)),
                       self.cli("init",extra=("--confirm-init",),env={**self.env,"AGENT_DB_PATH":str(self.queue)})):
            self.refusal(result)
        self.assertEqual(set(self.ledger_dir.iterdir()),set())
        self.init();before=fingerprint(self.ledger)
        for result in (self.cli("init",extra=("--confirm-init",)),
                       self.cli("ack",extra=("--event-key",self.first["event_key"],"--finished-at",self.first["finished_at"])),
                       self.ack({**self.first,"finished_at":"2020-01-01T00:00:00.000000+00:00"}),
                       self.ack({**self.first,"event_key":self.queued+":succeeded"}),
                       self.ack({**self.first,"event_key":self.first["task_id"]+":queued"}),
                       self.ack(self.first,extra=("--filter","cancelled")),
                       self.ack(self.first,extra=("--after","all|"+self.first["finished_at"]+"|"+self.first["task_id"])),
                       self.ack(self.first,extra=("--private="+SECRET,))):
            self.refusal(result)
        self.assertEqual(fingerprint(self.ledger),before);self.assertEqual(self.inspect()["receipt_count"],0)

    def test_path_alias_binding_lock_and_corruption_fail_closed(self):
        self.init();before=fingerprint(self.ledger)
        alias=self.root/"queue-alias.db";alias.symlink_to(self.queue)
        self.refusal(self.ack(self.first,queue=alias))
        other_dir=self.root/"other";other_dir.mkdir(mode=0o700)
        other=other_dir/"copied.db";shutil.copyfile(self.queue,other);other.chmod(0o600)
        self.refusal(self.ack(self.first,queue=other))
        saved_path=self.source_dir/"original-inode.db";self.queue.rename(saved_path)
        try:
            shutil.copyfile(saved_path,self.queue);self.queue.chmod(0o600)
            self.refusal(self.ack(self.first))
        finally:
            self.queue.unlink();saved_path.rename(self.queue)
        wrong=self.source_dir/"receipt.sqlite3";wrong.symlink_to(self.ledger)
        self.refusal(self.ack(self.first,ledger=wrong))
        hard=self.ledger_dir/"linked.sqlite3";os.link(self.ledger,hard)
        self.refusal(self.ack(self.first,ledger=hard));hard.unlink()
        self.refusal(self.ack(self.first,env={**self.env,"SESSION_DB_PATH":str(self.ledger)}))
        self.refusal(self.ack(self.first,env={**self.env,"AI_REMOTE_DURABLE_BUDGET_PATH":str(self.ledger)+"-journal"}))
        self.assertEqual(fingerprint(self.ledger),before)
        original_lock=self.lock.with_name("saved-lock");self.lock.rename(original_lock)
        try:
            self.refusal(self.ack(self.first));self.assertFalse(self.lock.exists())
            self.lock.symlink_to(self.sentinel);self.refusal(self.ack(self.first));self.assertTrue(self.lock.is_symlink())
            self.lock.unlink()
        finally:original_lock.rename(self.lock)
        self.good(self.ack(self.first));saved=self.inspect()["receipts"]
        with sqlite3.connect(self.ledger) as db:db.execute("DROP TRIGGER ack_receipts_no_update")
        damaged=fingerprint(self.ledger)
        self.refusal(self.ack(self.second));self.refusal(self.cli("inspect",extra=("--confirm-read",)))
        self.assertEqual(fingerprint(self.ledger),damaged)
        with sqlite3.connect(self.ledger) as db:db.execute(TRIGGERS["ack_receipts_no_update"])
        self.assertEqual(self.inspect()["receipts"],saved)

    def test_no_private_payload_read_no_network_and_capacity(self):
        real_connect=sqlite3.connect;calls=[]
        def guarded_connect(path,*args,**kwargs):
            db=real_connect(path,*args,**kwargs)
            if str(path).startswith(self.queue.as_uri()):
                self.assertIn("mode=ro",str(path));calls.append("source")
                def authorizer(action,table,column,*rest):
                    if (action==sqlite3.SQLITE_READ and column in ("arguments_json","result_json","error_code")) or action in (sqlite3.SQLITE_INSERT,sqlite3.SQLITE_UPDATE,sqlite3.SQLITE_DELETE):
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK
                db.set_authorizer(authorizer)
            return db
        with patch("sqlite3.connect",side_effect=guarded_connect), \
             patch("socket.socket",side_effect=AssertionError("unexpected network")), \
             patch("subprocess.Popen",side_effect=AssertionError("unexpected process")), \
             patch("offline.notification_ack.MAX_RECEIPTS",1):
            init_ledger(self.queue,self.ledger,confirm=True)
            result=acknowledge(self.queue,self.ledger,self.first["event_key"],self.first["finished_at"],confirm=True)
            self.assertNotIn(SECRET,json.dumps(result,ensure_ascii=False))
            with self.assertRaises(AckRefused):
                acknowledge(self.queue,self.ledger,self.second["event_key"],self.second["finished_at"],confirm=True)
            self.assertEqual(inspect_ledger(self.queue,self.ledger,confirm=True)["receipt_count"],1)
        self.assertGreaterEqual(len(calls),4);self.assertNotIn(SECRET.encode(),self.ledger.read_bytes())

    def test_concurrent_explicit_ack_has_one_first_receipt(self):
        self.init()
        cmd=[sys.executable,"-m","offline.notification_ack","ack","--queue",str(self.queue),
             "--ledger",str(self.ledger),"--event-key",self.first["event_key"],
             "--finished-at",self.first["finished_at"],"--confirm-ack"]
        children=[subprocess.Popen(cmd,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(2)]
        results=[]
        try:
            for child in children:
                out,err=child.communicate(timeout=10)
                result=subprocess.CompletedProcess(cmd,child.returncode,out,err)
                if child.returncode==0:results.append(self.good(result))
                else:self.refusal(result)
        finally:
            for child in children:
                if child.poll() is None:child.kill()
                child.communicate()
        self.assertEqual(sum(r["status"]=="acknowledged" for r in results),1)
        stored=self.inspect();self.assertEqual(stored["receipt_count"],1)
        retry=self.good(self.ack(self.first));self.assertEqual(retry["status"],"already_acknowledged")
        self.assertEqual(retry["receipt"],stored["receipts"][0])
        self.assertTrue(all(r["receipt"]==retry["receipt"] for r in results))

    def test_unreviewed_ledger_journal_never_auto_recovers(self):
        self.init();before=fingerprint(self.ledger);journal=Path(str(self.ledger)+"-journal")
        journal.write_bytes(b"synthetic ambiguous journal");journal.chmod(0o600)
        self.refusal(self.ack(self.first));self.refusal(self.cli("inspect",extra=("--confirm-read",)))
        self.assertEqual(journal.read_bytes(),b"synthetic ambiguous journal");journal.unlink()
        self.assertEqual(fingerprint(self.ledger),before)

    def test_real_queue_grows_new_page_and_conflicting_terminal_timestamp(self):
        self.init();first=self.good(self.ack(self.first))["receipt"];store=TaskStore(self.queue)
        for _ in range(21):store.cancel(store.schedule("clock.now",{},PAST)["id"])
        self.originals[self.queue]=fingerprint(self.queue)
        front=notifications_page(self.queue);self.assertIsNotNone(front["next_after"])
        self.assertNotIn(self.first["event_key"],[r["event_key"] for r in front["items"]])
        self.refusal(self.ack(self.first))
        next_page=notifications_page(self.queue,after=front["next_after"])
        self.assertIn(self.first["event_key"],[r["event_key"] for r in next_page["items"]])
        replay=self.good(self.ack(self.first,extra=("--after",front["next_after"])))
        self.assertEqual(replay["receipt"],first)
        from agent.owner_status import TABLE
        altered=due_text(datetime.fromisoformat(self.first["finished_at"])-timedelta(seconds=1))
        with sqlite3.connect(self.queue) as db:db.execute(f"UPDATE {TABLE} SET finished_at=? WHERE id=?",(altered,self.first["task_id"]))
        self.originals[self.queue]=fingerprint(self.queue);page=notifications_page(self.queue);cursor=page["next_after"]
        all_rows=page["items"]+notifications_page(self.queue,after=cursor)["items"]
        changed=next(r for r in all_rows if r["event_key"]==self.first["event_key"])
        before=fingerprint(self.ledger)
        args=() if changed in page["items"] else ("--after",cursor)
        self.refusal(self.ack(changed,extra=args));self.assertEqual(fingerprint(self.ledger),before)


if __name__=="__main__":
    unittest.main()
