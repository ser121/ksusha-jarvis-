"""Explicit staged v5 local plan execution; original v4 intent stays read-only."""
import argparse
from contextlib import closing,contextmanager
from datetime import datetime,timedelta
import json
import os
import sqlite3

from agent.dependency_graph import canonical_id,read_graph
from agent.plan_ledger import (PLAN_TABLE,MAP_TABLE,MAX_PLANS,DIGEST,_canonical_json,_canonical_time,
    _bounded,_plan_schema_definitions,_verify_immutable_plan_rows,verify_plan_ledger)
from agent.plans import MAX_PLAN_STEPS
from agent.queue_schema import (PLAN_RUNTIME_VERSION as VERSION,PLAN_RUNTIME_TASK_TABLE as TASK,
    PLAN_RUNTIME_DEPENDENCY_TABLE as EDGE,PLAN_TASK_TABLE,PLAN_DEPENDENCY_TABLE,_normalize,_objects)
from agent.tasks import due_text,INTERRUPTED_MIN_AGE,INTERRUPTED_CODE
from agent.tools import ToolRegistry

ACT="agent_plan_activations"
RUN="agent_plan_execution"
CREATE_ACT="""CREATE TABLE agent_plan_activations (
    plan_id TEXT PRIMARY KEY NOT NULL REFERENCES agent_plan_intents(plan_id) ON DELETE RESTRICT,
    intent_sha256 TEXT NOT NULL CHECK(typeof(intent_sha256)='text' AND length(intent_sha256)=64),
    activated_at TEXT NOT NULL CHECK(typeof(activated_at)='text' AND length(activated_at)<=64)
) WITHOUT ROWID"""
CREATE_RUN="""CREATE TABLE agent_plan_execution (
    task_id TEXT PRIMARY KEY NOT NULL REFERENCES agent_plan_steps(task_id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed')),
    started_at TEXT,finished_at TEXT,result_json TEXT,error_code TEXT
) WITHOUT ROWID"""
# Original intent snapshot including unrelated earlier tasks is read-only.
TRIGGERS={f"{table}_runtime_no_{verb}":
          f"CREATE TRIGGER {table}_runtime_no_{verb} BEFORE {verb.upper()} ON {table} "
          "BEGIN SELECT RAISE(ABORT,'immutable runtime intent copy'); END"
          for table in (TASK,EDGE,PLAN_TABLE,MAP_TABLE) for verb in ("insert","update","delete")}
TRIGGERS.update({
    "agent_plan_activations_no_update":"CREATE TRIGGER agent_plan_activations_no_update BEFORE UPDATE ON agent_plan_activations BEGIN SELECT RAISE(ABORT,'immutable activation'); END",
    "agent_plan_activations_no_delete":"CREATE TRIGGER agent_plan_activations_no_delete BEFORE DELETE ON agent_plan_activations BEGIN SELECT RAISE(ABORT,'immutable activation'); END",
    "agent_plan_activations_no_replace":"""CREATE TRIGGER agent_plan_activations_no_replace BEFORE INSERT ON agent_plan_activations
      WHEN EXISTS(SELECT 1 FROM agent_plan_activations WHERE plan_id=NEW.plan_id) BEGIN SELECT RAISE(ABORT,'immutable activation'); END""",
    "agent_plan_execution_no_delete":"CREATE TRIGGER agent_plan_execution_no_delete BEFORE DELETE ON agent_plan_execution BEGIN SELECT RAISE(ABORT,'immutable execution identity'); END",
    "agent_plan_execution_no_replace":"""CREATE TRIGGER agent_plan_execution_no_replace BEFORE INSERT ON agent_plan_execution
      WHEN EXISTS(SELECT 1 FROM agent_plan_execution WHERE task_id=NEW.task_id) BEGIN SELECT RAISE(ABORT,'immutable execution identity'); END""",
    "agent_plan_execution_transition":"""CREATE TRIGGER agent_plan_execution_transition BEFORE UPDATE ON agent_plan_execution
      WHEN NEW.task_id<>OLD.task_id OR NOT ((OLD.status='queued' AND NEW.status='running') OR
        (OLD.status='running' AND NEW.status IN ('succeeded','failed') AND NEW.started_at=OLD.started_at))
      BEGIN SELECT RAISE(ABORT,'invalid execution transition'); END""",
})


class RuntimeConflict(ValueError):
    """Fixed safe runtime refusal."""


def runtime_schema_version(db):
    definitions=_plan_schema_definitions(TASK,EDGE)
    definitions.update({("table",ACT):CREATE_ACT,("table",RUN):CREATE_RUN,
                        **{("trigger",key):sql for key,sql in TRIGGERS.items()}})
    objects=_objects(db)
    if (db.execute("PRAGMA user_version").fetchone()[0]!=VERSION or set(objects)!=set(definitions)
            or any(_normalize(objects[key][1])!=_normalize(sql) for key,sql in definitions.items())):
        raise RuntimeConflict("Invalid staged AGENT plan runtime schema")
    return VERSION


def install_plan_runtime(db):
    verify_plan_ledger(db) # v4 must still be fully paused and intact
    db.execute(f"ALTER TABLE {PLAN_TASK_TABLE} RENAME TO {TASK}")
    db.execute(f"ALTER TABLE {PLAN_DEPENDENCY_TABLE} RENAME TO {EDGE}")
    db.execute(CREATE_ACT);db.execute(CREATE_RUN)
    for sql in TRIGGERS.values():db.execute(sql)
    db.execute(f"PRAGMA user_version={VERSION}")
    runtime_schema_version(db)


def _valid_result(tool,result):
    if type(result) is not dict:return False
    if tool=="clock.now":
        try:
            return (set(result)=={"utc"} and type(result["utc"]) is str and len(result["utc"])<=64
                    and datetime.fromisoformat(result["utc"]).utcoffset()==timedelta(0))
        except (ValueError,TypeError,OverflowError):return False
    return (tool=="memory.search_count" and set(result)=={"count","limit","may_have_more"}
            and type(result["count"]) is int and 0<=result["count"]<=100
            and type(result["limit"]) is int and result["limit"]==100
            and type(result["may_have_more"]) is bool and result["may_have_more"]==(result["count"]==100))


def verify_plan_runtime(db):
    """Validate original immutable intent plus exact activation/execution journal."""
    runtime_schema_version(db)
    graph,deps=read_graph(db,plan_runtime=True)
    plans,deps=_verify_immutable_plan_rows(db,graph,deps,TASK)
    activations=db.execute(f"""SELECT {_bounded('plan_id',36)},{_bounded('intent_sha256',64)},
        {_bounded('activated_at',64)} FROM {ACT} LIMIT ?""",(MAX_PLANS+1,)).fetchall()
    if len(activations)>MAX_PLANS:raise RuntimeConflict("AGENT activation limit exceeded")
    active={}
    for pid,digest,stamp in activations:
        original=db.execute(f"SELECT intent_sha256,created_at FROM {PLAN_TABLE} WHERE plan_id=?",(pid,)).fetchone()
        if (not canonical_id(pid) or pid in active or original is None or digest!=original[0]
                or not _canonical_time(stamp) or stamp<original[1]):
            raise RuntimeConflict("Invalid AGENT activation identity")
        active[pid]=stamp
    expected={row[0]:(row[1],row[2],row[3]) for row in db.execute(f"""SELECT m.task_id,m.plan_id,
        t.tool,t.due_at FROM {MAP_TABLE} m JOIN {TASK} t ON t.id=m.task_id
        JOIN {ACT} a ON a.plan_id=m.plan_id""")}
    rows=db.execute(f"""SELECT {_bounded('task_id',36)},{_bounded('status',16)},
        {_bounded('started_at',64)},{_bounded('finished_at',64)},{_bounded('result_json',4096)},
        {_bounded('error_code',80)},started_at IS NULL,finished_at IS NULL,result_json IS NULL,error_code IS NULL
        FROM {RUN} LIMIT ?""",(MAX_PLANS*MAX_PLAN_STEPS+1,)).fetchall()
    if len(rows)>MAX_PLANS*MAX_PLAN_STEPS:raise RuntimeConflict("AGENT execution limit exceeded")
    counts=dict.fromkeys(("queued","running","succeeded","failed"),0);states={};times={}
    for tid,state,started,finished,result,error,snull,fnull,rnull,enull in rows:
        if tid not in expected or tid in states or state not in counts:raise RuntimeConflict("Invalid AGENT execution identity")
        pid,tool,due=expected[tid];earliest=max(active[pid],due)
        if state=="queued":valid=all((snull,fnull,rnull,enull))
        elif state=="running":valid=_canonical_time(started) and started>=earliest and all((fnull,rnull,enull))
        else:
            valid=_canonical_time(started) and started>=earliest and _canonical_time(finished) and finished>=started
            if state=="failed":valid=valid and rnull and error in ("tool_failed",INTERRUPTED_CODE)
            else:
                try:value=json.loads(result) if type(result) is str else None
                except (ValueError,TypeError,RecursionError):value=None
                valid=valid and enull and _valid_result(tool,value) and _canonical_json(value)==result
        if not valid:raise RuntimeConflict("Invalid AGENT execution lifecycle")
        states[tid]=state;times[tid]=(started,finished);counts[state]+=1
    if set(states)!=set(expected):raise RuntimeConflict("Incomplete AGENT execution mapping")
    for tid,state in states.items():
        if state!="queued":
            if any(states.get(parent["id"])!="succeeded" or times[parent["id"]][1]>times[tid][0]
                   for parent in graph.get(tid,[])):
                raise RuntimeConflict("AGENT execution predecessor not satisfied")
    return plans,deps,{"activated_plan_count":len(active),"execution_counts":counts}


def _protected(extra):
    from backend.config import AGENT_DB_PATH,MEMORY_DB_PATH,MEMORY_LEGACY_JSON_PATH,SESSION_DB_PATH
    budget=os.getenv("AI_REMOTE_DURABLE_BUDGET_PATH")
    return (*extra,AGENT_DB_PATH,MEMORY_DB_PATH,MEMORY_LEGACY_JSON_PATH,SESSION_DB_PATH,
            *((budget,) if budget else ()))


def _standalone(path,version=VERSION,protected=()):
    from agent.local_service import canonical_queue,_companions,_validate_sidecars,_check_path,_private_regular,_identity
    queue,identity=canonical_queue(path)
    _companions(queue,protected);_validate_sidecars(queue)
    fd=os.open(queue,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    try:
        info=os.fstat(fd);header=os.read(fd,100)
        if (not _private_regular(info) or _identity(info)!=identity or len(header)!=100
                or header[:16]!=b"SQLite format 3\x00" or header[18:20]!=b"\x01\x01"
                or (version is not None and int.from_bytes(header[60:64],"big")!=version)):
            raise RuntimeConflict("Existing standalone staged database required")
    finally:os.close(fd)
    _check_path(queue,identity)
    return queue,identity


@contextmanager
def _transaction(queue,identity,*,write=True):
    from agent.local_service import _check_path,_validate_sidecars
    _check_path(queue,identity);_validate_sidecars(queue)
    try:
        with closing(sqlite3.connect(queue.as_uri()+("?mode=rw" if write else "?mode=ro"),uri=True,timeout=5)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            if not write:db.execute("PRAGMA query_only=ON")
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                _check_path(queue,identity);verify_plan_runtime(db)
                yield db
                if write:verify_plan_runtime(db)
                _check_path(queue,identity)
    except sqlite3.Error:
        raise RuntimeConflict("AGENT staged runtime transaction unavailable") from None


def _exact(db,pid,digest,activated=False):
    if not canonical_id(pid) or type(digest) is not str or DIGEST.fullmatch(digest) is None:
        raise RuntimeConflict("Exact plan identity required")
    row=db.execute(f"SELECT intent_sha256,created_at FROM {PLAN_TABLE} WHERE plan_id=?",(pid,)).fetchone()
    if row is None or row[0]!=digest:raise RuntimeConflict("Plan intent does not match confirmation")
    act=db.execute(f"SELECT activated_at FROM {ACT} WHERE plan_id=?",(pid,)).fetchone()
    if activated and act is None:raise RuntimeConflict("Explicit plan activation required")
    return row[1],act[0] if act else None


def activate_plan(path,pid,digest,*,confirm=False,protected=(),now=None):
    if confirm is not True:raise RuntimeConflict("Explicit plan activation confirmation required")
    queue,identity=_standalone(path,protected=_protected(protected));stamp=due_text(now)
    with _transaction(queue,identity) as db:
        created,active=_exact(db,pid,digest)
        if active is not None:return {"status":"already_activated","plan_id":pid,"activated_at":active}
        if stamp<created:raise RuntimeConflict("Activation time predates intent")
        db.execute(f"INSERT INTO {ACT}(plan_id,intent_sha256,activated_at) VALUES(?,?,?)",(pid,digest,stamp))
        db.execute(f"INSERT INTO {RUN}(task_id,status) SELECT task_id,'queued' FROM {MAP_TABLE} WHERE plan_id=?",(pid,))
    return {"status":"activated","plan_id":pid,"activated_at":stamp}


def inspect_plan(path,pid,digest,*,protected=()):
    queue,identity=_standalone(path,protected=_protected(protected))
    with _transaction(queue,identity,write=False) as db:
        _,active=_exact(db,pid,digest)
        rows=db.execute(f"""SELECT m.step_id,m.task_id,r.status,r.started_at,r.finished_at
            FROM {MAP_TABLE} m LEFT JOIN {RUN} r ON r.task_id=m.task_id WHERE m.plan_id=? ORDER BY m.step_id""",(pid,)).fetchall()
        return {"plan_id":pid,"activated_at":active,"steps":[{"step_id":s,"task_id":t,
            "status":state or "not_activated","started_at":start,"finished_at":finish} for s,t,state,start,finish in rows]}


def plan_terminal_report(path,pid,digest,*,protected=()):
    """Bounded observed terminal events for one exact staged plan, never delivery.

    Unactivated, queued and running rows are omitted. An owner-resolved
    interrupted claim is explicitly distinct from a finished tool attempt.
    The existing read-only runtime validator checks the complete journal;
    this projection selects only safe metadata and fixed outcome enums.
    """
    queue,identity=_standalone(path,protected=_protected(protected))
    with _transaction(queue,identity,write=False) as db:
        _,active=_exact(db,pid,digest)
        rows=db.execute(f"""SELECT m.step_id,m.task_id,r.status,r.started_at,r.finished_at,
            CASE WHEN r.status='succeeded' AND r.error_code IS NULL THEN 'tool_succeeded'
                 WHEN r.status='failed' AND r.error_code='tool_failed' THEN 'tool_failed'
                 WHEN r.status='failed' AND r.error_code=? THEN 'interruption_resolved'
            END AS outcome
            FROM {MAP_TABLE} m JOIN {RUN} r ON r.task_id=m.task_id
            WHERE m.plan_id=? AND r.status IN ('succeeded','failed')
            ORDER BY r.finished_at ASC,m.step_id ASC LIMIT ?""",
            (INTERRUPTED_CODE,pid,MAX_PLAN_STEPS+1)).fetchall()
        if len(rows)>MAX_PLAN_STEPS:
            raise RuntimeConflict("Staged plan terminal report exceeds bound")
        counts=dict.fromkeys(("tool_succeeded","tool_failed","interruption_resolved"),0)
        events=[]
        for sid,tid,status,started,finished,outcome in rows:
            if (outcome not in counts or status!=("succeeded" if outcome=="tool_succeeded" else "failed")
                    or not canonical_id(tid) or not _canonical_time(started) or not _canonical_time(finished)
                    or active is None or started<active or finished<started):
                raise RuntimeConflict("Invalid staged plan terminal event")
            counts[outcome]+=1
            events.append({"event_id":f"{tid}:{outcome}","step_id":sid,"task_id":tid,
                           "status":status,"outcome":outcome,"started_at":started,"finished_at":finished,
                           "tool_attempt_finished":outcome!="interruption_resolved"})
        return {"plan_id":pid,"activated_at":active,"events":events,"counts":counts}


def _claim(queue,identity,pid,digest,registry,stamp):
    with _transaction(queue,identity) as db:
        _,active=_exact(db,pid,digest,activated=True)
        if stamp<active:raise RuntimeConflict("Runtime time predates activation")
        row=db.execute(f"""SELECT m.task_id,t.tool,t.arguments_json FROM {MAP_TABLE} m
            JOIN {RUN} r ON r.task_id=m.task_id JOIN {TASK} t ON t.id=m.task_id
            WHERE m.plan_id=? AND r.status='queued' AND t.due_at<=?
            AND NOT EXISTS(SELECT 1 FROM {EDGE} d LEFT JOIN {RUN} p ON p.task_id=d.predecessor_id
                           WHERE d.task_id=m.task_id AND (p.status IS NULL OR p.status<>'succeeded' OR p.finished_at>?))
            ORDER BY t.priority DESC,t.due_at,m.step_id LIMIT 1""",(pid,stamp,stamp)).fetchone()
        if row is None:return None
        tid,tool,raw=row
        if tool=="memory.search_count" and registry._search_count is None:
            raise RuntimeConflict("Explicit local memory count source required")
        if db.execute(f"UPDATE {RUN} SET status='running',started_at=? WHERE task_id=? AND status='queued'",(stamp,tid)).rowcount!=1:
            raise RuntimeConflict("AGENT claim conflict")
        return tid,tool,json.loads(raw)


def run_plan(path,pid,digest,registry,*,confirm=False,max_ticks=1,protected=(),now=None):
    """Bounded explicit local run. BaseException/process death leaves a running claim."""
    if confirm is not True or type(registry) is not ToolRegistry or type(max_ticks) is not int or not 1<=max_ticks<=MAX_PLAN_STEPS:
        raise RuntimeConflict("Explicit bounded local run required")
    from agent.local_service import automatic_worker_lock,_check_path
    protected=_protected(protected);queue,identity=_standalone(path,protected=protected)
    with _transaction(queue,identity,write=False) as db:_exact(db,pid,digest,activated=True)
    events=[]
    with automatic_worker_lock(queue,protected) as (lock,lock_identity,status):
        if os.path.lexists(status):raise RuntimeConflict("Unexpected runtime status companion")
        for _ in range(max_ticks):
            _check_path(lock,lock_identity);stamp=due_text(now)
            claim=_claim(queue,identity,pid,digest,registry,stamp)
            if claim is None:break
            tid,tool,args=claim
            try:
                result=registry.execute(tool,args)
                if not _valid_result(tool,result):raise ValueError("Invalid tool result")
                state,payload,error="succeeded",_canonical_json(result),None
            except Exception:
                state,payload,error="failed",None,"tool_failed"
            finish=due_text(now);_check_path(lock,lock_identity)
            with _transaction(queue,identity) as db:
                if finish<stamp:raise RuntimeConflict("Runtime clock moved backwards; claim preserved")
                if db.execute(f"""UPDATE {RUN} SET status=?,finished_at=?,result_json=?,error_code=?
                    WHERE task_id=? AND status='running' AND started_at=?""",(state,finish,payload,error,tid,stamp)).rowcount!=1:
                    raise RuntimeConflict("AGENT result conflict")
            events.append({"task_id":tid,"status":state})
    return {"plan_id":pid,"events":events,"executed":len(events),"execution_bounded":True}


def resolve_interrupted(path,pid,digest,tid,started_at,*,confirm_worker_stopped=False,protected=(),now=None):
    if confirm_worker_stopped is not True or not canonical_id(tid) or not _canonical_time(started_at):
        raise RuntimeConflict("Exact interrupted claim and stopped worker confirmation required")
    stamp=due_text(now)
    if datetime.fromisoformat(stamp)-datetime.fromisoformat(started_at)<INTERRUPTED_MIN_AGE:
        raise RuntimeConflict("Interrupted claim is too recent")
    from agent.local_service import automatic_worker_lock,_check_path
    protected=_protected(protected);queue,identity=_standalone(path,protected=protected)
    with _transaction(queue,identity,write=False) as db:_exact(db,pid,digest,activated=True)
    with automatic_worker_lock(queue,protected) as (lock,lock_identity,status):
        if os.path.lexists(status):raise RuntimeConflict("Unexpected runtime status companion")
        _check_path(lock,lock_identity)
        with _transaction(queue,identity) as db:
            _exact(db,pid,digest,activated=True)
            if db.execute(f"""UPDATE {RUN} SET status='failed',finished_at=?,error_code=?
                WHERE task_id=? AND status='running' AND started_at=? AND task_id IN
                (SELECT task_id FROM {MAP_TABLE} WHERE plan_id=?)""",(stamp,INTERRUPTED_CODE,tid,started_at,pid)).rowcount!=1:
                raise RuntimeConflict("Interrupted claim does not match")
    return {"task_id":tid,"status":"failed","retry_scheduled":False}


def offline_memory_registry(memory_copy,queue_path):
    """Explicit verified local memory snapshot, read-only owner count, no live-store access."""
    import time
    from agent.local_service import _check_path
    from memory.sqlite_store import MemoryStore
    protected=_protected((queue_path,))
    memory,identity=_standalone(memory_copy,version=None,protected=protected)
    MemoryStore.verify_backup(memory);_check_path(memory,identity)
    def search_count(query):
        terms=list(dict.fromkeys(term.casefold() for term in query.split() if term.strip()))
        if len(terms)>24:raise RuntimeConflict("Memory count query too broad")
        if not terms:return 0
        _check_path(memory,identity)
        with closing(sqlite3.connect(memory.as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
            db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
            deadline=time.monotonic()+2;steps=0
            def progress():
                nonlocal steps
                steps+=1000
                return int(steps>=2_000_000 or time.monotonic()>=deadline)
            db.set_progress_handler(progress,1000)
            # Refuse oversized owner rows rather than silently truncate count.
            if db.execute("""SELECT 1 FROM memory_items WHERE profile_id='sergio' AND status='active'
             AND (length(CAST(coalesce(item_key,'') AS BLOB))+length(CAST(title AS BLOB))+
                  length(CAST(content_json AS BLOB)))>65536 LIMIT 1""").fetchone():
                raise RuntimeConflict("Offline memory count exceeds supported row size")
            db.create_function("k01_casefold",1,lambda value:value.casefold() if type(value) is str else "",deterministic=True)
            params=[];condition=[]
            for term in terms:
                pattern="%"+term.replace("!","!!").replace("%","!%").replace("_","!_")+"%"
                condition.append("(k01_casefold(coalesce(item_key,'')) LIKE ? ESCAPE '!' OR k01_casefold(title) LIKE ? ESCAPE '!' OR k01_casefold(content_json) LIKE ? ESCAPE '!')")
                params.extend((pattern,)*3)
            count=db.execute("SELECT count(*) FROM (SELECT 1 FROM memory_items WHERE profile_id='sergio' AND status='active' AND "+
                " AND ".join(condition)+" LIMIT 100)",params).fetchone()[0]
        _check_path(memory,identity)
        return count
    return ToolRegistry(search_count)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue",required=True)
    parser.add_argument("--plan-id",required=True)
    parser.add_argument("--intent-sha256",required=True)
    actions=parser.add_subparsers(dest="action",required=True)
    actions.add_parser("inspect")
    activate=actions.add_parser("activate");activate.add_argument("--confirm-activation",action="store_true")
    run=actions.add_parser("run");run.add_argument("--confirm-local-run",action="store_true")
    run.add_argument("--max-ticks",type=int,default=1);run.add_argument("--memory-copy")
    recover=actions.add_parser("resolve-interrupted")
    recover.add_argument("--task-id",required=True);recover.add_argument("--started-at",required=True)
    recover.add_argument("--confirm-worker-stopped",action="store_true")
    args=parser.parse_args();common=(args.queue,args.plan_id,args.intent_sha256)
    try:
        if args.action=="inspect":report=inspect_plan(*common)
        elif args.action=="activate":report=activate_plan(*common,confirm=args.confirm_activation)
        elif args.action=="run":
            if not args.confirm_local_run:raise RuntimeConflict("Explicit run confirmation required")
            registry=offline_memory_registry(args.memory_copy,args.queue) if args.memory_copy else ToolRegistry()
            report=run_plan(*common,registry,confirm=True,max_ticks=args.max_ticks,
                            protected=(args.memory_copy,) if args.memory_copy else ())
        else:report=resolve_interrupted(*common,args.task_id,args.started_at,confirm_worker_stopped=args.confirm_worker_stopped)
    except (OSError,ValueError,TypeError,sqlite3.Error,RecursionError):
        parser.exit(1,"AGENT staged runtime operation refused; no automatic retry.\n")
    print(json.dumps(report,sort_keys=True))


if __name__=="__main__":
    main()
