"""Pure reviewed-plan artifact transport: strict bytes, exact digest, no store access."""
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

from agent.plan_artifact import (InvalidArtifact,MAX_ARTIFACT_BYTES,artifact_report,
    export_artifact,unpack_artifact,verify_artifact)
from agent.plans import MAX_PLAN_BYTES,validate_plan_draft

PLAN_ID="05afed1b-83e4-4ba2-a034-53085415b17a"
DIGEST="d323d06f8ae9bf483614a8eda4cc07a1111e37a494d579691ff4c3d56be2dfe3"
ARTIFACT_SHA="181f4e9898469fd035d9fb29e847472454de0977ebf1a99bc43594dd66917cdb"
QUERY="демо 😀"


def draft():
    return {"format_version":1,"plan_id":PLAN_ID,"steps":[
        {"id":"step1","tool":"clock.now","arguments":{},"due_at":"2027-01-15T07:10:00.000000+00:00","priority":0,"predecessor_ids":[]},
        {"id":"step2","tool":"memory.search_count","arguments":{"query":QUERY},"due_at":"2027-01-15T07:00:00.000000+00:00","priority":2,"predecessor_ids":["step1"]}]}


def encode(data):
    return json.dumps(data,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")


class PlanArtifactTests(unittest.TestCase):
    def setUp(self):
        self.raw=export_artifact(json.dumps(draft(),ensure_ascii=False).encode(),expected_digest=DIGEST)

    def test_exact_cross_language_fixture_and_safe_report(self):
        # Shared digest and artifact byte hash checked independently by WebCrypto JS.
        self.assertEqual(validate_plan_draft(draft())["intent_sha256"],DIGEST)
        self.assertEqual(hashlib.sha256(self.raw).hexdigest(),ARTIFACT_SHA)
        expected={"artifact_version":1,"kind":"k01-plan-draft","intent_sha256":DIGEST,"draft":draft()}
        self.assertEqual(self.raw,encode(expected)+b"\n")
        self.assertIn(b"\\u0434\\u0435\\u043c\\u043e \\ud83d\\ude00",self.raw)
        self.assertEqual(verify_artifact(self.raw,expected_digest=DIGEST)["draft"],draft())
        self.assertEqual(unpack_artifact(self.raw,expected_digest=DIGEST),encode(draft())+b"\n")
        report=artifact_report(self.raw,expected_digest=DIGEST)
        self.assertEqual(report,{"status":"verified_artifact","artifact_version":1,"plan_id":PLAN_ID,
            "intent_sha256":DIGEST,"step_count":2,"enqueued":False,"execution_enabled":False})
        self.assertNotIn(QUERY,json.dumps(report,ensure_ascii=False))

    def test_maximum_eight_steps_escaped_unicode_roundtrip_within_bound(self):
        ids=["s"+str(i)+"a"*30 for i in range(8)]
        value={"format_version":1,"plan_id":PLAN_ID,"steps":[
            {"id":name,"tool":"memory.search_count","arguments":{"query":"😀"*160},
             "due_at":"2027-01-15T07:00:00Z","priority":2,"predecessor_ids":ids[:i]}
            for i,name in enumerate(ids)]}
        candidate=validate_plan_draft(value);digest=candidate["intent_sha256"]
        self.assertLessEqual(len(json.dumps(value).encode()),MAX_PLAN_BYTES)
        artifact=export_artifact(json.dumps(value).encode(),expected_digest=digest)
        self.assertLessEqual(len(artifact),MAX_ARTIFACT_BYTES)
        self.assertEqual(artifact_report(artifact,expected_digest=digest)["step_count"],8)
        self.assertEqual(unpack_artifact(artifact,expected_digest=digest),encode(candidate["draft"])+b"\n")

    def test_corruption_noncanonical_recomputed_tamper_and_mismatch_refused(self):
        for expected in (None,True,"","0"*64,DIGEST.upper()):
            with self.assertRaises(InvalidArtifact):verify_artifact(self.raw,expected_digest=expected)
        altered=json.loads(self.raw);altered["draft"]["steps"][1]["arguments"]["query"]="altered"
        # Even internally consistent tampering cannot pass the independently reviewed digest.
        altered["intent_sha256"]=validate_plan_draft(altered["draft"])["intent_sha256"]
        with self.assertRaises(InvalidArtifact):verify_artifact(encode(altered)+b"\n",expected_digest=DIGEST)
        with self.assertRaises(InvalidArtifact):export_artifact(json.dumps(altered["draft"]).encode(),expected_digest=DIGEST)
        for field,value in (("artifact_version",True),("artifact_version",2),("kind","wrong"),
                            ("intent_sha256","0"*64),("extra","secret")):
            envelope=json.loads(self.raw);envelope[field]=value
            with self.assertRaises(InvalidArtifact):verify_artifact(encode(envelope)+b"\n",expected_digest=DIGEST)
        for corrupt in (self.raw[:-1],self.raw+b" ",b" "+self.raw,
                        json.dumps(json.loads(self.raw),ensure_ascii=False).encode()+b"\n",
                        b'{"artifact_version":1,'+self.raw[1:],b'{"x":NaN}',b'{"x":"\\ud800"}',
                        b"\xff",b"["*2000,b"x"*(MAX_ARTIFACT_BYTES+1)):
            with self.subTest(length=len(corrupt)):
                with self.assertRaises(InvalidArtifact):verify_artifact(corrupt,expected_digest=DIGEST)
        # Strict plan verifier rejects altered shape even before digest check.
        broken=json.loads(self.raw);broken["draft"]["steps"][0]["tool"]="shell.exec"
        with self.assertRaises(InvalidArtifact):verify_artifact(encode(broken)+b"\n",expected_digest=DIGEST)

    def test_pure_functions_do_not_open_paths_or_sqlite(self):
        raw=encode(draft())
        with patch("sqlite3.connect",side_effect=AssertionError("unexpected sqlite")), \
             patch("pathlib.Path.open",side_effect=AssertionError("unexpected file")), \
             patch("os.open",side_effect=AssertionError("unexpected file")):
            artifact=export_artifact(raw,expected_digest=DIGEST)
            self.assertEqual(artifact,self.raw)
            self.assertEqual(artifact_report(artifact,expected_digest=DIGEST)["step_count"],2)
            self.assertEqual(unpack_artifact(artifact,expected_digest=DIGEST),raw+b"\n")

    def test_actual_cli_is_pure_bounded_stdin_and_no_host_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);sentinel=root/"synthetic-existing.db";sentinel.write_bytes(b"untouched")
            missing=root/"not-created.db"
            env={"PATH":os.defpath,"HOME":str(root),"TMPDIR":str(root),"LANG":"C.UTF-8",
                 "PYTHONDONTWRITEBYTECODE":"1","AGENT_DB_PATH":str(sentinel),"MEMORY_DB_PATH":str(sentinel),
                 "MEMORY_LEGACY_JSON_PATH":str(missing),"SESSION_DB_PATH":str(missing),
                 "AGENT_PLAN_RUNTIME_PATH":str(missing),"AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH":str(missing),
                 "AI_REMOTE_DURABLE_BUDGET_PATH":str(missing)}
            def cli(action,raw,digest=DIGEST,*extra):
                return subprocess.run([sys.executable,"-m","agent.plan_artifact",action,"--expect-digest",digest,*extra],
                                      input=raw,env=env,capture_output=True,timeout=10)
            exported=cli("export",encode(draft()))
            self.assertEqual((exported.returncode,exported.stdout,exported.stderr),(0,self.raw,b""))
            verified=cli("verify",self.raw)
            self.assertEqual(verified.returncode,0)
            self.assertEqual(json.loads(verified.stdout),artifact_report(self.raw,expected_digest=DIGEST))
            self.assertNotIn(QUERY.encode(),verified.stdout)
            unpacked=cli("unpack",self.raw)
            self.assertEqual((unpacked.returncode,unpacked.stdout),(0,encode(draft())+b"\n"))
            for bad in (cli("unpack",self.raw,"0"*64),cli("verify",self.raw+b" "),
                        cli("export",b"x"*(MAX_PLAN_BYTES+1)),
                        cli("verify",b"x"*(MAX_ARTIFACT_BYTES+1)),
                        cli("verify",self.raw,DIGEST,str(sentinel))):
                self.assertNotEqual(bad.returncode,0)
                self.assertEqual(bad.stdout,b"")
                self.assertNotIn(QUERY.encode(),bad.stderr)
            for bad in (cli(str(sentinel),self.raw),cli("verify",self.raw,DIGEST,str(sentinel)),
                        cli("verify",self.raw,DIGEST,"--private="+QUERY),
                        subprocess.run([sys.executable,"-m","agent.plan_artifact","verify","--expect",DIGEST],
                                       input=self.raw,env=env,capture_output=True,timeout=10),
                        subprocess.run([sys.executable,"-m","agent.plan_artifact","verify"],
                                       input=self.raw,env=env,capture_output=True,timeout=10)):
                self.assertEqual((bad.returncode,bad.stdout,bad.stderr),
                                 (2,b"",b"Plan artifact refused: invalid_cli_arguments\n"))
            self.assertEqual(sentinel.read_bytes(),b"untouched")
            self.assertFalse(missing.exists())
            self.assertEqual(set(root.iterdir()),{sentinel})


if __name__=="__main__":
    unittest.main()
