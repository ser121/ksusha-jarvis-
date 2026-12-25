"""Explicit offline AGENT v4 staged plan ledger; no runtime worker or HTTP enqueue."""
import argparse
from contextlib import closing
import json
import os
import re
import sqlite3
import sys
import uuid

from agent.dependency_graph import canonical_id, read_graph, MAX_EDGES
from agent.plans import MAX_PLAN_BYTES, MAX_PLAN_STEPS, parse_plan_draft, validate_plan_draft
from agent.queue_schema import (PLAN_VERSION, PLAN_TASK_TABLE, PLAN_DEPENDENCY_TABLE,
    DEPENDENCY_VERSION, DEPENDENCY_TASK_TABLE, DEPENDENCY_TABLE, LEGACY_TABLE,
    CONTROL_TABLE, CONTROL_DEFINITIONS, CREATE_LEGACY, CREATE_DUE_INDEX, CREATE_CONTROL_INDEX,
    CREATE_COMPAT_VIEW, CREATE_DEPENDENCIES, CREATE_DEPENDENCY_INDEX, schema_version, _normalize, _objects)
from agent.tasks import due_text

PLAN_TABLE="agent_plan_intents"
MAP_TABLE="agent_plan_steps"
MAX_PLANS=128
DIGEST=re.compile(r"[0-9a-f]{64}",re.ASCII)
CREATE_PLAN="""CREATE TABLE agent_plan_intents (
    plan_id TEXT PRIMARY KEY NOT NULL CHECK(typeof(plan_id)='text' AND length(plan_id)=36),
    intent_sha256 TEXT NOT NULL CHECK(typeof(intent_sha256)='text' AND length(intent_sha256)=64),
    intent_json TEXT NOT NULL CHECK(typeof(intent_json)='text' AND length(CAST(intent_json AS BLOB))<=24576),
    created_at TEXT NOT NULL CHECK(typeof(created_at)='text' AND length(created_at)<=64)
) WITHOUT ROWID"""
CREATE_MAP="""CREATE TABLE agent_plan_steps (
    plan_id TEXT NOT NULL REFERENCES agent_plan_intents(plan_id) ON DELETE RESTRICT,
    step_id TEXT NOT NULL CHECK(typeof(step_id)='text' AND length(step_id) BETWEEN 1 AND 32),
    task_id TEXT NOT NULL UNIQUE REFERENCES agent_tasks_v4(id) ON DELETE RESTRICT,
    PRIMARY KEY(plan_id,step_id)
) WITHOUT ROWID"""
TRIGGERS={
    f"{table}_no_{verb}":f"CREATE TRIGGER {table}_no_{verb} BEFORE {verb.upper()} ON {table} "
                       "BEGIN SELECT RAISE(ABORT,'immutable plan ledger'); END"
    for table in (PLAN_TABLE,MAP_TABLE) for verb in ("update","delete")
}
# REPLACE can bypass DELETE triggers when recursive_triggers is off.
TRIGGERS.update({
    "agent_plan_intents_no_replace":"""CREATE TRIGGER agent_plan_intents_no_replace BEFORE INSERT ON agent_plan_intents
    WHEN EXISTS(SELECT 1 FROM agent_plan_intents WHERE plan_id=NEW.plan_id)
    BEGIN SELECT RAISE(ABORT,'immutable plan ledger'); END""",
    "agent_plan_steps_no_replace":"""CREATE TRIGGER agent_plan_steps_no_replace BEFORE INSERT ON agent_plan_steps
    WHEN EXISTS(SELECT 1 FROM agent_plan_steps WHERE (plan_id=NEW.plan_id AND step_id=NEW.step_id) OR task_id=NEW.task_id)
    BEGIN SELECT RAISE(ABORT,'immutable plan ledger'); END""",
})


class PlanLedgerConflict(ValueError):
    """Fixed diagnostics; never private plan content."""


def _canonical_json(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":"))


def _task_id(plan_id,step_id):
    return str(uuid.uuid5(uuid.UUID(plan_id),"k01-plan-step-v1:"+step_id))


def _canonical_time(value):
    try:
        return type(value) is str and len(value)<=64 and due_text(value)==value
    except (ValueError,TypeError,OverflowError):
        return False


def _plan_schema_definitions(task_table=PLAN_TASK_TABLE,edge_table=PLAN_DEPENDENCY_TABLE):
    table_sql=CREATE_LEGACY.replace(LEGACY_TABLE,task_table,1).rstrip()[:-1]+", "+", ".join(CONTROL_DEFINITIONS)+")"
    return {
        ("table",task_table):table_sql,
        ("table",edge_table):CREATE_DEPENDENCIES.replace(DEPENDENCY_TABLE,edge_table).replace(DEPENDENCY_TASK_TABLE,task_table),
        ("index","agent_tasks_due"):CREATE_DUE_INDEX.replace(" ON "+LEGACY_TABLE+"("," ON "+task_table+"("),
        ("index","agent_tasks_v2_ready"):CREATE_CONTROL_INDEX.replace(" ON "+CONTROL_TABLE+"("," ON "+task_table+"("),
        ("index","agent_dependencies_predecessor"):CREATE_DEPENDENCY_INDEX.replace(
            " ON "+DEPENDENCY_TABLE+"("," ON "+edge_table+"("),
        ("view",LEGACY_TABLE):CREATE_COMPAT_VIEW.replace(CONTROL_TABLE,task_table),
        ("table",PLAN_TABLE):CREATE_PLAN,("table",MAP_TABLE):CREATE_MAP.replace(PLAN_TASK_TABLE,task_table),
        **{("trigger",name):sql for name,sql in TRIGGERS.items()},
    }


def plan_schema_version(connection):
    if connection.execute("PRAGMA user_version").fetchone()[0]!=PLAN_VERSION:
        raise ValueError("Explicit AGENT plan staging required")
    definitions=_plan_schema_definitions()
    objects=_objects(connection)
    if set(objects)!=set(definitions) or any(_normalize(objects[key][1])!=_normalize(sql) for key,sql in definitions.items()):
        raise ValueError("Invalid AGENT plan ledger schema")
    return PLAN_VERSION

def install_plan_ledger(connection):
    if schema_version(connection)!=DEPENDENCY_VERSION:
        raise ValueError("Explicit v3 source required for plan staging")
    connection.execute(f"ALTER TABLE {DEPENDENCY_TASK_TABLE} RENAME TO {PLAN_TASK_TABLE}")
    connection.execute(f"ALTER TABLE {DEPENDENCY_TABLE} RENAME TO {PLAN_DEPENDENCY_TABLE}")
    connection.execute(CREATE_PLAN);connection.execute(CREATE_MAP)
    for sql in TRIGGERS.values():connection.execute(sql)
    connection.execute(f"PRAGMA user_version={PLAN_VERSION}")
    plan_schema_version(connection)


def _bounded(field,maximum):
    return f"CASE WHEN typeof({field})='text' AND length(CAST({field} AS BLOB))<={maximum} THEN {field} END"


def verify_plan_ledger(connection):
    """Validate immutable journal, exact mapping, paused staged rows and graph."""
    plan_schema_version(connection)
    graph,dependencies=read_graph(connection,plan_ledger=True)
    return _verify_immutable_plan_rows(connection,graph,dependencies,PLAN_TASK_TABLE)


def _verify_immutable_plan_rows(connection,graph,dependencies,task_table):
    # Both v4 and the distinct v5 intent copy must obey exact original paused rows.
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Invalid AGENT plan ledger foreign keys")
    plans=connection.execute(f"""SELECT {_bounded('plan_id',36)}, {_bounded('intent_sha256',64)},
        {_bounded('intent_json',MAX_PLAN_BYTES)}, {_bounded('created_at',64)}
        FROM {PLAN_TABLE} ORDER BY plan_id LIMIT ?""",(MAX_PLANS+1,)).fetchall()
    if len(plans)>MAX_PLANS:raise ValueError("AGENT staged plan limit exceeded")
    maps=connection.execute(f"""SELECT {_bounded('plan_id',36)}, {_bounded('step_id',32)}, {_bounded('task_id',36)}
        FROM {MAP_TABLE} ORDER BY plan_id,step_id LIMIT ?""",(MAX_PLANS*MAX_PLAN_STEPS+1,)).fetchall()
    if len(maps)>MAX_PLANS*MAX_PLAN_STEPS:raise ValueError("AGENT staged plan mapping limit exceeded")
    grouped={};mapped_ids=set()
    for pid,sid,tid in maps:
        if not canonical_id(pid) or type(sid) is not str or not canonical_id(tid) or tid in mapped_ids:
            raise ValueError("Invalid AGENT plan task mapping")
        mapped_ids.add(tid);bucket=grouped.setdefault(pid,{})
        if sid in bucket:raise ValueError("Invalid AGENT plan task mapping")
        bucket[sid]=tid
    seen=set()
    for pid,digest,raw,created in plans:
        if (not canonical_id(pid) or pid in seen or type(digest) is not str or DIGEST.fullmatch(digest) is None
                or type(raw) is not str or not _canonical_time(created)):
            raise ValueError("Invalid AGENT staged plan metadata")
        seen.add(pid)
        try:draft=parse_plan_draft(raw.encode("utf-8"))
        except (ValueError,TypeError,UnicodeError,RecursionError):
            raise ValueError("Invalid AGENT staged plan intent") from None
        intent=draft["draft"]
        if intent["plan_id"]!=pid or draft["intent_sha256"]!=digest or _canonical_json(intent)!=raw:
            raise ValueError("Invalid AGENT staged plan intent")
        expected_map={step["id"]:_task_id(pid,step["id"]) for step in intent["steps"]}
        if grouped.get(pid)!=expected_map:raise ValueError("Invalid AGENT plan task mapping")
        for step in intent["steps"]:
            tid=expected_map[step["id"]]
            row=connection.execute(f"""SELECT {_bounded('tool',80)}, {_bounded('arguments_json',4096)},
                {_bounded('due_at',64)}, {_bounded('status',16)}, {_bounded('created_at',64)},
                CASE WHEN typeof(priority)='integer' THEN priority END,
                CASE WHEN typeof(paused)='integer' THEN paused END,
                CASE WHEN typeof(control_revision)='integer' THEN control_revision END,
                started_at IS NULL,finished_at IS NULL,result_json IS NULL,error_code IS NULL
                FROM {task_table} WHERE id=?""",(tid,)).fetchone()
            expected=(step["tool"],_canonical_json(step["arguments"]),step["due_at"],"queued",created,
                      step["priority"],1,0,1,1,1,1)
            if row is None or tuple(row)!=expected:raise ValueError("Invalid AGENT staged task intent")
            if {edge["id"] for edge in graph.get(tid,[])}!={expected_map[parent] for parent in step["predecessor_ids"]}:
                raise ValueError("Invalid AGENT staged task dependencies")
    if set(grouped)!=seen:raise ValueError("Invalid AGENT plan task mapping")
    for target,parents in graph.items():
        if target not in mapped_ids and any(parent["id"] in mapped_ids for parent in parents):
            raise ValueError("Invalid AGENT cross-plan dependency")
    return {"plan_count":len(plans),"step_count":len(maps),"intent_format_version":1},dependencies


def enqueue_staged_plan(path, data, *, expected_digest, confirm=False, protected=()):
    """Atomic explicit enqueue into existing offline v4 copy, never a runner."""
    if confirm is not True or type(expected_digest) is not str or DIGEST.fullmatch(expected_digest) is None:
        raise PlanLedgerConflict("Explicit exact plan confirmation required")
    preview=validate_plan_draft(data)
    if preview["intent_sha256"]!=expected_digest:raise PlanLedgerConflict("Plan intent does not match confirmation")
    intent=preview["draft"];pid=intent["plan_id"];raw=_canonical_json(intent)
    mapping={step["id"]:_task_id(pid,step["id"]) for step in intent["steps"]}
    from backend.config import AGENT_DB_PATH, MEMORY_DB_PATH, MEMORY_LEGACY_JSON_PATH, SESSION_DB_PATH
    from agent.local_service import (canonical_queue,_companions,_validate_sidecars,_check_path,_private_regular,_identity)
    budget=os.getenv("AI_REMOTE_DURABLE_BUDGET_PATH")
    protected=(*protected,AGENT_DB_PATH,MEMORY_DB_PATH,MEMORY_LEGACY_JSON_PATH,SESSION_DB_PATH,
               *((budget,) if budget else ()))
    queue,identity=canonical_queue(path)
    lock,status=_companions(queue,protected)
    if os.path.lexists(lock) or os.path.lexists(status):
        raise PlanLedgerConflict("Worker companions are not allowed in offline staging")
    _validate_sidecars(queue)
    fd=os.open(queue,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    try:
        info=os.fstat(fd);header=os.read(fd,100)
        if (not _private_regular(info) or _identity(info)!=identity or len(header)!=100
                or header[:16]!=b"SQLite format 3\x00" or header[18:20]!=b"\x01\x01"
                or int.from_bytes(header[60:64],"big")!=PLAN_VERSION):
            raise PlanLedgerConflict("Existing standalone staged AGENT v4 queue required")
    finally:os.close(fd)
    _check_path(queue,identity)
    try:
        with closing(sqlite3.connect(queue.as_uri()+"?mode=rw",uri=True,timeout=5)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("BEGIN IMMEDIATE");_check_path(queue,identity)
                plans,dependencies=verify_plan_ledger(db)
                old=db.execute(f"SELECT intent_sha256,intent_json FROM {PLAN_TABLE} WHERE plan_id=?",(pid,)).fetchone()
                if old is not None:
                    if tuple(old)!=(expected_digest,raw):raise PlanLedgerConflict("Plan UUID already bound to different intent")
                    outcome="already_staged"
                else:
                    if plans["plan_count"]>=MAX_PLANS:raise PlanLedgerConflict("AGENT staged plan limit exceeded")
                    edge_count=sum(len(step["predecessor_ids"]) for step in intent["steps"])
                    if dependencies["edge_count"]+edge_count>MAX_EDGES:raise PlanLedgerConflict("AGENT dependency edge limit exceeded")
                    if any(db.execute(f"SELECT 1 FROM {PLAN_TASK_TABLE} WHERE id=?",(tid,)).fetchone() for tid in mapping.values()):
                        raise PlanLedgerConflict("AGENT staged plan task identity conflict")
                    created=due_text(None)
                    db.execute(f"INSERT INTO {PLAN_TABLE}(plan_id,intent_sha256,intent_json,created_at) VALUES(?,?,?,?)",(pid,expected_digest,raw,created))
                    for step in intent["steps"]:
                        tid=mapping[step["id"]]
                        db.execute(f"""INSERT INTO {PLAN_TASK_TABLE}(id,tool,arguments_json,due_at,status,created_at,priority,paused,control_revision)
                            VALUES(?,?,?,?,'queued',?,?,1,0)""",
                            (tid,step["tool"],_canonical_json(step["arguments"]),step["due_at"],created,step["priority"]))
                        db.execute(f"INSERT INTO {MAP_TABLE}(plan_id,step_id,task_id) VALUES(?,?,?)",(pid,step["id"],tid))
                    db.executemany(f"INSERT INTO {PLAN_DEPENDENCY_TABLE}(task_id,predecessor_id) VALUES(?,?)",
                        [(mapping[step["id"]],mapping[parent]) for step in intent["steps"] for parent in step["predecessor_ids"]])
                    verify_plan_ledger(db);outcome="staged_enqueued"
                _check_path(queue,identity)
    except sqlite3.Error:
        raise PlanLedgerConflict("AGENT staged plan transaction unavailable") from None
    return {"status":outcome,"plan_id":pid,"intent_sha256":expected_digest,
            "task_ids":mapping,"paused":True,"execution_enabled":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue",required=True)
    parser.add_argument("--intent-sha256",required=True)
    parser.add_argument("--confirm-staged-plan-enqueue",action="store_true")
    args=parser.parse_args()
    if not args.confirm_staged_plan_enqueue:parser.error("Explicit staged plan confirmation required")
    try:
        preview=parse_plan_draft(sys.stdin.buffer.read(MAX_PLAN_BYTES+1))
        report=enqueue_staged_plan(args.queue,preview["draft"],expected_digest=args.intent_sha256,confirm=True)
    except (OSError,ValueError,sqlite3.Error,TypeError,RecursionError):
        parser.exit(1,"AGENT staged plan enqueue refused; no automatic retry.\n")
    print(json.dumps(report,sort_keys=True))


if __name__=="__main__":
    main()
