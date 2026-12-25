"""Read-only integrity check for a portable AGENT queue database."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3


STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
COLUMNS = {
    "id", "tool", "arguments_json", "due_at", "status", "created_at",
    "started_at", "finished_at", "result_json", "error_code",
}


def verify_agent_backup(path: Path | str) -> dict:
    file = Path(path)
    if not file.is_file() or file.is_symlink():
        raise ValueError("AGENT snapshot file does not exist or is not regular")
    try:
        with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("AGENT SQLite integrity check failed")
            tables = {
                row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            }
            if tables != {"agent_tasks"} or connection.execute("PRAGMA user_version").fetchone()[0] != 0:
                raise ValueError("Unrecognized AGENT queue schema")
            if {row[1] for row in connection.execute("PRAGMA table_info(agent_tasks)")} != COLUMNS:
                raise ValueError("AGENT queue columns do not match schema")
            counts = {status: 0 for status in STATUSES}
            for status, arguments, result in connection.execute(
                "SELECT status, arguments_json, result_json FROM agent_tasks"
            ):
                if status not in counts:
                    raise ValueError("Invalid AGENT queue status")
                if not isinstance(json.loads(arguments), dict):
                    raise ValueError("Invalid AGENT task argument format")
                if result is not None and not isinstance(json.loads(result), dict):
                    raise ValueError("Invalid AGENT task result format")
                counts[status] += 1
    except (sqlite3.DatabaseError, json.JSONDecodeError, TypeError):
        raise ValueError("AGENT queue snapshot is not readable") from None
    return {"ok": True, "status_counts": counts}
