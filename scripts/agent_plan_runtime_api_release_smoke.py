"""Standalone synthetic staged-v5 owner HTTP smoke. Loopback and private temp copies only."""
from contextlib import closing,contextmanager
import hashlib
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

PASSWORD="k01-staged-runtime-smoke-only-password"
SECRET="synthetic release runtime literal % fixture"
BASE="/agent/plan-runtime/"
CAP=BASE+"capabilities"
STATUS=BASE+"status"
ACT=BASE+"activate"
RUN=BASE+"run-one"
REPORT=BASE+"report"
MARKER="K-01 staged AGENT v5 owner HTTP default-off/observe/confirmed run-one: OK"
REPORT_MARKER="K-01 staged AGENT v5 owner terminal report/no-replay: OK"


def require(condition,label):
    if not condition:raise RuntimeError("Synthetic staged runtime HTTP smoke failed: "+label)


def fingerprint(path):
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (path,Path(str(path)+"-wal"),Path(str(path)+"-journal"),Path(str(path)+"-shm"))
            if p.exists() and (p==path or p.stat().st_size)}


def fixture_env(root):
    # Never inherit provider credentials, ordinary DB paths, proxies, or user
    # configuration. All child paths and auth material are synthetic.
    return {"PATH":os.defpath,"HOME":str(root),"TMPDIR":str(root),"LANG":"C.UTF-8",
            "PYTHONDONTWRITEBYTECODE":"1","PYTHONUNBUFFERED":"1",
            "AGENT_DB_PATH":str(root/"queue3.db"),
            "MEMORY_DB_PATH":str(root/"ordinary-memory.db"),"MEMORY_LEGACY_JSON_PATH":str(root/"ordinary-legacy.json"),
            "SESSION_DB_PATH":str(root/"sessions.db"),"APP_API_TOKEN":"k01-staged-runtime-smoke-token",
            "K01_LOGIN_PASSWORD":PASSWORD,"APP_SESSION_SECRET":"k01-staged-runtime-synthetic-signing-key-only-1234567",
            "AI_PROVIDER":"openai_compatible","VOICE_PROVIDER":"disabled"}


SEED_CODE=r"""
from contextlib import closing
from datetime import datetime,timezone
import json,sqlite3,sys
from pathlib import Path
from agent.tasks import TaskStore
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies,stage_plan_ledger,stage_plan_runtime
from agent.plans import validate_plan_draft
from agent.plan_ledger import enqueue_staged_plan
from agent.backup import verify_agent_backup
from memory.sqlite_store import MemoryStore
from memory.recovery import export_bundle,verify_bundle

root=Path(sys.argv[1]);secret=sys.argv[2]
v0,v2,v3,v4,v5=[root/f"queue{v}.db" for v in (0,2,3,4,5)]
TaskStore(v0).schedule("clock.now",{},datetime(2020,1,1,tzinfo=timezone.utc))
stage_queue_controls(v0,v2);stage_queue_dependencies(v2,v3);stage_plan_ledger(v3,v4)
def step(name,tool,arguments,parents,due="2020-01-15T05:00:00Z"):
    return {"id":name,"tool":tool,"arguments":arguments,"due_at":due,"priority":1,"predecessor_ids":parents}
data={"format_version":1,"plan_id":"8d567b99-e7a1-4efb-848e-7dc5f2eec123",
      "steps":[step("time","clock.now",{},[]),step("count","memory.search_count",{"query":secret},["time"]),
               step("future","clock.now",{},["count"],"9999-01-01T00:00:00Z")]}
digest=validate_plan_draft(data)["intent_sha256"]
staged=enqueue_staged_plan(v4,data,expected_digest=digest,confirm=True)
report=stage_plan_runtime(v4,v5)
if (report["schema_version"]!=5 or report["runtime"]["activated_plan_count"]!=0
        or verify_agent_backup(v5)["plans"]["step_count"]!=3):
    raise RuntimeError("unexpected staged runtime fixture")
source=root/"source-memory.db";store=MemoryStore(source)
store.create_profile("other","Synthetic other")
store.add_item("sergio","fact",secret,"fixture")
store.add_item("other","fact",secret,"excluded")
store.add_item("sergio","fact",secret.replace("%","ordinary"),"excluded")
archived=store.add_item("sergio","fact",secret+" archived","excluded")
store.archive_item(archived,changed_by="sergio")
with closing(sqlite3.connect(source)) as db:
    if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0]!="delete":
        raise RuntimeError("expected standalone source")
copy=root/"memory-copy";exported=export_bundle(source,copy,None)
if verify_bundle(copy)!=exported:
    raise RuntimeError("memory copy verification failed")
print(json.dumps({"plan_id":data["plan_id"],"intent_sha256":digest,"task_ids":staged["task_ids"]}))
"""


def seed(root):
    result=subprocess.run([sys.executable,"-c",SEED_CODE,str(root),SECRET],env=fixture_env(root),
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
    require(result.returncode==0,"seed verified isolated copies")
    try:report=json.loads(result.stdout)
    except (ValueError,TypeError):raise RuntimeError("Invalid synthetic seed report") from None
    require(set(report)=={"plan_id","intent_sha256","task_ids"} and
            set(report["task_ids"])=={"time","count","future"} and
            len(set(report["task_ids"].values()))==3 and SECRET not in json.dumps(report),
            "exact synthetic seed metadata")
    return report


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return None


OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())


def http(port,path,expected,*,method="GET",body=None,cookie=None,no_store=True,timeout=8):
    require(type(port) is int and 1<=port<=65535 and path.startswith("/") and not path.startswith("//"),
            "loopback request only")
    headers={"Accept":"application/json"}
    encoded=None
    if body is not None:
        headers["Content-Type"]="application/json";encoded=json.dumps(body).encode("utf-8")
    if cookie:headers["Cookie"]=cookie
    request=urllib.request.Request(f"http://127.0.0.1:{port}{path}",data=encoded,method=method,headers=headers)
    try:response=OPENER.open(request,timeout=timeout)
    except urllib.error.HTTPError as error:response=error
    with response:
        require(response.status==expected,"HTTP "+path+" expected "+str(expected))
        if no_store:require(response.headers.get("Cache-Control")=="no-store","private response no-store")
        raw=response.read(256*1024+1)
        require(len(raw)<=256*1024,"bounded synthetic HTTP response")
        try:value=json.loads(raw)
        except (ValueError,TypeError):raise RuntimeError("Invalid synthetic HTTP JSON response") from None
        require(SECRET not in json.dumps(value),"no private synthetic query in response")
        return response.headers,value


@contextmanager
def server(root,mode,path,memory_copy=None):
    env=fixture_env(root)
    if mode is not None:env["AGENT_PLAN_RUNTIME_MODE"]=mode
    env["AGENT_PLAN_RUNTIME_PATH"]=str(path)
    if memory_copy is not None:env["AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH"]=str(memory_copy)
    # Pass a bound loopback socket directly to avoid choosing or probing any
    # external endpoint, or racing another process for an ephemeral port.
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1",0));listener.listen(32)
        port=listener.getsockname()[1];fd=listener.fileno()
        child=subprocess.Popen([sys.executable,"-m","uvicorn","backend.main:app","--fd",str(fd),
                                "--log-level","warning","--no-access-log"],pass_fds=(fd,),env=env,
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        # Only bootstrap health is retried; no mutation or action retry.
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            require(child.poll() is None,"isolated API remains running")
            try:
                _,health=http(port,"/health",200,no_store=False,timeout=min(2,max(.05,deadline-time.monotonic())))
            except (OSError,RuntimeError):
                time.sleep(min(.2,max(0,deadline-time.monotonic())));continue
            require(health.get("status")=="healthy" and health.get("ai_configured") is False,
                    "healthy API with no provider configured")
            break
        else:raise RuntimeError("Synthetic staged runtime API did not become healthy")
        yield port
    finally:
        if child.poll() is None:
            child.terminate()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill();child.wait(timeout=5)


def login(port):
    headers,result=http(port,"/auth/session",200,method="POST",body={"password":PASSWORD})
    require(result.get("status")=="authenticated","owner session authenticated")
    jar=SimpleCookie();jar.load(headers.get("Set-Cookie",""))
    require(len(jar)==1,"one private session cookie")
    morsel=next(iter(jar.values()))
    require(bool(morsel.value) and morsel["secure"] and morsel["httponly"] and
            morsel["samesite"].lower()=="strict","secure HTTP-only strict session cookie")
    return f"{morsel.key}={morsel.value}"


class Owner:
    def __init__(self,port,payload):
        self.port=port;self.payload=payload
        for path in (CAP,STATUS,ACT,RUN,REPORT):
            http(port,path,401,method="GET" if path==CAP else "POST",
                 body=None if path==CAP else payload)
        self.cookie=login(port)

    def get(self,path=CAP,code=200):
        return http(self.port,path,code,cookie=self.cookie)[1]

    def post(self,path,code=200,**changes):
        body=dict(self.payload)
        if path==ACT:body["confirm_activation"]=True
        if path==RUN:body["confirm_run_one"]=True
        body.update(changes)
        result=http(self.port,path,code,method="POST",body=body,cookie=self.cookie)[1]
        if code==200:
            if path==STATUS:
                require(set(result)=={"plan_id","activated_at","steps"} and result["plan_id"]==self.payload["plan_id"] and
                        all(set(x)=={"step_id","task_id","status","started_at","finished_at"} for x in result["steps"]),
                        "private status projection is exact metadata")
            elif path==REPORT:
                require(set(result)=={"plan_id","activated_at","events","counts"} and result["plan_id"]==self.payload["plan_id"] and
                        set(result["counts"])=={"tool_succeeded","tool_failed","interruption_resolved"} and
                        len(result["events"])<=8 and all(set(e)=={"event_id","step_id","task_id","status","outcome","started_at","finished_at","tool_attempt_finished"} for e in result["events"]),
                        "terminal report exact bounded metadata")
            elif path==ACT:
                require(set(result)=={"status","plan_id","activated_at"},"activation metadata only")
            else:
                require(set(result)=={"plan_id","events","executed","execution_bounded"} and
                        type(result["executed"]) is int and 0<=result["executed"]<=1 and result["execution_bounded"] is True and
                        all(set(e)=={"task_id","status"} for e in result["events"]),"one-step execution metadata only")
        return result

    def close(self):
        http(self.port,"/auth/session",200,method="DELETE",cookie=self.cookie)
        http(self.port,CAP,401,cookie=self.cookie)


def states(owner):
    return {x["step_id"]:x["status"] for x in owner.post(STATUS)["steps"]}


def verified_report(owner,mapping,expected):
    report=owner.post(REPORT)
    require(report["counts"]=={"tool_succeeded":len(expected),"tool_failed":0,"interruption_resolved":0},"completed counts only")
    require({e["step_id"] for e in report["events"]}==set(expected) and len(report["events"])==len(expected),"no future or unexecuted event")
    require(all(e["task_id"]==mapping[e["step_id"]] and e["event_id"]==e["task_id"]+":tool_succeeded" and
                e["outcome"]=="tool_succeeded" and e["status"]=="succeeded" and e["tool_attempt_finished"] is True
                for e in report["events"]),"stable exact tool completion IDs, no private result")
    require(report["events"]==sorted(report["events"],key=lambda e:(e["finished_at"],e["step_id"])),"durable event order")
    return report


def capabilities(mode,available,memory=False):
    enabled=mode in ("observe","confirmed")
    executable=available and mode=="confirmed"
    return {"mode":mode,"enabled":enabled,"available":available,"schema_version":5 if available else None,
            "execution_enabled":executable,"memory_count_available":memory,"max_run_ticks":1 if executable else 0}


def smoke():
    # An explicit local /tmp root, independent from any inherited TMPDIR.
    with tempfile.TemporaryDirectory(prefix="k01-runtime-http-smoke-",dir="/tmp") as temp:
        root=Path(temp);fixture=seed(root)
        payload={k:fixture[k] for k in ("plan_id","intent_sha256")};mapping=fixture["task_ids"]
        queue=root/"queue5.db";memory=root/"memory-copy"/"memory.sqlite3"
        unchanged=[root/f"queue{v}.db" for v in (0,2,3,4)]+[root/"source-memory.db",memory]
        originals={path:fingerprint(path) for path in unchanged};initial=fingerprint(queue)
        missing=root/"not-created.db"
        with server(root,None,missing,root/"not-created-memory.db") as port:
            owner=Owner(port,payload)
            require(owner.get()==capabilities("disabled",False),"default-off capability")
            for endpoint in (STATUS,ACT,RUN,REPORT):owner.post(endpoint,503)
            owner.close()
        require(not missing.exists() and not (root/"not-created-memory.db").exists() and
                not Path(str(missing)+".worker.lock").exists(),"default-off no implicit creation")
        with server(root,"observe",queue,memory) as port:
            owner=Owner(port,payload)
            require(owner.get()==capabilities("observe",True,True),"verified observe capability")
            require(states(owner)=={"time":"not_activated","count":"not_activated","future":"not_activated"},
                    "inactive staged step metadata")
            owner.post(STATUS,409,intent_sha256="0"*64)
            owner.post(REPORT,409,intent_sha256="0"*64)
            require(verified_report(owner,mapping,[])["activated_at"] is None,"unactivated report empty")
            owner.post(ACT,403);owner.post(RUN,403);owner.close()
        require(fingerprint(queue)==initial and not Path(str(queue)+".worker.lock").exists(),"observe no mutation")
        with server(root,"confirmed",queue) as port:
            owner=Owner(port,payload)
            require(owner.get()==capabilities("confirmed",True),"confirmed without memory copy")
            owner.post(RUN,409);owner.post(ACT,422,confirm_activation=False)
            owner.post(ACT,409,intent_sha256="0"*64)
            owner.post(ACT,422,arguments={"query":SECRET})
            http(port,RUN,422,method="POST",body={**payload,"confirm_activation":True},cookie=owner.cookie)
            require(fingerprint(queue)==initial and not Path(str(queue)+".worker.lock").exists(),
                    "wrong intent and missing confirmation do not touch runtime")
            require(owner.post(ACT)["status"]=="activated","explicit activation")
            activated=fingerprint(queue)
            require(owner.post(ACT)["status"]=="already_activated" and fingerprint(queue)==activated,"activation no duplicate")
            require(states(owner)=={"time":"queued","count":"queued","future":"queued"},"activation executes no step")
            require(verified_report(owner,mapping,[])["activated_at"] is not None,"activated queued plan report empty")
            owner.post(RUN,422,confirm_run_one=False)
            owner.post(RUN,409,intent_sha256="0"*64)
            require(fingerprint(queue)==activated,"wrong run confirmation unchanged")
            result=owner.post(RUN)
            require(result["events"]==[{"task_id":mapping["time"],"status":"succeeded"}] and result["executed"]==1,
                    "single eligible clock predecessor executes")
            after_clock=fingerprint(queue);clock_report=verified_report(owner,mapping,["time"])
            require(fingerprint(queue)==after_clock,"read-only clock report")
            owner.post(RUN,409)
            require(fingerprint(queue)==after_clock and states(owner)=={"time":"succeeded","count":"queued","future":"queued"},
                    "missing private memory copy refuses before claiming")
            owner.close()
        with server(root,"confirmed",queue,memory) as port:
            owner=Owner(port,payload)
            require(owner.get()==capabilities("confirmed",True,True),"verified offline memory capability")
            require(states(owner)=={"time":"succeeded","count":"queued","future":"queued"},"state persists across API restart")
            require(verified_report(owner,mapping,["time"])==clock_report,"clock report stable across restart")
            result=owner.post(RUN)
            require(result["events"]==[{"task_id":mapping["count"],"status":"succeeded"}] and result["executed"]==1,
                    "one memory count after successful prerequisite")
            finished=fingerprint(queue);terminal=verified_report(owner,mapping,["time","count"])
            require(fingerprint(queue)==finished,"terminal report read-only")
            require(owner.post(RUN)["executed"]==0 and states(owner)=={"time":"succeeded","count":"succeeded","future":"queued"},
                    "future task remains gated and terminal tasks not replayed")
            require(fingerprint(queue)==finished,"idle request no database mutation");owner.close()
        with server(root,"confirmed",queue,memory) as port:
            owner=Owner(port,payload)
            require(owner.post(RUN)["executed"]==0 and fingerprint(queue)==finished,"restart does not replay terminal tasks")
            require(verified_report(owner,mapping,["time","count"])==terminal and fingerprint(queue)==finished,"terminal report stable across restart")
            owner.close()
        with closing(sqlite3.connect(queue.as_uri()+"?mode=ro",uri=True)) as db:
            require(set(db.execute("SELECT task_id,status FROM agent_plan_execution"))==
                    {(mapping["time"],"succeeded"),(mapping["count"],"succeeded"),(mapping["future"],"queued")},
                    "exact actual execution states")
            result=json.loads(db.execute("SELECT result_json FROM agent_plan_execution WHERE task_id=?",(mapping["count"],)).fetchone()[0])
            require(result=={"count":1,"limit":100,"may_have_more":False},"literal owner-active offline count")
            require(db.execute("SELECT count(*) FROM agent_tasks_v5 WHERE id IN (SELECT task_id FROM agent_plan_steps) AND status='queued' AND paused=1").fetchone()[0]==3,
                    "original paused intent unchanged")
        require(all(fingerprint(path)==baseline for path,baseline in originals.items()),"all source and memory-copy fingerprints unchanged")
        require(not (root/"ordinary-memory.db").exists() and not (root/"ordinary-legacy.json").exists(),
                "ordinary live memory never created or opened")
    print(MARKER)
    print(REPORT_MARKER)


if __name__=="__main__":
    if sys.argv[1:]!=["--synthetic-only"]:raise SystemExit("Synthetic-only smoke required")
    smoke()
