"""Pure reviewed receipt snapshots: scoped metadata, explicit carry-forward, no delivery."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

from agent.notification_receipts import (MAX_RECEIPTS,MAX_REQUEST_BYTES,
    ReceiptConflict,parse_request,review_receipts)

SOURCE="05afed1b-83e4-4ba2-a034-53085415b17a"
PLAN="8d567b99-e7a1-4efb-848e-7dc5f2eec123"
FINISHED="2027-01-15T07:00:00.000000+00:00"
ACK="2027-01-15T07:10:00.000000+00:00"
LATER="2027-01-15T08:00:00.000000+00:00"
SECRET="synthetic private Ω"


def scope(kind="ordinary_v3"):
    result={"kind":kind,"source_id":SOURCE}
    if kind=="staged_v5":result.update(plan_id=PLAN,intent_sha256="a"*64)
    return result


def event(n,outcome="succeeded",stamp=FINISHED):
    return {"event_id":f"{uuid.UUID(int=n)}:{outcome}","finished_at":stamp}


def request(events,select,*,prior=None,selected_scope=None,stamp=ACK):
    return {"format_version":1,"scope":selected_scope or scope(),"prior":prior,
            "expected_prior_sha256":prior["snapshot_sha256"] if prior else None,
            "observed":events,"acknowledge_ids":select,"acknowledged_at":stamp}


def rehash(snapshot):
    value={key:item for key,item in snapshot.items() if key!="snapshot_sha256"}
    snapshot["snapshot_sha256"]=hashlib.sha256(json.dumps(value,ensure_ascii=True,
        sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()


class NotificationReceiptTests(unittest.TestCase):
    def test_explicit_selection_idempotency_scope_and_non_delivery_report(self):
        a,b=event(1),event(2,"failed")
        first=request([a,b],[a["event_id"]])
        untouched=deepcopy(first)
        with self.assertRaises(ReceiptConflict):review_receipts(first)
        result=review_receipts(first,confirm=True)
        self.assertEqual(first,untouched)
        snapshot=result["snapshot"]
        self.assertEqual(snapshot["receipts"],[{**a,"acknowledged_at":ACK}])
        self.assertEqual(result["report"],{"observed_terminal_metadata_count":2,"owner_acknowledged_count":1,
            "unacknowledged_count":1,"new_receipt_count":1,"already_acknowledged_selected_count":0,
            "queue_read":False,"persisted":False,"delivery_attempted":False,"delivery_verified":False,
            "execution_enabled":False})
        replay=review_receipts(request([b,a],[a["event_id"]],prior=snapshot,stamp=LATER),confirm=True)
        self.assertEqual(replay["snapshot"],snapshot)
        self.assertEqual(replay["report"]["already_acknowledged_selected_count"],1)
        self.assertEqual(replay["report"]["new_receipt_count"],0)
        second=review_receipts(request([b,a],[b["event_id"],a["event_id"]],prior=snapshot,stamp=LATER),confirm=True)
        self.assertEqual(second["snapshot"]["receipts"],[{**a,"acknowledged_at":ACK},{**b,"acknowledged_at":LATER}])
        self.assertEqual(second["report"]["unacknowledged_count"],0)
        prior_only=review_receipts(request([],[],prior=second["snapshot"],stamp=LATER),confirm=True)
        self.assertEqual(prior_only["snapshot"],second["snapshot"])
        self.assertEqual(prior_only["report"]["observed_terminal_metadata_count"],0)

    def test_strict_scope_conflict_tamper_time_and_schema_refusals(self):
        a=event(1);snapshot=review_receipts(request([a],[a["event_id"]]),confirm=True)["snapshot"]
        valid=request([a],[a["event_id"]],prior=snapshot,stamp=LATER)
        changes=[
            lambda x:x.update(format_version=True),lambda x:x.update(acknowledged_at=FINISHED),
            lambda x:x["scope"].update(source_id=PLAN),lambda x:x.update(expected_prior_sha256="0"*64),
            lambda x:x["observed"][0].update(finished_at=ACK),lambda x:x["observed"][0].update(event_id=event(1,"failed")["event_id"]),
            lambda x:x["observed"].append(deepcopy(a)),lambda x:x["acknowledge_ids"].append(a["event_id"]),
            lambda x:x["acknowledge_ids"].append(event(2)["event_id"]),lambda x:x["observed"][0].update(text=SECRET),
            lambda x:x["observed"][0].update(event_id=event(1,"queued")["event_id"]),
            lambda x:x["observed"][0].update(finished_at="2027-01-15T07:00:00Z"),
            lambda x:x["observed"][0].update(finished_at="2027-01-15T09:00:00.000000+00:00"),
            lambda x:x["prior"]["receipts"].append(deepcopy(x["prior"]["receipts"][0])),
            lambda x:x["prior"]["receipts"][0].update(acknowledged_at=LATER),
            lambda x:x["prior"]["receipts"][0].update(delivered=True),
            lambda x:x["scope"].update(path=SECRET),lambda x:x.update(secret=SECRET),
            lambda x:x["observed"][0].update(event_id=SECRET),lambda x:x["observed"][0].update(event_id=[]),
        ]
        for change in changes:
            damaged=deepcopy(valid);change(damaged)
            with self.assertRaises(ReceiptConflict) as error:review_receipts(damaged,confirm=True)
            self.assertNotIn(SECRET,str(error.exception))
        tampered=deepcopy(valid)
        tampered["prior"]["receipts"][0]["acknowledged_at"]=LATER;rehash(tampered["prior"])
        with self.assertRaises(ReceiptConflict):review_receipts(tampered,confirm=True)
        for raw in (b"\xff",b"",b"["*2000,b" "*(MAX_REQUEST_BYTES+1),
                    b'{"format_version":1,"format_version":1}',b'{"x":NaN}',b'{"x":1e999}'):
            with self.assertRaises(ReceiptConflict):parse_request(raw,confirm=True)

    def test_staged_outcomes_separate_from_v3_and_max_eight(self):
        events=[event(1,"tool_succeeded"),event(2,"tool_failed"),event(3,"interruption_resolved")]
        s=scope("staged_v5")
        result=review_receipts(request(events,[x["event_id"] for x in events],selected_scope=s),confirm=True)
        self.assertEqual(len(result["snapshot"]["receipts"]),3)
        self.assertFalse(result["report"]["delivery_verified"])
        with self.assertRaises(ReceiptConflict):review_receipts(request(events,[],selected_scope=scope()),confirm=True)
        with self.assertRaises(ReceiptConflict):review_receipts(request([event(1)],[],selected_scope=s),confirm=True)
        with self.assertRaises(ReceiptConflict):review_receipts(request([event(n,"tool_succeeded") for n in range(8,17)],[],selected_scope=s),confirm=True)
        wider=[event(n,"tool_succeeded") for n in range(8,14)]
        with self.assertRaises(ReceiptConflict):review_receipts(request(wider,[],selected_scope=s,prior=result["snapshot"]),confirm=True)

    def test_bounded_capacity_and_no_io(self):
        prior=None
        for start in range(1,MAX_RECEIPTS+1,20):
            entries=[event(n) for n in range(start,min(start+20,MAX_RECEIPTS+1))]
            prior=review_receipts(request(entries,[x["event_id"] for x in entries],prior=prior),confirm=True)["snapshot"]
        self.assertEqual(len(prior["receipts"]),MAX_RECEIPTS)
        excess=event(MAX_RECEIPTS+1)
        with self.assertRaises(ReceiptConflict):review_receipts(request([excess],[excess["event_id"]],prior=prior),confirm=True)
        with self.assertRaises(ReceiptConflict):review_receipts(request([event(n) for n in range(21)],[]),confirm=True)
        raw=json.dumps(request([event(1)],[event(1)["event_id"]],prior=prior)).encode()
        self.assertLessEqual(len(raw),MAX_REQUEST_BYTES)
        with patch("builtins.open",side_effect=AssertionError("unexpected file")), \
             patch("os.open",side_effect=AssertionError("unexpected file")), \
             patch("pathlib.Path.open",side_effect=AssertionError("unexpected file")), \
             patch("sqlite3.connect",side_effect=AssertionError("unexpected database")), \
             patch("socket.socket",side_effect=AssertionError("unexpected socket")), \
             patch("subprocess.Popen",side_effect=AssertionError("unexpected process")):
            self.assertEqual(parse_request(raw,confirm=True)["snapshot"],prior)

    def test_actual_subprocess_restart_uses_only_explicit_prior_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);sentinel=root/"synthetic.db";sentinel.write_bytes(b"untouched")
            missing=root/"not-created.db"
            env={"PATH":os.defpath,"HOME":str(root),"TMPDIR":str(root),"LANG":"C.UTF-8",
                 "PYTHONDONTWRITEBYTECODE":"1","AGENT_DB_PATH":str(sentinel),"MEMORY_DB_PATH":str(sentinel),
                 "SESSION_DB_PATH":str(missing),"AI_REMOTE_DURABLE_BUDGET_PATH":str(missing),
                 "AGENT_PLAN_RUNTIME_PATH":str(missing)}
            def cli(value,*args):
                return subprocess.run([sys.executable,"-m","agent.notification_receipts",*args],
                    input=json.dumps(value).encode(),env=env,capture_output=True,timeout=10)
            a=event(1);value=request([a],[a["event_id"]])
            first=cli(value,"--confirm-reviewed");self.assertEqual((first.returncode,first.stderr),(0,b""))
            expected=json.loads(first.stdout)
            self.assertEqual(expected,review_receipts(value,confirm=True))
            replay=cli(request([a],[a["event_id"]],prior=expected["snapshot"],stamp=LATER),"--confirm-reviewed")
            self.assertEqual((replay.returncode,replay.stderr),(0,b""))
            self.assertEqual(json.loads(replay.stdout)["snapshot"],expected["snapshot"])
            for refused in (cli(value),cli(value,"--confirm-reviewed",str(sentinel)),
                            cli({**value,"observed":[{"event_id":SECRET,"finished_at":FINISHED}]},"--confirm-reviewed")):
                self.assertEqual((refused.returncode,refused.stdout),(2,b""))
                self.assertNotIn(SECRET.encode(),refused.stderr)
                self.assertNotIn(str(sentinel).encode(),refused.stderr)
            self.assertEqual(sentinel.read_bytes(),b"untouched")
            self.assertEqual(set(root.iterdir()),{sentinel})


if __name__=="__main__":
    unittest.main()
