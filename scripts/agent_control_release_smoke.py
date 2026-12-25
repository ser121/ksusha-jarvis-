"""Exact AGENT staged v2/v3 and MEMORY v4 release smoke over isolated loopback."""
import argparse
from datetime import datetime,timedelta,timezone
import hashlib
import json
import uuid

from scripts.agent_interrupted_fixture import TARGET_QUERY,PREDECESSOR_QUERY,INTERRUPTED_QUERY
from scripts.attachment_release_smoke import smoke_v4
from scripts.release_smoke import PASSWORD,authenticated_cookie,expect_json,require,wait_healthy

TASKS="/agent/tasks"
CAP="/agent/task-controls/capabilities"
BLOCKED_QUERY="release-agent-blocked-fixture"
CANCEL_QUERY="release-agent-cancelled-fixture"
ABSENT="00000000-0000-0000-0000-000000000000"
META={"id","tool","due_at","status","priority","paused","control_revision"}


def login(port):
    wait_healthy(port)  # Only read-only health may be retried.
    headers,_=expect_json(port,"/auth/session",200,method="POST",body={"password":PASSWORD})
    return authenticated_cookie(headers)


class Session:
    def __init__(self,port,cookie):
        self.port=port;self.cookie=cookie

    def read(self,path,code=200,**opts):
        headers,value=expect_json(self.port,path,code,cookie=self.cookie,**opts)
        require(headers.get("Cache-Control")=="no-store","private agent response no-store")
        return value

    def post(self,path,body=None,code=200):
        return self.read(path,code,method="POST",body=body)

    def caps(self,version):
        expect_json(self.port,CAP,401)
        value=self.read(CAP)
        require(value=={"control_enabled":version>=2,"control_migration_required":version==0,
                       "dependency_enabled":version==3,"dependency_migration_required":version!=3},
                "exact AGENT capability without migration")

    def tasks(self):
        rows=self.read(TASKS+"?limit=100")
        require(isinstance(rows,list) and len(rows)<100 and len({r["id"] for r in rows})==len(rows),"complete synthetic queue")
        return rows

    def fixture(self,query):
        rows=[r for r in self.tasks() if r["tool"]=="memory.search_count" and r["arguments"]=={"query":query}]
        require(len(rows)==1,"one exact synthetic fixture")
        return rows[0]

    def schedule(self,query,due):
        require(not any(r["arguments"]=={"query":query} for r in self.tasks()),"synthetic fixture not already seeded")
        row=self.post(TASKS,{"tool":"memory.search_count","arguments":{"query":query},"due_at":due.isoformat()})
        require(row["status"]=="queued" and row["tool"]=="memory.search_count" and str(uuid.UUID(row["id"]))==row["id"],"new synthetic task")
        return row["id"]

    def meta(self,ident,version):
        row=self.read(TASKS+"/"+ident+"/control")
        require(set(row)==META|({"dependencies","dependency_state"} if version==3 else set())
                and row["id"]==ident and row["tool"]=="memory.search_count"
                and type(row["priority"]) is int and type(row["paused"]) is bool and type(row["control_revision"]) is int,
                "exact task metadata excludes arguments/result")
        return row

    def control(self,ident,priority,paused,revision,code=200,confirm=True):
        return self.post(TASKS+"/"+ident+"/control",{"priority":priority,"paused":paused,
                         "expected_revision":revision,"confirm":confirm},code)

    def deps(self,ident,ids,revision,code=200,confirm=True):
        return self.post(TASKS+"/"+ident+"/dependencies",{"predecessor_ids":ids,
                         "expected_revision":revision,"confirm":confirm},code)

    def run(self,expected=None):
        task=self.post(TASKS+"/run-one")
        if expected is None:require(task=={"status":"idle"},"no eligible task, no implicit bypass")
        else:require(task["id"]==expected and task["status"]=="succeeded","explicit read-only task run in order")
        return task

    def close(self):
        self.read("/auth/session",method="DELETE")
        expect_json(self.port,CAP,401,cookie=self.cookie)


def refuse_legacy(port):
    session=Session(port,login(port))
    session.caps(0)
    before=session.tasks()
    require(bool(before),"legacy synthetic queue")
    ident=next(r["id"] for r in before if r["tool"]=="clock.now")
    session.read(TASKS+"/"+ident+"/control",503)
    session.read(TASKS+"/"+ident+"/dependency-candidates",503)
    session.control(ident,1,True,0,503)
    session.deps(ident,[],0,503)
    require(session.tasks()==before,"legacy controls refused without mutation")
    session.close()
    print("K-01 AGENT v0 control/dependency fail-closed: OK")


def smoke_v2(session,phase):
    session.caps(2)
    if phase=="before":
        now=datetime.now(timezone.utc)
        target=session.schedule(TARGET_QUERY,now-timedelta(minutes=2))
        pred=session.schedule(PREDECESSOR_QUERY,now-timedelta(minutes=1))
        expect_json(session.port,TASKS+"/"+target+"/control",401)
        expect_json(session.port,TASKS+"/"+target+"/control",401,method="POST",
                    body={"priority":2,"paused":True,"expected_revision":0,"confirm":True})
        session.control(target,2,True,0,422,False)
        session.control(target,2,False,0)
        session.control(target,2,True,0,409)
        session.control(target,2,True,1)
        session.control(pred,0,True,0)
        session.control(pred,0,True,1,409)
        session.deps(target,[pred],2,503)
        session.read(TASKS+"/"+target+"/dependency-candidates",503)
        session.run()  # Both due tasks are paused.
    t=session.fixture(TARGET_QUERY);p=session.fixture(PREDECESSOR_QUERY)
    before,pre=session.meta(t["id"],2),session.meta(p["id"],2)
    require((before["priority"],before["paused"],before["status"],before["control_revision"])==(2,True,"queued",2) and
            (pre["priority"],pre["paused"],pre["status"],pre["control_revision"])==(0,True,"queued",1),
            "v2 exact priority and pause persistence")
    session.deps(t["id"],[p["id"]],2,503)
    session.read(TASKS+"/"+t["id"]+"/dependency-candidates",503)
    return [before,pre]


def smoke_v3(session,phase):
    session.caps(3)
    t=session.fixture(TARGET_QUERY)["id"];p=session.fixture(PREDECESSOR_QUERY)["id"]
    interrupted=session.fixture(INTERRUPTED_QUERY)
    failure=interrupted["id"]
    if phase=="before":
        require(session.meta(t,3)["paused"] and session.meta(p,3)["paused"],"staged v2 fields persisted")
        require(interrupted["status"]=="running" and interrupted["started_at"],"synthetic interrupted claim before boot")
        resolve=TASKS+"/"+failure+"/resolve-interrupted"
        session.post(resolve,{"expected_started_at":interrupted["started_at"],"confirm_worker_stopped":False},422)
        session.post(resolve,{"expected_started_at":"2000-01-01T00:00:00.000000+00:00","confirm_worker_stopped":True},409)
        failed=session.post(resolve,{"expected_started_at":interrupted["started_at"],"confirm_worker_stopped":True})
        require(failed["status"]=="failed" and failed["error_code"]=="owner_marked_interrupted" and failed["result"] is None,
                "owner-confirmed interrupted fixture failed without retry")
        header,value=expect_json(session.port,TASKS+"/"+t+"/dependency-candidates",200,cookie=session.cookie)
        require(header.get("Cache-Control")=="no-store" and
             set(value)=={"task_id","control_revision","after","items","next_after"} and
             value["task_id"]==t and value["control_revision"]==2 and value["after"] is None and
             value["next_after"] is None and 1<=len(value["items"])<=20 and
             all(set(row)=={"id","tool","status","due_at"} and row["id"]!=t and row["tool"] in ("clock.now","memory.search_count") for row in value["items"]) and
             p in {row["id"] for row in value["items"]},"bounded candidate page scoped to paused target")
        session.read(TASKS+"/"+t+"/dependency-candidates?after=invalid",422)
        session.deps(t,[p],2,422,False)
        session.deps(t,[t],2,422)
        session.deps(t,[p,p],2,422)
        session.deps(t,[ABSENT],2,404)
        saved=session.deps(t,[p],2)
        require(saved["dependencies"]==[{"id":p,"status":"queued"}] and saved["dependency_state"]=="waiting" and
                saved["paused"] is True and saved["control_revision"]==3,"dependency CAS leaves target paused")
        session.deps(t,[p],2,409) # stale
        session.deps(p,[t],1,409) # cycle
        require(session.meta(p,3)["dependencies"]==[],"cycle rolls back")
        session.control(t,2,False,3)
        session.run() # dependency still paused, target cannot run
        session.control(p,0,False,1)
        session.run(p)
        session.run(t)
        require(session.meta(t,3)["dependency_state"]=="ready","predecessor succeeded before target")
        session.run()
        # Independently confirm both failed and cancelled predecessor gates.
        now=datetime.now(timezone.utc)
        cancelled=session.schedule(CANCEL_QUERY,now-timedelta(seconds=30))
        require(session.read(TASKS+"/"+cancelled,method="DELETE")["status"]=="cancelled","cancel synthetic predecessor")
        blocked=session.schedule(BLOCKED_QUERY,now-timedelta(minutes=1))
        session.control(blocked,2,True,0)
        session.deps(blocked,[failure],1)
        session.control(blocked,2,False,2)
        require(session.meta(blocked,3)["dependency_state"]=="blocked","failed predecessor blocks")
        session.run()
        session.control(blocked,2,True,3)
        session.deps(blocked,[cancelled],4)
        session.control(blocked,2,False,5)
        require(session.meta(blocked,3)["dependency_state"]=="blocked","cancelled predecessor blocks")
        session.run()
        session.control(blocked,2,True,6)
        session.deps(blocked,[failure,cancelled],7)
        session.control(blocked,2,False,8)
        session.run()
    cancelled=session.fixture(CANCEL_QUERY)["id"];blocked=session.fixture(BLOCKED_QUERY)["id"]
    mt,mp,mf,mc,mb=[session.meta(ident,3) for ident in (t,p,failure,cancelled,blocked)]
    require(mt["status"]=="succeeded" and mt["priority"]==2 and mt["control_revision"]==4 and not mt["paused"] and
            mt["dependency_state"]=="ready" and mt["dependencies"]==[{"id":p,"status":"succeeded"}] and
            mp["status"]=="succeeded" and mp["control_revision"]==2 and mp["dependencies"]==[] and
            mf["status"]=="failed" and mc["status"]=="cancelled" and
            mb["status"]=="queued" and not mb["paused"] and mb["control_revision"]==9 and mb["priority"]==2 and
            mb["dependency_state"]=="blocked" and {r["id"]:r["status"] for r in mb["dependencies"]}=={failure:"failed",cancelled:"cancelled"},
            "exact v3 controls, terminal interruption and dependency gate persisted")
    require(session.fixture(INTERRUPTED_QUERY)["error_code"]=="owner_marked_interrupted","interruption persisted, no retry")
    return [mt,mp,mf,mc,mb]


def smoke_agent(port,version,phase,*,expected_memory=None):
    require(version in (2,3) and phase in ("before","after","restored"),"known staged mode")
    # Read-only memory regression on the same staged/restored queue; includes
    # actual bytes of active attachment and archived metadata, exact folders/links.
    memory_digest=smoke_v4(port,"after",include_agent=False)
    if expected_memory is not None:require(memory_digest==expected_memory,"original v4 memory-only digest invariant")
    session=Session(port,login(port))
    metadata=smoke_v2(session,phase) if version==2 else smoke_v3(session,phase)
    rows=sorted(session.tasks(),key=lambda row:row["id"])
    original_clock=[r for r in rows if r["tool"]=="clock.now" and r["arguments"]=={}]
    original_count=[r for r in rows if r["tool"]=="memory.search_count" and r["arguments"]=={"query":"фикстура"}]
    original_reminder=[r for r in rows if r["tool"]=="reminder.local" and r["arguments"]=={"text":"Синтетическое напоминание"}]
    require(len(original_clock)==len(original_count)==len(original_reminder)==1 and
            original_clock[0]["status"]==original_count[0]["status"]=="succeeded" and
            original_count[0]["result"]["count"]==1 and original_reminder[0]["status"]=="queued",
            "legacy clock, memory result and future reminder preserved")
    digest=hashlib.sha256(json.dumps({"memory_v4":memory_digest,"metadata":metadata,"queue":rows},
                                     sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    session.close()
    print(f"K-01 AGENT v{version} exact fixture digest: {digest}")
    print(f"K-01 AGENT v{version} controls/dependency loopback smoke ({phase}): OK")
    return digest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,required=True)
    parser.add_argument("--version",type=int,choices=(0,2,3),required=True)
    parser.add_argument("--phase",choices=("before","after","restored"))
    args=parser.parse_args()
    if args.version==0:
        if args.phase is not None:parser.error("Legacy check has no phase")
        refuse_legacy(args.port)
    else:
        if not args.phase:parser.error("Staged check requires a phase")
        smoke_agent(args.port,args.version,args.phase)


if __name__=="__main__":
    main()
