"""Synthetic offline plan ledger smoke, no runtime worker or model execution."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from agent.backup import verify_agent_backup
from agent.plans import validate_plan_draft
from agent.tasks import TaskStore
from memory.sqlite_store import MemoryStore


SECRET = "synthetic-only plan query"


def require(condition, label):
    if not condition:
        raise RuntimeError("Synthetic AGENT ledger check failed: " + label)


def fingerprint(path):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (path, Path(str(path)+"-wal"), Path(str(path)+"-journal"), Path(str(path)+"-shm"))
            if p.exists() and (p==path or p.stat().st_size)}


def cli(module, *args, data=None, expect=True):
    result=subprocess.run([sys.executable,"-m",module,*map(str,args)], input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
    require((result.returncode==0)==expect, "CLI result for "+module)
    if not expect:
        return None
    try:
        payload=result.stdout
        if module=="memory.recovery":
            prefix=f"Memory recovery {args[0]}: verified\n".encode("utf-8")
            require(payload.startswith(prefix),"recovery verification marker")
            payload=payload[len(prefix):]
        return json.loads(payload)
    except (ValueError,TypeError):
        raise RuntimeError("Invalid synthetic CLI report") from None


def smoke():
    with tempfile.TemporaryDirectory(prefix="k01-plan-smoke-") as temp:
        root=Path(temp)
        v0,v2,v3,v4=(root/f"queue{v}.sqlite3" for v in (0,2,3,4))
        source=TaskStore(v0)
        source.schedule("clock.now",{},datetime(2026,12,25,tzinfo=timezone.utc))
        before0=fingerprint(v0)
        cli("agent.queue_controls","--source",v0,"--staging",v2)
        before2=fingerprint(v2)
        cli("agent.queue_controls","--dependencies","--source",v2,"--staging",v3)
        before3=fingerprint(v3)
        staged=cli("agent.queue_controls","--plans","--source",v3,"--staging",v4)
        require(staged["schema_version"]==4 and staged["plans"]["plan_count"]==0,"explicit v4 staging")
        plan={"format_version":1,"plan_id":"8d567b99-e7a1-4efb-848e-7dc5f2eec123","steps":[
            {"id":"time","tool":"clock.now","arguments":{},"due_at":"2020-01-15T05:00:00Z","priority":0,"predecessor_ids":[]},
            {"id":"count","tool":"memory.search_count","arguments":{"query":SECRET},"due_at":"2020-01-15T05:00:00Z","priority":1,"predecessor_ids":["time"]}
        ]}
        raw=json.dumps(plan).encode("utf-8")
        preview=cli("agent.plans",data=raw)
        digest=preview["intent_sha256"]
        require(preview==validate_plan_draft(plan) and not preview["enqueued"],"preview")
        before4=fingerprint(v4)
        args=("--queue",v4,"--intent-sha256",digest)
        cli("agent.plan_ledger",*args,data=raw,expect=False)
        require(fingerprint(v4)==before4,"unconfirmed enqueue unchanged")
        first=cli("agent.plan_ledger",*args,"--confirm-staged-plan-enqueue",data=raw)
        require(first["status"]=="staged_enqueued" and first["paused"] is True and first["execution_enabled"] is False,"paused atomic enqueue")
        require(SECRET not in json.dumps(first),"private query not in enqueue report")
        after4=fingerprint(v4)
        retry=cli("agent.plan_ledger",*args,"--confirm-staged-plan-enqueue",data=raw)
        require(retry=={**first,"status":"already_staged"} and fingerprint(v4)==after4,"exact idempotent retry")
        changed=json.loads(raw);changed["steps"][1]["priority"]=2
        changed_digest=validate_plan_draft(changed)["intent_sha256"]
        cli("agent.plan_ledger","--queue",v4,"--intent-sha256",changed_digest,"--confirm-staged-plan-enqueue",data=json.dumps(changed).encode(),expect=False)
        require(fingerprint(v4)==after4,"changed intent refused")
        with closing(sqlite3.connect(v4.as_uri()+"?mode=ro",uri=True)) as db:
            require(set(db.execute("SELECT id,status,paused,started_at,result_json FROM agent_tasks_v4 WHERE id IN (SELECT task_id FROM agent_plan_steps)"))==
                    {(tid,"queued",1,None,None) for tid in first["task_ids"].values()},"exact paused rows")
            require(set(db.execute("SELECT task_id,predecessor_id FROM agent_dependencies_v4"))==
                    {(first["task_ids"]["count"],first["task_ids"]["time"])},"exact dependency")
        require(verify_agent_backup(v4)["plans"]=={"plan_count":1,"step_count":2,"intent_format_version":1},"ledger verification")
        try:TaskStore(v4)
        except ValueError:pass
        else:raise RuntimeError("Runtime accepted offline queue")
        require(fingerprint(v4)==after4,"ordinary runtime refusal unchanged")
        memory=root/"memory.sqlite3";MemoryStore(memory)
        bundle=root/"bundle";report=cli("memory.recovery","backup","--db",memory,"--no-legacy","--agent",v4,"--out",bundle)
        require(report["format_version"]==5 and report["agent_schema_version"]==4 and report["agent_plans"]=={"plan_count":1,"step_count":2,"intent_format_version":1},"format5 backup")
        require(SECRET not in json.dumps(report),"manifest contains only aggregate plan metadata")
        restored=root/"restored"
        require(cli("memory.recovery","restore","--bundle",bundle,"--out",restored)==report,"independent restore")
        restored4=restored/"agent.sqlite3"
        require(cli("agent.plan_ledger","--queue",restored4,"--intent-sha256",digest,"--confirm-staged-plan-enqueue",data=raw)==retry,"restored intent mapping idempotent")
        require(fingerprint(v4)==after4 and fingerprint(v0)==before0 and fingerprint(v2)==before2 and fingerprint(v3)==before3,"original source fingerprints unchanged")
        print("K-01 offline AGENT v4 plan ledger isolated staging/restore: OK")
        # Explicit runtime successor; the original offline v4 ledger must not
        # change, even after activation and actual safe local execution in v5.
        v5=root/"queue5.sqlite3"
        runtime=cli("agent.queue_controls","--plan-runtime","--source",v4,"--staging",v5)
        require(runtime["schema_version"]==5 and runtime["runtime"]["activated_plan_count"]==0,"v5 staging")
        common=("--queue",v5,"--plan-id",plan["plan_id"],"--intent-sha256",digest)
        initial=cli("agent.plan_runtime",*common,"inspect")
        require(initial["activated_at"] is None and all(row["status"]=="not_activated" for row in initial["steps"]),"inactive staged runtime")
        before5=fingerprint(v5)
        cli("agent.plan_runtime",*common,"run","--confirm-local-run",expect=False)
        cli("agent.plan_runtime",*common,"activate",expect=False)
        require(fingerprint(v5)==before5,"unconfirmed and unactivated runtime unchanged")
        activated=cli("agent.plan_runtime",*common,"activate","--confirm-activation")
        require(activated["status"]=="activated","explicit activation")
        active_before=fingerprint(v5)
        require(cli("agent.plan_runtime",*common,"activate","--confirm-activation")["status"]=="already_activated" and fingerprint(v5)==active_before,"activation idempotence")
        cli("agent.plan_runtime",*common,"run","--max-ticks","8",expect=False)
        require(fingerprint(v5)==active_before,"unconfirmed run unchanged")
        clock=cli("agent.plan_runtime",*common,"run","--confirm-local-run","--max-ticks","1")
        require(clock["events"]==[{"task_id":first["task_ids"]["time"],"status":"succeeded"}],"actual clock predecessor")
        after_clock=fingerprint(v5)
        cli("agent.plan_runtime",*common,"run","--confirm-local-run",expect=False)
        require(fingerprint(v5)==after_clock,"missing explicit memory source refused before claim")
        source_memory=root/"source-memory.sqlite3";store=MemoryStore(source_memory)
        store.create_profile("other","Synthetic other")
        store.add_item("sergio","fact",SECRET,"fixture")
        store.add_item("other","fact",SECRET,"fixture")
        archived=store.add_item("sergio","fact",SECRET+" archived","fixture")
        store.archive_item(archived,changed_by="sergio")
        # Explicitly quiesce the synthetic source into standalone rollback
        # journal format before hashing; shared-memory bytes are not a
        # stable database fingerprint while SQLite WAL coordination is active.
        with closing(sqlite3.connect(source_memory)) as db:
            require(db.execute("PRAGMA journal_mode=DELETE").fetchone()[0]=="delete","standalone memory fixture")
        memory_before=fingerprint(source_memory)
        copy=root/"verified-memory-copy"
        cli("memory.recovery","backup","--db",source_memory,"--no-legacy","--out",copy)
        memory_copy=copy/"memory.sqlite3";copy_before=fingerprint(memory_copy)
        run=cli("agent.plan_runtime",*common,"run","--confirm-local-run","--max-ticks","8","--memory-copy",memory_copy)
        require(run["events"]==[{"task_id":first["task_ids"]["count"],"status":"succeeded"}],"actual memory count after predecessor")
        require(SECRET not in json.dumps(run),"private query not in execution report")
        with closing(sqlite3.connect(v5.as_uri()+"?mode=ro",uri=True)) as db:
            actual=json.loads(db.execute("SELECT result_json FROM agent_plan_execution WHERE task_id=?",(first["task_ids"]["count"],)).fetchone()[0])
            require(actual=={"count":1,"limit":100,"may_have_more":False},"exact owner active count")
            require(db.execute("SELECT count(*) FROM agent_tasks_v5 WHERE id IN (SELECT task_id FROM agent_plan_steps) AND status='queued' AND paused=1").fetchone()[0]==2,"original immutable paused intent preserved")
        finished=fingerprint(v5)
        require(cli("agent.plan_runtime",*common,"run","--confirm-local-run","--max-ticks","8","--memory-copy",memory_copy)["executed"]==0 and fingerprint(v5)==finished,"no repeat of terminal tasks")
        try:TaskStore(v5)
        except ValueError:pass
        else:raise RuntimeError("Ordinary runtime accepted v5 queue")
        bundle5=root/"runtime-bundle";report5=cli("memory.recovery","backup","--db",source_memory,"--no-legacy","--agent",v5,"--out",bundle5)
        require(report5["format_version"]==6 and report5["agent_schema_version"]==5 and report5["agent_plan_runtime"]["execution_counts"]=={"queued":0,"running":0,"succeeded":2,"failed":0},"format6 actual execution manifest")
        restored5dir=root/"runtime-restored"
        require(cli("memory.recovery","restore","--bundle",bundle5,"--out",restored5dir)==report5,"v5 independent restore")
        restored5=restored5dir/"agent.sqlite3"
        require(cli("agent.plan_runtime","--queue",restored5,"--plan-id",plan["plan_id"],"--intent-sha256",digest,"run","--confirm-local-run","--max-ticks","8","--memory-copy",memory_copy)["executed"]==0,"restored terminal work not replayed")

        for path,baseline in ((v4,after4),(v0,before0),(v2,before2),(v3,before3),(source_memory,memory_before),(memory_copy,copy_before),(v5,finished)):
            require(fingerprint(path)==baseline,"runtime source fingerprint "+path.name)
        print("K-01 staged AGENT v5 explicit local execution/restore: OK")


if __name__=="__main__":
    if sys.argv[1:]!=["--synthetic-only"]:
        raise SystemExit("Synthetic-only smoke required")
    smoke()
