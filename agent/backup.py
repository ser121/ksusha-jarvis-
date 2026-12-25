"""Read-only integrity check for a portable AGENT queue database."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from agent.dependency_graph import read_graph
from agent.queue_schema import (schema_version, CONTROL_VERSION, CONTROL_VERSIONS, DEPENDENCY_VERSION, LEGACY_TABLE, CONTROL_TABLE, DEPENDENCY_TASK_TABLE,
    CONTROL_TOOLS, PRIORITY_MAX, MAX_REVISION, PLAN_VERSION, PLAN_TASK_TABLE, PLAN_RUNTIME_VERSION, PLAN_RUNTIME_TASK_TABLE)


STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")



def verify_agent_backup(path: Path | str) -> dict:
    file = Path(path)
    if not file.is_file() or file.is_symlink():
        raise ValueError("AGENT snapshot file does not exist or is not regular")
    try:
        with file.open("rb") as stream:
            header=stream.read(100)
        if len(header)==100 and int.from_bytes(header[60:64],"big") in (PLAN_VERSION,PLAN_RUNTIME_VERSION) and header[18:20]!=b"\x01\x01":
            raise ValueError("AGENT staged plan snapshot requires standalone rollback-journal format")
        with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            connection.execute("BEGIN")
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("AGENT SQLite integrity check failed")
            version=connection.execute("PRAGMA user_version").fetchone()[0]
            plans=None;runtime=None
            if version==PLAN_RUNTIME_VERSION:
                from agent.plan_runtime import verify_plan_runtime
                plans,dependencies,runtime=verify_plan_runtime(connection)
            elif version==PLAN_VERSION:
                from agent.plan_ledger import verify_plan_ledger
                plans,dependencies=verify_plan_ledger(connection)
            else:
                version=schema_version(connection)
                dependencies=read_graph(connection)[1] if version==DEPENDENCY_VERSION else None
            table = (PLAN_RUNTIME_TASK_TABLE if version==PLAN_RUNTIME_VERSION else PLAN_TASK_TABLE if version==PLAN_VERSION else DEPENDENCY_TASK_TABLE if version == DEPENDENCY_VERSION
                     else CONTROL_TABLE if version == CONTROL_VERSION else LEGACY_TABLE)
            if version in (*CONTROL_VERSIONS,PLAN_VERSION,PLAN_RUNTIME_VERSION):
                if connection.execute(f"""SELECT 1 FROM {table}
                    WHERE typeof(priority)<>'integer' OR priority NOT BETWEEN 0 AND ?
                    OR typeof(paused)<>'integer' OR paused NOT IN (0,1)
                    OR typeof(control_revision)<>'integer' OR control_revision NOT BETWEEN 0 AND ?
                    OR (priority<>0 AND tool NOT IN (?,?))
                    OR (paused=1 AND (status<>'queued' OR tool NOT IN (?,?)))
                    LIMIT 1""",(PRIORITY_MAX,MAX_REVISION,*CONTROL_TOOLS,*CONTROL_TOOLS)).fetchone():
                    raise ValueError("Invalid AGENT queue control metadata")
            counts = {status: 0 for status in STATUSES}
            for status, arguments, result in connection.execute(
                f"SELECT status, arguments_json, result_json FROM {table}"
            ):
                if status not in counts:
                    raise ValueError("Invalid AGENT queue status")
                if not isinstance(json.loads(arguments), dict):
                    raise ValueError("Invalid AGENT task argument format")
                if result is not None and not isinstance(json.loads(result), dict):
                    raise ValueError("Invalid AGENT task result format")
                counts[status] += 1
            controls = None
            if version in (*CONTROL_VERSIONS,PLAN_VERSION,PLAN_RUNTIME_VERSION):
                priority_counts = {str(r[0]):r[1] for r in connection.execute(
                    f"SELECT priority,count(*) FROM {table} GROUP BY priority")}
                controls = {"priority_counts": {str(n):priority_counts.get(str(n),0) for n in range(PRIORITY_MAX+1)},
                            "paused_count": connection.execute(f"SELECT count(*) FROM {table} WHERE paused=1").fetchone()[0]}
    except (sqlite3.DatabaseError, json.JSONDecodeError, TypeError):
        raise ValueError("AGENT queue snapshot is not readable") from None
    report={"ok": True, "status_counts": counts, "schema_version": version, "controls": controls, "dependencies": dependencies}
    if version in (PLAN_VERSION,PLAN_RUNTIME_VERSION): report["plans"]=plans
    if version==PLAN_RUNTIME_VERSION: report["runtime"]=runtime
    return report
