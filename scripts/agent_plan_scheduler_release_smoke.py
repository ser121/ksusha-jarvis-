"""Standalone synthetic finite staged-v5 scheduler release smoke (stdin capable)."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

PLAN="05afed1b-83e4-4ba2-a034-53085415b17a"
QUERY="синтетический запрос % 😀"
MARKER="K-01 staged AGENT v5 finite local scheduler/stop/restart/no-replay: OK"


def require(condition,label):
    if not condition:
        raise RuntimeError("Synthetic staged scheduler smoke failed: "+label)


def fingerprints(paths):
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for path in paths
            for p in (path,Path(str(path)+"-wal"),Path(str(path)+"-journal"),Path(str(path)+"-shm"))
            if p.exists() and (p==path or p.stat().st_size)}


def fixture_env(root):
    # No inherited app credentials, proxies, provider or ordinary production paths.
    return {"PATH":os.defpath,"HOME":str(root),"TMPDIR":str(root),"LANG":"C.UTF-8",
            "PYTHONDONTWRITEBYTECODE":"1","PYTHONUNBUFFERED":"1",
            "AGENT_DB_PATH":str(root/"queue3.db"),"MEMORY_DB_PATH":str(root/"source.db"),
            "MEMORY_LEGACY_JSON_PATH":str(root/"legacy.json"),"SESSION_DB_PATH":str(root/"sessions.db"),
            "AI_PROVIDER":"disabled","VOICE_PROVIDER":"disabled",
            "AI_REMOTE_DURABLE_BUDGET_PATH":str(root/"unused-budget.db"),
            "AGENT_PLAN_RUNTIME_MODE":"disabled","AGENT_PLAN_RUNTIME_PATH":str(root/"unused-api.db"),
            "AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH":str(root/"unused-api-copy.db")}


SEED=r"""
import json,sys
from pathlib import Path
from agent.tasks import TaskStore
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies,stage_plan_ledger,stage_plan_runtime
from agent.plans import validate_plan_draft
from agent.plan_ledger import enqueue_staged_plan
from agent.backup import verify_agent_backup
from agent.plan_runtime import activate_plan
from memory.sqlite_store import MemoryStore
from memory.recovery import export_bundle,verify_bundle

root=Path(sys.argv[1]);pid=sys.argv[2];query=sys.argv[3]
v0,v2,v3,v4,v5=[root/f"queue{v}.db" for v in (0,2,3,4,5)]
TaskStore(v0)
stage_queue_controls(v0,v2);stage_queue_dependencies(v2,v3);stage_plan_ledger(v3,v4)
def step(sid,priority,parents=(),due="2020-01-01T00:00:00Z",count=False):
    return {"id":sid,"tool":"memory.search_count" if count else "clock.now",
            "arguments":{"query":query} if count else {},"due_at":due,
            "priority":priority,"predecessor_ids":list(parents)}
draft={"format_version":1,"plan_id":pid,"steps":[step("a",2),step("b",2,("a",),count=True),
       step("c",1),step("d",1,("c",),count=True),step("e",0,("d",)),step("f",0),
       step("future",0,due="2099-01-01T00:00:00Z")]}
digest=validate_plan_draft(draft)["intent_sha256"]
mapping=enqueue_staged_plan(v4,draft,expected_digest=digest,confirm=True)["task_ids"]
stage_plan_runtime(v4,v5)
if verify_agent_backup(v5)["runtime"]["activated_plan_count"]!=0:
    raise RuntimeError("fixture unexpectedly activated")
source=root/"source.db";store=MemoryStore(source)
store.create_profile("other","Synthetic other")
store.add_item("sergio","fact",query,"synthetic")
store.add_item("other","fact",query,"excluded")
store.add_item("sergio","fact",query.replace("%","ordinary"),"excluded")
archived=store.add_item("sergio","fact",query+" archived","excluded")
store.archive_item(archived,changed_by="sergio")
copy=root/"memory-copy";expected=export_bundle(source,copy,None)
if verify_bundle(copy)!=expected:
    raise RuntimeError("offline memory copy verification failed")
print(json.dumps({"digest":digest,"mapping":mapping}))
"""

ACTIVATE=r"""
from agent.plan_runtime import activate_plan
import sys
activate_plan(sys.argv[1],sys.argv[2],sys.argv[3],confirm=True)
"""

BLOCK=r"""
from agent.plan_runtime import run_plan
from agent.tools import ToolRegistry
import sys,time
def block(query):
    time.sleep(120)
    return 0
run_plan(sys.argv[1],sys.argv[2],sys.argv[3],ToolRegistry(block),confirm=True)
"""


def main():
    with tempfile.TemporaryDirectory(prefix="k01-staged-scheduler-smoke-",dir="/tmp") as directory:
        root=Path(directory);env=fixture_env(root)
        queue=root/"queue5.db";mem=root/"memory-copy"/"memory.sqlite3"
        seeded=subprocess.run([sys.executable,"-c",SEED,str(root),PLAN,QUERY],
                              env=env,capture_output=True,timeout=30)
        require(seeded.returncode==0,"seed verified isolated copies")
        data=json.loads(seeded.stdout);digest=data["digest"];mapping=data["mapping"]
        originals=[root/f"queue{v}.db" for v in (0,2,3,4)]+[root/"source.db",mem,mem.parent/"manifest.json"]
        before=fingerprints(originals)
        base=[sys.executable,"-m","agent.plan_scheduler","--queue",str(queue),"--plan-id",PLAN,
              "--intent-sha256",digest,"--interval-seconds","5","--memory-copy",str(mem)]

        def cmd(ticks,confirm=True):
            return base+["--max-ticks",str(ticks)]+(["--confirm-local-scheduler"] if confirm else [])

        def run(ticks,confirm=True):
            return subprocess.run(cmd(ticks,confirm),env=env,capture_output=True,timeout=30)

        def refuse(result):
            require(result.returncode==1 and result.stdout==b"" and
                    result.stderr==b"AGENT staged scheduler refused; no automatic retry.\n","fixed refusal")

        def report(result,ticks,succeeded,idle=0,stopped=False):
            expected={"plan_id":PLAN,"ticks":ticks,"succeeded":succeeded,"failed":0,
                      "idle":idle,"stopped":stopped,"execution_bounded":True}
            require(result.returncode==0 and result.stderr==b"" and
                    json.loads(result.stdout)==expected,"metadata-only scheduler report")

        def read_rows():
            with closing(sqlite3.connect(queue.as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
                db.execute("PRAGMA query_only=ON")
                return {sid:(status,started,finished) for sid,status,started,finished in db.execute(
                    "SELECT m.step_id,r.status,r.started_at,r.finished_at FROM agent_plan_steps m "
                    "JOIN agent_plan_execution r ON r.task_id=m.task_id WHERE m.plan_id=?",(PLAN,))}

        def status():
            return {sid:record[0] for sid,record in read_rows().items()}

        def wait_state(child,sid,wanted):
            deadline=time.monotonic()+15
            while time.monotonic()<deadline:
                if status().get(sid)==wanted:return
                if child.poll() is not None:break
                time.sleep(.025)
            require(False,"child did not reach expected durable state")

        initial=fingerprints([queue])
        refuse(run(1,False));refuse(run(1))
        require(fingerprints([queue])==initial and not Path(str(queue)+".worker.lock").exists(),
                "no implicit activation or lock creation")
        activated=subprocess.run([sys.executable,"-c",ACTIVATE,str(queue),PLAN,digest],
                                 env=env,capture_output=True,timeout=20)
        require(activated.returncode==0,"separate activation")
        report(run(2),2,2)
        require(status()=={"a":"succeeded","b":"succeeded","c":"queued","d":"queued","e":"queued",
                           "f":"queued","future":"queued"},"two automatic ticks and dependency gates")
        with closing(sqlite3.connect(queue.as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
            value=json.loads(db.execute("SELECT result_json FROM agent_plan_execution WHERE task_id=?",
                                        (mapping["b"],)).fetchone()[0])
        require(value=={"count":1,"limit":100,"may_have_more":False},"bounded owner count from verified snapshot")
        completed={sid:read_rows()[sid] for sid in ("a","b")}

        child=subprocess.Popen(cmd(8),env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            wait_state(child,"c","succeeded")
            child.terminate()
            out,err=child.communicate(timeout=10)
            report(subprocess.CompletedProcess([],child.returncode,out,err),1,1,stopped=True)
        finally:
            if child.poll() is None:child.kill()
            child.communicate()
        require(status()["d"]=="queued","signal stopped further ticks")
        completed["c"]=read_rows()["c"]

        # A separate synthetic running claim is killed while holding the
        # exact shared runtime lock. No scheduler path retries that claim.
        blocked=subprocess.Popen([sys.executable,"-c",BLOCK,str(queue),PLAN,digest],
                                 env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            wait_state(blocked,"d","running")
            refuse(run(1))
        finally:
            if blocked.poll() is None:blocked.kill()
            blocked.wait(timeout=10)
        interrupted=read_rows()["d"]
        report(run(1),1,1)
        report(run(1),1,0,idle=1)
        final=read_rows()
        require(status()=={"a":"succeeded","b":"succeeded","c":"succeeded","d":"running",
                           "e":"queued","f":"succeeded","future":"queued"},"restart due/dependency/no-replay")
        require(final["d"]==interrupted and all(final[sid]==record for sid,record in completed.items()),
                "completed and uncertain claims unchanged")
        require(fingerprints(originals)==before,"prior sources and verified memory copy unchanged")
        for name in ("sessions.db","legacy.json","unused-budget.db","unused-api.db","unused-api-copy.db"):
            require(not (root/name).exists(),"no unrelated stores created")
    print(MARKER)


if __name__=="__main__":
    if sys.argv[1:]!=["--synthetic-only"]:
        raise SystemExit("Synthetic-only smoke required")
    main()
