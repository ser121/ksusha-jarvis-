"""Standalone synthetic stdin-only reviewed-plan artifact transport smoke."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

PLAN_ID="05afed1b-83e4-4ba2-a034-53085415b17a"
# Independent shared WebCrypto fixture, not derived from the CLI under test.
DIGEST="d323d06f8ae9bf483614a8eda4cc07a1111e37a494d579691ff4c3d56be2dfe3"
ARTIFACT_SHA="181f4e9898469fd035d9fb29e847472454de0977ebf1a99bc43594dd66917cdb"
QUERY="демо 😀"
MARKER="K-01 reviewed AGENT plan artifact stdin transport/no-queue/no-echo: OK"


def require(condition,label):
    if not condition:
        raise RuntimeError("Synthetic artifact smoke failed: "+label)


def encode(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")


def draft():
    return {"format_version":1,"plan_id":PLAN_ID,"steps":[
        {"id":"step1","tool":"clock.now","arguments":{},"due_at":"2027-01-15T07:10:00.000000+00:00","priority":0,"predecessor_ids":[]},
        {"id":"step2","tool":"memory.search_count","arguments":{"query":QUERY},"due_at":"2027-01-15T07:00:00.000000+00:00","priority":2,"predecessor_ids":["step1"]}]}


def main():
    with tempfile.TemporaryDirectory(prefix="k01-artifact-smoke-",dir="/tmp") as directory:
        root=Path(directory)
        sentinel=root/"synthetic-existing.db"
        sentinel.write_bytes(b"synthetic immutable sentinel")
        missing=root/"not-created.db"
        # Never pass actual credentials, host config, proxies or data paths.
        env={"PATH":os.defpath,"HOME":str(root),"TMPDIR":str(root),"LANG":"C.UTF-8",
             "PYTHONDONTWRITEBYTECODE":"1","PYTHONUNBUFFERED":"1",
             "AGENT_DB_PATH":str(sentinel),"MEMORY_DB_PATH":str(sentinel),
             "MEMORY_LEGACY_JSON_PATH":str(missing),"SESSION_DB_PATH":str(missing),
             "AI_REMOTE_DURABLE_BUDGET_PATH":str(missing),
             "AGENT_PLAN_RUNTIME_PATH":str(missing),"AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH":str(missing)}
        def cli(args,raw):
            return subprocess.run([sys.executable,"-m","agent.plan_artifact",*args],
                                  input=raw,env=env,capture_output=True,timeout=10)
        def run(action,raw,digest=DIGEST):
            return cli([action,"--expect-digest",digest],raw)
        def rejected(result,code):
            require(result.returncode==2 and result.stdout==b"" and
                    result.stderr==("Plan artifact refused: "+code+"\n").encode("ascii"),
                    "fixed refusal")
        raw=json.dumps(draft(),ensure_ascii=False).encode("utf-8")
        exported=run("export",raw)
        require(exported.returncode==0 and exported.stderr==b"","export")
        artifact=exported.stdout
        expected={"artifact_version":1,"kind":"k01-plan-draft","intent_sha256":DIGEST,"draft":draft()}
        require(artifact==encode(expected)+b"\n" and hashlib.sha256(artifact).hexdigest()==ARTIFACT_SHA,
                "exact cross-language canonical artifact")
        verified=run("verify",artifact)
        report={"status":"verified_artifact","artifact_version":1,"plan_id":PLAN_ID,
                "intent_sha256":DIGEST,"step_count":2,"enqueued":False,"execution_enabled":False}
        require(verified.returncode==0 and verified.stdout==encode(report)+b"\n" and verified.stderr==b"",
                "metadata-only verification")
        unpacked=run("unpack",artifact)
        require(unpacked.returncode==0 and unpacked.stdout==encode(draft())+b"\n" and unpacked.stderr==b"",
                "exact canonical unpack")
        rejected(run("verify",artifact,"0"*64),"reviewed_digest_mismatch")
        rejected(run("unpack",artifact+b" "),"noncanonical_artifact")
        changed=json.loads(artifact)
        changed["draft"]["steps"][1]["arguments"]["query"]="altered synthetic"
        # Build a matching changed digest independently. Still not reviewed.
        changed["intent_sha256"]=hashlib.sha256(encode(changed["draft"])).hexdigest()
        rejected(run("verify",encode(changed)+b"\n"),"reviewed_digest_mismatch")
        rejected(run("export",b"x"*(24*1024+1)),"invalid_draft")
        rejected(run("verify",b"x"*(24*1024+513)),"invalid_artifact_body")
        rejected(run("verify",artifact,str(sentinel)),"invalid_expected_digest")
        for args in ([str(sentinel),"--expect-digest",DIGEST],
                     ["verify","--expect-digest",DIGEST,str(sentinel)],
                     ["verify","--expect-digest",DIGEST,"--private="+QUERY],
                     ["verify","--expect",DIGEST],["verify"]):
            rejected(cli(args,artifact),"invalid_cli_arguments")
        require(set(root.iterdir())=={sentinel} and sentinel.read_bytes()==b"synthetic immutable sentinel",
                "no store path changes or queue creation")
    print(MARKER)


if __name__=="__main__":
    if sys.argv[1:]!=["--synthetic-only"]:
        raise SystemExit("Synthetic-only smoke required")
    main()
