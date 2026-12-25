"""Durable, single-owner scheduled jobs for explicitly allowed read-only tools."""
from contextlib import contextmanager, closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import uuid

from agent.tools import ToolRegistry


INTERRUPTED_MIN_AGE = timedelta(minutes=15)
INTERRUPTED_CODE = "owner_marked_interrupted"
MAX_REMINDER_LIST=20
MAX_REMINDER_HORIZON=timedelta(days=366)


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
    with closing(sqlite3.connect(path, timeout=5)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            yield connection


class TaskStore:
    """No scheduler starts on import; only explicit runner calls claim due tasks."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with _db(self.path) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS agent_tasks (
                    id TEXT PRIMARY KEY,
                    tool TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed','cancelled')),
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    result_json TEXT,
                    error_code TEXT
                );
                CREATE INDEX IF NOT EXISTS agent_tasks_due ON agent_tasks(status, due_at, created_at);
                """
            )

    @staticmethod
    def _row(row):
        if row is None:
            return None
        task = dict(row)
        task["arguments"] = json.loads(task.pop("arguments_json"))
        result = task.pop("result_json")
        task["result"] = json.loads(result) if result is not None else None
        return task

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
            connection.execute(
                """INSERT INTO agent_tasks(id, tool, arguments_json, due_at, status, created_at)
                   VALUES (?, ?, ?, ?, 'queued', ?)""",
                (task_id, tool, json.dumps(args, ensure_ascii=False), due, created),
            )
        return self.get(task_id)

    def get(self, task_id: str) -> dict | None:
        with _db(self.path) as connection:
            return self._row(connection.execute("SELECT * FROM agent_tasks WHERE id=?", (task_id,)).fetchone())

    def list(self, limit: int = 50) -> list[dict]:
        if not 1 <= limit <= 100:
            raise ValueError("Task list limit must be 1–100")
        with _db(self.path) as connection:
            rows = connection.execute(
                "SELECT * FROM agent_tasks ORDER BY created_at DESC LIMIT ?", (limit,),
            ).fetchall()
            return [self._row(row) for row in rows]

    def list_reminders(self, *, now: datetime | None = None) -> dict:
        """Bounded local inbox; a queued due item is not proof of delivery."""
        now_text=due_text(now)
        with _db(self.path) as connection:
            connection.execute("BEGIN")
            counts=connection.execute(
                """SELECT count(*) AS total,
                   count(CASE WHEN status='queued' AND due_at<=? THEN 1 END) AS due_queued,
                   count(CASE WHEN status='queued' AND due_at>? THEN 1 END) AS upcoming
                   FROM agent_tasks WHERE tool='reminder.local'""",(now_text,now_text)).fetchone()
            rows=connection.execute(
                """SELECT CASE WHEN length(CAST(id AS BLOB))<=128 THEN id END AS id,
                   CASE WHEN length(CAST(due_at AS BLOB))<=64 THEN due_at END AS due_at,
                   status, CASE WHEN length(CAST(arguments_json AS BLOB))<=4096
                      THEN arguments_json END AS arguments_json
                   FROM agent_tasks WHERE tool='reminder.local'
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
            cursor = connection.execute(
                "UPDATE agent_tasks SET status='cancelled', finished_at=? WHERE id=? AND status='queued'",
                (due_text(None), task_id),
            )
            if cursor.rowcount == 0:
                row = connection.execute("SELECT id FROM agent_tasks WHERE id=?", (task_id,)).fetchone()
                if row is None:
                    raise KeyError("Task not found")
                raise ValueError("Only queued tasks can be cancelled")
        return self.get(task_id)

    def claim_due(self, *, now: datetime | None = None) -> dict | None:
        now_text = due_text(now)
        with _db(self.path) as connection:
            # One runner claims one queued task, even with concurrent workers.
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """SELECT id FROM agent_tasks WHERE status='queued' AND due_at <= ?
                   ORDER BY due_at, created_at, id LIMIT 1""", (now_text,),
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE agent_tasks SET status='running', started_at=? WHERE id=? AND status='queued'",
                (now_text, row["id"]),
            )
            task = connection.execute("SELECT * FROM agent_tasks WHERE id=?", (row["id"],)).fetchone()
            return self._row(task)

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
                """UPDATE agent_tasks
                   SET status='failed', finished_at=?, result_json=NULL, error_code=?
                   WHERE id=? AND status='running' AND started_at=? AND started_at<=?""",
                (due_text(instant), INTERRUPTED_CODE, task_id, expected, cutoff),
            )
            row = connection.execute("SELECT * FROM agent_tasks WHERE id=?", (task_id,)).fetchone()
            if row is None:
                raise KeyError("Task not found")
            if cursor.rowcount != 1:
                raise ValueError("Task is not the selected running claim or is less than 15 minutes old")
            return self._row(row)

    def finish(self, task_id: str, *, result: dict | None = None, failed: bool = False) -> dict:
        if not failed and not isinstance(result, dict):
            raise ValueError("Successful tool result must be an object")
        payload = None if failed else json.dumps(result, ensure_ascii=False, allow_nan=False)
        if payload is not None and len(payload) > 4000:
            failed, payload = True, None
        with _db(self.path) as connection:
            cursor = connection.execute(
                """UPDATE agent_tasks SET status=?, finished_at=?, result_json=?, error_code=?
                   WHERE id=? AND status='running'""",
                ("failed" if failed else "succeeded", due_text(None), payload,
                 "tool_failed" if failed else None, task_id),
            )
            if cursor.rowcount != 1:
                row = connection.execute("SELECT * FROM agent_tasks WHERE id=?", (task_id,)).fetchone()
                # A late worker completion must never overwrite an owner decision.
                if row is not None and row["status"] == "failed" and row["error_code"] == INTERRUPTED_CODE:
                    return self._row(row)
                raise ValueError("Task is not running")
            return self._row(connection.execute("SELECT * FROM agent_tasks WHERE id=?", (task_id,)).fetchone())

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
