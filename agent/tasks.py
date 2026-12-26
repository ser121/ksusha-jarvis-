"""Durable, single-owner scheduled jobs for explicitly allowed read-only tools."""
from __future__ import annotations
from contextlib import contextmanager, closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import uuid

from backend.core_budget import require_budget_separation

from agent.tools import ToolRegistry
from agent.dependency_graph import canonical_id, dependency_state, read_graph, MAX_PREDECESSORS, MAX_EDGES, STATUSES
from agent.queue_schema import (LEGACY_VERSION, CONTROL_VERSION, CONTROL_VERSIONS, DEPENDENCY_VERSION, LEGACY_TABLE, CONTROL_TABLE, DEPENDENCY_TASK_TABLE, DEPENDENCY_TABLE,
    CONTROL_TOOLS, CREATE_LEGACY, CREATE_DUE_INDEX, MAX_REVISION, PRIORITY_MAX, schema_version)



INTERRUPTED_MIN_AGE = timedelta(minutes=15)
INTERRUPTED_CODE = "owner_marked_interrupted"
MAX_REMINDER_LIST=20
MAX_REMINDER_HORIZON=timedelta(days=366)
PRIORITY_AGING=timedelta(hours=1)
CONTROL_PAGE_SIZE=20
# Never materialize private arguments/results for the metadata endpoints.
CONTROL_PROJECTION = '''
CASE WHEN length(CAST(id AS BLOB))=36 THEN id END AS id,
CASE WHEN tool IN ('clock.now','memory.search_count','reminder.local') THEN tool END AS tool,
CASE WHEN length(CAST(due_at AS BLOB))<=64 THEN due_at END AS due_at,
status, priority, paused, control_revision
'''


class ControlConflict(ValueError):
    pass


class ControlUnavailable(ValueError):
    pass


def checked_graph(connection):
    try:
        return read_graph(connection)[0]
    except ValueError:
        raise ControlUnavailable("Invalid stored dependency graph") from None



def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def due_text(value: datetime | str | None) -> str:
    if value is None:
        value = utc_now()
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            raise ValueError("Invalid due_at; use ISO 8601 with timezone") from None
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("due_at must include a timezone")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


@contextmanager
def _db(path: Path):
    # Queue creation is explicit in the constructor, never an incidental
    # side effect of reconnecting to a missing database.
    require_budget_separation(path, agent_worker=True)
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=rw", uri=True, timeout=5)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        with connection:
            yield connection


class TaskStore:
    """No scheduler starts on import; only explicit runner calls claim due tasks."""

    def __init__(self, path: Path | str, *, require_version: int | None = None):
        self.path = Path(path)
        require_budget_separation(self.path, agent_worker=True)
        if require_version is None:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        if self.path.is_symlink() or not self.path.is_file():
            raise ValueError("AGENT queue must be a regular file")
        with _db(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            objects = connection.execute("SELECT count(*) FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchone()[0]
            if require_version is None and objects == 0 and connection.execute("PRAGMA user_version").fetchone()[0] == LEGACY_VERSION:
                connection.execute(CREATE_LEGACY)
                connection.execute(CREATE_DUE_INDEX)
            self.version = schema_version(connection)
            if require_version is not None and self.version != require_version:
                raise ValueError("AGENT queue schema is not the required existing staged version")
            self.table = (DEPENDENCY_TASK_TABLE if self.version == DEPENDENCY_VERSION
                          else CONTROL_TABLE if self.version == CONTROL_VERSION else LEGACY_TABLE)

    def control_capability(self):
        return {"enabled": self.version in CONTROL_VERSIONS,
                "migration_required": self.version == LEGACY_VERSION}

    def dependency_capability(self):
        return {"enabled":self.version==DEPENDENCY_VERSION, "migration_required":self.version!=DEPENDENCY_VERSION}

    @staticmethod
    def _row(row):
        if row is None:
            return None
        task = dict(row)
        task["arguments"] = json.loads(task.pop("arguments_json"))
        result = task.pop("result_json")
        task["result"] = json.loads(result) if result is not None else None
        if "paused" in task:
            if (type(task["priority"]) is not int or not 0 <= task["priority"] <= PRIORITY_MAX or
                    type(task["paused"]) is not int or task["paused"] not in (0,1) or
                    type(task["control_revision"]) is not int or not 0 <= task["control_revision"] <= MAX_REVISION or
                    (task["priority"] and task["tool"] not in CONTROL_TOOLS) or
                    (task["paused"] and (task["status"] != "queued" or task["tool"] not in CONTROL_TOOLS))):
                raise ValueError("Invalid AGENT task control metadata")
            task["paused"] = bool(task["paused"])
        return task

    def _task_row(self, connection, row, graph=None):
        task = self._row(row)
        if task is not None and self.version == DEPENDENCY_VERSION:
            if graph is None:
                graph, _ = read_graph(connection)
            task["dependencies"] = graph.get(task["id"], [])
            task["dependency_state"] = dependency_state(task["dependencies"])
        return task

    def _control_row(self, connection, task_id, graph):
        row = connection.execute(
            f"SELECT {CONTROL_PROJECTION} FROM {self.table} WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise KeyError("Task not found")
        return self._control_metadata(row, graph)

    def _validate_queued_payload(self, connection, item):
        if item["status"] != "queued":
            raise ControlConflict("Target must be queued")
        row = connection.execute(f"""SELECT CASE WHEN length(CAST(arguments_json AS BLOB))<=4096
            THEN arguments_json END AS arguments_json, result_json IS NULL AS empty_result
            FROM {self.table} WHERE id=?""",(item["id"],)).fetchone()
        try:
            if row["empty_result"]!=1:
                raise ValueError("Unexpected queued result")
            ToolRegistry().validate(item["tool"],json.loads(row["arguments_json"]))
        except (ValueError,TypeError,RecursionError):
            raise ControlUnavailable("Invalid stored queued task") from None

    def _control_metadata(self, row, graph):
        item = dict(row)
        try:
            if (not canonical_id(item["id"]) or item["status"] not in STATUSES or
                    item["tool"] not in (*CONTROL_TOOLS,"reminder.local") or
                    not isinstance(item["due_at"],str) or due_text(item["due_at"]) != item["due_at"] or
                    type(item["priority"]) is not int or not 0<=item["priority"]<=PRIORITY_MAX or
                    type(item["paused"]) is not int or item["paused"] not in (0,1) or
                    type(item["control_revision"]) is not int or not 0<=item["control_revision"]<=MAX_REVISION or
                    (item["priority"] and item["tool"] not in CONTROL_TOOLS) or
                    (item["paused"] and (item["status"] != "queued" or item["tool"] not in CONTROL_TOOLS))):
                raise ValueError("Invalid metadata")
        except (ValueError,TypeError,OverflowError):
            raise ControlUnavailable("Invalid stored task metadata") from None
        if item["tool"] not in CONTROL_TOOLS:
            raise ControlConflict("Unsupported task for controls")
        item["paused"] = bool(item["paused"])
        if self.version == DEPENDENCY_VERSION:
            item["dependencies"] = graph.get(item["id"],[])
            item["dependency_state"] = dependency_state(item["dependencies"])
        return item

    def control_capabilities(self):
        if self.version == DEPENDENCY_VERSION:
            with _db(self.path) as connection:
                connection.execute("BEGIN")
                checked_graph(connection)
        return {"control_enabled": self.version in CONTROL_VERSIONS,
                "control_migration_required": self.version == LEGACY_VERSION,
                "dependency_enabled": self.version == DEPENDENCY_VERSION,
                "dependency_migration_required": self.version != DEPENDENCY_VERSION}

    def control_metadata(self, task_id):
        if self.version not in CONTROL_VERSIONS:
            raise ControlUnavailable("Control staging required")
        if not canonical_id(task_id):
            raise ValueError("Invalid task ID")
        with _db(self.path) as connection:
            connection.execute("BEGIN")
            graph = checked_graph(connection) if self.version == DEPENDENCY_VERSION else {}
            return self._control_row(connection, task_id, graph)

    def dependency_candidates(self, task_id, after=None):
        """One bounded page, exact paused target and current revision in one snapshot."""
        if self.version != DEPENDENCY_VERSION:
            raise ControlUnavailable("Dependency staging required")
        if not canonical_id(task_id) or (after is not None and not canonical_id(after)):
            raise ValueError("Invalid task cursor")
        with _db(self.path) as connection:
            connection.execute("BEGIN")
            graph = checked_graph(connection)
            target = self._control_row(connection, task_id, graph)
            if target["status"]!="queued" or not target["paused"]:
                raise ControlConflict("Target must be paused and queued")
            rows = connection.execute(f"""SELECT {CONTROL_PROJECTION} FROM {self.table}
                WHERE id<>? AND id>? AND tool IN (?,?) ORDER BY id LIMIT ?""",
                (task_id,after or "",*CONTROL_TOOLS,CONTROL_PAGE_SIZE+1)).fetchall()
            items = []
            for row in rows[:CONTROL_PAGE_SIZE]:
                item = self._control_metadata(row,graph)
                items.append({key:item[key] for key in ("id","tool","status","due_at")})
            return {"task_id":task_id,"control_revision":target["control_revision"],
                    "after":after,"items":items,
                    "next_after":items[-1]["id"] if len(rows)>CONTROL_PAGE_SIZE else None}

    def schedule(self, tool: str, arguments: dict, due_at: datetime | str | None = None,
                 *, now: datetime | None = None) -> dict:
        args = ToolRegistry().validate(tool, arguments)
        created=due_text(now)
        if tool=="reminder.local":
            if due_at is None:raise ValueError("Reminder requires an explicit future time with timezone")
            try:
                due=due_text(due_at)
                delta=datetime.fromisoformat(due)-datetime.fromisoformat(created)
            except (ValueError,OverflowError):
                raise ValueError("Invalid reminder time") from None
            if not timedelta(0)<delta<=MAX_REMINDER_HORIZON:
                raise ValueError("Reminder time must be in the next 366 days")
        else:due=due_text(due_at)
        task_id = str(uuid.uuid4())
        with _db(self.path) as connection:
            if self.version == DEPENDENCY_VERSION:
                connection.execute("BEGIN IMMEDIATE")
                read_graph(connection)
            connection.execute(
                f"""INSERT INTO {self.table}(id, tool, arguments_json, due_at, status, created_at)
                   VALUES (?, ?, ?, ?, 'queued', ?)""",
                (task_id, tool, json.dumps(args, ensure_ascii=False), due, created),
            )
        return self.get(task_id)

    def get(self, task_id: str) -> dict | None:
        with _db(self.path) as connection:
            connection.execute("BEGIN")
            return self._task_row(connection, connection.execute(f"SELECT * FROM {self.table} WHERE id=?", (task_id,)).fetchone())

    def list(self, limit: int = 50) -> list[dict]:
        if not 1 <= limit <= 100:
            raise ValueError("Task list limit must be 1–100")
        with _db(self.path) as connection:
            connection.execute("BEGIN")
            rows = connection.execute(
                f"SELECT * FROM {self.table} ORDER BY created_at DESC LIMIT ?", (limit,),
            ).fetchall()
            graph = read_graph(connection)[0] if self.version == DEPENDENCY_VERSION else None
            return [self._task_row(connection,row,graph) for row in rows]

    def list_reminders(self, *, now: datetime | None = None) -> dict:
        """Bounded local inbox; a queued due item is not proof of delivery."""
        now_text=due_text(now)
        with _db(self.path) as connection:
            connection.execute("BEGIN")
            counts=connection.execute(
                f"""SELECT count(*) AS total,
                   count(CASE WHEN status='queued' AND due_at<=? THEN 1 END) AS due_queued,
                   count(CASE WHEN status='queued' AND due_at>? THEN 1 END) AS upcoming
                   FROM {self.table} WHERE tool='reminder.local'""",(now_text,now_text)).fetchone()
            rows=connection.execute(
                f"""SELECT CASE WHEN length(CAST(id AS BLOB))<=128 THEN id END AS id,
                   CASE WHEN length(CAST(due_at AS BLOB))<=64 THEN due_at END AS due_at,
                   status, CASE WHEN length(CAST(arguments_json AS BLOB))<=4096
                      THEN arguments_json END AS arguments_json
                   FROM {self.table} WHERE tool='reminder.local'
                   ORDER BY CASE status WHEN 'queued' THEN 0 WHEN 'running' THEN 1 ELSE 2 END,
                   CASE WHEN status='queued' THEN due_at END ASC,
                   CASE WHEN status<>'queued' THEN due_at END DESC, id LIMIT ?""",(MAX_REMINDER_LIST,)).fetchall()
        items=[];omitted=0
        for row in rows:
            try:
                args=ToolRegistry().validate("reminder.local",json.loads(row["arguments_json"]))
                canonical=due_text(row["due_at"]) if row["due_at"] is not None else None
                if not isinstance(row["id"],str) or not row["id"] or canonical is None or canonical!=row["due_at"]:
                    raise ValueError("Invalid reminder")
            except (ValueError,TypeError,OverflowError,RecursionError):
                omitted+=1;continue
            items.append({"id":row["id"],"text":args["text"],"due_at":canonical,
                          "status":row["status"],"is_due":canonical<=now_text})
        return {"items":items,"total":counts["total"],"due_queued":counts["due_queued"],
                "upcoming":counts["upcoming"],"omitted":omitted,
                "truncated":counts["total"]>len(rows),"server_now":now_text,
                "delivery":"in_app_only"}

    def cancel(self, task_id: str) -> dict:
        with _db(self.path) as connection:
            if self.version == DEPENDENCY_VERSION:
                connection.execute("BEGIN IMMEDIATE")
                read_graph(connection)
            if self.version in CONTROL_VERSIONS:
                cursor = connection.execute(
                    f"""UPDATE {self.table} SET status='cancelled', finished_at=?, paused=0,
                        control_revision=control_revision+paused
                        WHERE id=? AND status='queued' AND (paused=0 OR control_revision<?)""",
                    (due_text(None), task_id, MAX_REVISION))
            else:
                cursor = connection.execute(
                    f"UPDATE {self.table} SET status='cancelled', finished_at=? WHERE id=? AND status='queued'",
                    (due_text(None), task_id),
                )
            if cursor.rowcount == 0:
                row = connection.execute(f"SELECT id FROM {self.table} WHERE id=?", (task_id,)).fetchone()
                if row is None:
                    raise KeyError("Task not found")
                raise ValueError("Only queued tasks can be cancelled")
        return self.get(task_id)

    def set_control(self, task_id: str, *, priority: int, paused: bool,
                    expected_revision: int, confirm: bool, metadata_only: bool = False) -> dict:
        """Explicit queued-task control; do not interrupt a running worker."""
        if self.version not in CONTROL_VERSIONS:
            raise ControlUnavailable("AGENT control schema requires explicit staging")
        if (confirm is not True or type(priority) is not int or not 0 <= priority <= PRIORITY_MAX or
                type(paused) is not bool or type(expected_revision) is not int or
                not 0 <= expected_revision < MAX_REVISION):
            raise ValueError("Invalid task control or confirmation")
        with _db(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            graph = checked_graph(connection) if self.version == DEPENDENCY_VERSION else {}
            if metadata_only:
                self._validate_queued_payload(connection,self._control_row(connection,task_id,graph))
            cursor = connection.execute(
                f"""UPDATE {self.table} SET priority=?,paused=?,control_revision=control_revision+1
                    WHERE id=? AND status='queued' AND tool IN (?,?) AND control_revision=?
                    AND (priority<>? OR paused<>?)""",
                (priority,int(paused),task_id,*CONTROL_TOOLS,expected_revision,priority,int(paused)))
            if cursor.rowcount != 1:
                if connection.execute(f"SELECT 1 FROM {self.table} WHERE id=?", (task_id,)).fetchone() is None:
                    raise KeyError("Task not found")
                raise ControlConflict("Task control is stale, unchanged, unsupported or not queued")
            if metadata_only:
                return self._control_row(connection,task_id,graph)
            row = connection.execute(f"SELECT * FROM {self.table} WHERE id=?", (task_id,)).fetchone()
            return self._task_row(connection,row,graph)

    def set_dependencies(self, task_id: str, *, predecessor_ids: list[str],
                         expected_revision: int, confirm: bool, metadata_only: bool = False) -> dict:
        """Replace the bounded set only on a paused queued task, in one CAS."""
        if self.version != DEPENDENCY_VERSION:
            raise ControlUnavailable("AGENT dependency schema requires explicit staging")
        if (confirm is not True or not canonical_id(task_id) or type(predecessor_ids) is not list or
                len(predecessor_ids)>MAX_PREDECESSORS or not all(canonical_id(p) for p in predecessor_ids) or
                len(set(predecessor_ids))!=len(predecessor_ids) or task_id in predecessor_ids or
                type(expected_revision) is not int or not 0<=expected_revision<MAX_REVISION):
            raise ValueError("Invalid AGENT dependency input or confirmation")
        with _db(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                graph,counts=read_graph(connection)
            except ValueError:
                raise ControlUnavailable("Invalid stored dependency graph") from None
            if metadata_only:
                self._validate_queued_payload(connection,self._control_row(connection,task_id,graph))
            row=connection.execute(f"SELECT tool,status,paused,control_revision FROM {self.table} WHERE id=?",(task_id,)).fetchone()
            if row is None:
                raise KeyError("Task not found")
            if (row["status"]!="queued" or row["paused"]!=1 or row["tool"] not in CONTROL_TOOLS or
                    row["control_revision"]!=expected_revision):
                raise ControlConflict("Dependency target must be the exact paused queued task")
            current={p["id"] for p in graph.get(task_id,[])}
            if current==set(predecessor_ids):
                raise ControlConflict("Dependency set is unchanged")
            if counts["edge_count"]-len(current)+len(predecessor_ids)>MAX_EDGES:
                raise ControlConflict("AGENT dependency edge limit exceeded")
            for predecessor in predecessor_ids:
                candidate=connection.execute(f"SELECT tool FROM {self.table} WHERE id=?",(predecessor,)).fetchone()
                if candidate is None:
                    raise KeyError("Predecessor task not found")
                if candidate["tool"] not in CONTROL_TOOLS:
                    raise ControlConflict("Unsupported predecessor tool")
                if metadata_only:
                    self._control_row(connection,predecessor,graph)
            connection.execute(f"DELETE FROM {DEPENDENCY_TABLE} WHERE task_id=?",(task_id,))
            connection.executemany(f"INSERT INTO {DEPENDENCY_TABLE}(task_id,predecessor_id) VALUES(?,?)",
                                   [(task_id,p) for p in predecessor_ids])
            # Validate entire bounded graph; cycle, broken endpoints or limit
            # roll back deletion, insertion and revision together.
            try:
                graph,_=read_graph(connection)
            except ValueError:
                raise ControlConflict("Invalid resulting dependency graph") from None
            changed=connection.execute(f"""UPDATE {self.table} SET control_revision=control_revision+1
                 WHERE id=? AND status='queued' AND paused=1 AND control_revision=?""",(task_id,expected_revision))
            if changed.rowcount!=1:
                raise ControlConflict("Stale dependency revision")
            if metadata_only:
                return self._control_row(connection,task_id,graph)
            return self._task_row(connection,connection.execute(f"SELECT * FROM {self.table} WHERE id=?",(task_id,)).fetchone(),graph)

    def claim_due(self, *, now: datetime | None = None) -> dict | None:
        now_text = due_text(now)
        with _db(self.path) as connection:
            # One runner claims one queued task, even with concurrent workers.
            connection.execute("BEGIN IMMEDIATE")
            graph = None
            if self.version == DEPENDENCY_VERSION:
                graph,_ = read_graph(connection)
            if self.version in CONTROL_VERSIONS:
                # After one hour overdue, oldest eligible work outranks any
                # non-aged priority. Due reminders join the age tier, not lower
                # priorities. No claim before due time or while paused.
                instant = datetime.fromisoformat(now_text)
                try:
                    cutoff = due_text(instant - PRIORITY_AGING)
                except OverflowError:
                    cutoff = ""  # no valid timestamp is older than datetime.min
                gate = ""
                if self.version == DEPENDENCY_VERSION:
                    gate = f"""AND NOT EXISTS (
                        SELECT 1 FROM {DEPENDENCY_TABLE} d
                        LEFT JOIN {self.table} p ON p.id=d.predecessor_id
                        WHERE d.task_id={self.table}.id AND (p.id IS NULL OR p.status<>'succeeded')
                    )"""
                row = connection.execute(
                    f"""SELECT id FROM {self.table} WHERE status='queued' AND paused=0 AND due_at<=? {gate}
                       ORDER BY CASE WHEN tool='reminder.local' OR due_at<=? THEN 3 ELSE priority END DESC,
                       due_at, created_at, id LIMIT 1""", (now_text, cutoff)).fetchone()
            else:
                row = connection.execute(
                    f"""SELECT id FROM {self.table} WHERE status='queued' AND due_at <= ?
                       ORDER BY due_at, created_at, id LIMIT 1""", (now_text,)).fetchone()
            if row is None:
                return None
            connection.execute(
                f"UPDATE {self.table} SET status='running', started_at=? WHERE id=? AND status='queued'",
                (now_text, row["id"]),
            )
            task = connection.execute(f"SELECT * FROM {self.table} WHERE id=?", (row["id"],)).fetchone()
            return self._task_row(connection,task,graph)

    def resolve_interrupted(
        self, task_id: str, expected_started_at: str, *, confirm_worker_stopped: bool,
        now: datetime | None = None,
    ) -> dict:
        """Record an owner-confirmed interruption, not cancellation of a live worker.

        Age is a safety gate, not evidence that a worker stopped. No requeue,
        tool invocation, or changes to the task identity are performed.
        """
        if confirm_worker_stopped is not True:
            raise ValueError("Confirm that the original worker has stopped")
        expected = due_text(expected_started_at)
        # Match the exact observed canonical claim; a stale selection must fail.
        if expected != expected_started_at:
            raise ValueError("Use the exact started_at from the task")
        instant = datetime.fromisoformat(due_text(now))
        cutoff = due_text(instant - INTERRUPTED_MIN_AGE)
        with _db(self.path) as connection:
            cursor = connection.execute(
                f"""UPDATE {self.table}
                   SET status='failed', finished_at=?, result_json=NULL, error_code=?
                   WHERE id=? AND status='running' AND started_at=? AND started_at<=?""",
                (due_text(instant), INTERRUPTED_CODE, task_id, expected, cutoff),
            )
            row = connection.execute(f"SELECT * FROM {self.table} WHERE id=?", (task_id,)).fetchone()
            if row is None:
                raise KeyError("Task not found")
            if cursor.rowcount != 1:
                raise ValueError("Task is not the selected running claim or is less than 15 minutes old")
            return self._task_row(connection,row)

    def finish(self, task_id: str, *, result: dict | None = None, failed: bool = False) -> dict:
        if not failed and not isinstance(result, dict):
            raise ValueError("Successful tool result must be an object")
        payload = None if failed else json.dumps(result, ensure_ascii=False, allow_nan=False)
        if payload is not None and len(payload) > 4000:
            failed, payload = True, None
        with _db(self.path) as connection:
            cursor = connection.execute(
                f"""UPDATE {self.table} SET status=?, finished_at=?, result_json=?, error_code=?
                   WHERE id=? AND status='running'""",
                ("failed" if failed else "succeeded", due_text(None), payload,
                 "tool_failed" if failed else None, task_id),
            )
            if cursor.rowcount != 1:
                row = connection.execute(f"SELECT * FROM {self.table} WHERE id=?", (task_id,)).fetchone()
                # A late worker completion must never overwrite an owner decision.
                if row is not None and row["status"] == "failed" and row["error_code"] == INTERRUPTED_CODE:
                    return self._task_row(connection,row)
                raise ValueError("Task is not running")
            return self._task_row(connection, connection.execute(f"SELECT * FROM {self.table} WHERE id=?", (task_id,)).fetchone())

    def run_one(self, registry: ToolRegistry, *, now: datetime | None = None) -> dict | None:
        task = self.claim_due(now=now)
        if task is None:
            return None
        try:
            result = registry.execute(task["tool"], task["arguments"])
            if not isinstance(result, dict):
                raise ValueError("Invalid tool result")
            json.dumps(result, ensure_ascii=False, allow_nan=False)
        except Exception:
            # Never persist raw exceptions that may contain private data.
            return self.finish(task["id"], failed=True)
        return self.finish(task["id"], result=result)
