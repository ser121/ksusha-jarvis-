"""Owner-only observational AGENT metadata; no worker commands or queue writes."""
from contextlib import contextmanager, closing
from datetime import datetime, timedelta
import os
import sqlite3
import time

from agent.local_service import (canonical_queue, _companions, _validate_sidecars,
    _check_path, _validate_private_file, _private_regular, _identity, service_status, ServiceUnavailable)
from agent.queue_schema import (schema_version, DEPENDENCY_VERSION, DEPENDENCY_TASK_TABLE,
    DEPENDENCY_TABLE, CONTROL_TOOLS, PRIORITY_MAX, MAX_REVISION)
from agent.dependency_graph import canonical_id, dependency_state, read_graph, STATUSES
from agent.tasks import CONTROL_PROJECTION, due_text

PAGE_SIZE = 20
STALE_AFTER = timedelta(seconds=180)  # observation only; never evidence of stopped worker
MAX_COUNT = (1 << 53) - 1
# Exact totals can scan the queue. Bound VM work and wall time, returning
# generic unavailable rather than a partial or misleading aggregate.
PROGRESS_BATCH = 1000
MAX_VM_STEPS = 2_000_000
MAX_QUERY_SECONDS = 2.0
TABLE = DEPENDENCY_TASK_TABLE
# Guard malformed oversized status before Python materialization, even if a
# corrupt database has bypassed SQLite CHECK constraints.
PAGE_PROJECTION = CONTROL_PROJECTION.replace("status, priority", """
CASE WHEN status IN ('queued','running','succeeded','failed','cancelled') THEN status END AS status,
CASE WHEN typeof(priority)='integer' THEN priority END AS priority""").replace(
    "paused, control_revision", """CASE WHEN typeof(paused)='integer' THEN paused END AS paused,
CASE WHEN typeof(control_revision)='integer' THEN control_revision END AS control_revision""")
WAITING = f"""EXISTS (SELECT 1 FROM {DEPENDENCY_TABLE} d
JOIN {TABLE} p ON p.id=d.predecessor_id
WHERE d.task_id={TABLE}.id AND p.status<>'succeeded')"""
BLOCKED = f"""EXISTS (SELECT 1 FROM {DEPENDENCY_TABLE} d
JOIN {TABLE} p ON p.id=d.predecessor_id
WHERE d.task_id={TABLE}.id AND p.status IN ('failed','cancelled'))"""
FILTERS = {
    "all": "1",
    **{s: f"status='{s}'" for s in STATUSES},
    "paused": "status='queued' AND paused=1",
    "blocked": f"status='queued' AND {BLOCKED}",
    "waiting": f"status='queued' AND {WAITING} AND NOT {BLOCKED}",
    "due": "status='queued' AND due_at<=:now",
    "eligible": f"status='queued' AND paused=0 AND due_at<=:now AND NOT {WAITING}",
}


@contextmanager
def _snapshot(path, protected):
    # Reuse the automatic worker's strict canonical path/alias/sidecar guards.
    # No TaskStore constructor (which can create or use a write transaction).
    queue, identity = canonical_queue(path)
    lock, status = _companions(queue, protected)
    for companion in (lock, status):
        try:
            _validate_private_file(companion)
        except FileNotFoundError:
            pass
    _validate_sidecars(queue)
    _check_path(queue, identity)
    # A read-only SQLite connection may still create WAL shared-memory files.
    # Staging explicitly produces a standalone rollback-journal DB; require it
    # here, including when inspecting older versions. Do not repair or switch.
    fd = os.open(queue, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        header = os.read(fd, 100)
        if (not _private_regular(info) or _identity(info) != identity or
                len(header) != 100 or header[:16] != b"SQLite format 3\x00" or header[18:20] != b"\x01\x01"):
            raise ServiceUnavailable("AGENT observation requires a standalone staged SQLite queue")
    finally:
        os.close(fd)
    with closing(sqlite3.connect(queue.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        deadline = time.monotonic() + MAX_QUERY_SECONDS
        steps = 0

        def progress():
            nonlocal steps
            steps += PROGRESS_BATCH
            return int(steps >= MAX_VM_STEPS or time.monotonic() >= deadline)

        db.set_progress_handler(progress, PROGRESS_BATCH)
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        version = schema_version(db)
        _check_path(queue, identity)
        yield queue, db, version
        _check_path(queue, identity)


def worker_observation(path, protected=(), *, now=None):
    observed = due_text(now)
    with _snapshot(path, protected) as (queue, db, version):
        if version != DEPENDENCY_VERSION:
            return {"available": False, "migration_required": True, "schema_version": version,
                    "observation": "unavailable", "observed_at": observed, "heartbeat": None}
        # Dependency schema alone does not guarantee a valid graph.
        read_graph(db)
        heartbeat = service_status(queue, protected)
        observation = "not_started"
        if heartbeat:
            age = datetime.fromisoformat(observed) - datetime.fromisoformat(heartbeat["heartbeat_at"])
            if heartbeat["state"] == "running":
                observation = "running_reported" if timedelta(0) <= age <= STALE_AFTER else "stale"
            else:
                observation = heartbeat["state"] + "_reported"
        return {"available": True, "migration_required": False, "schema_version": version,
                "observation": observation, "observed_at": observed, "heartbeat": heartbeat}


def parse_page_parameters(pairs):
    if len(pairs) > 2 or len(dict(pairs)) != len(pairs):
        raise ValueError("Invalid AGENT queue page query")
    query = dict(pairs)
    if set(query) - {"filter", "after"}:
        raise ValueError("Invalid AGENT queue page query")
    scope = query.get("filter", "all")
    after = query.get("after")
    if scope not in FILTERS:
        raise ValueError("Invalid AGENT queue page filter")
    if after is not None:
        prefix, sep, cursor = after.partition(":")
        if not sep or prefix != scope or not canonical_id(cursor):
            raise ValueError("Invalid AGENT queue page cursor")
    return scope, after


def _metadata(row, graph, now):
    item = dict(row)
    if (not canonical_id(item["id"]) or item["tool"] not in (*CONTROL_TOOLS, "reminder.local")
            or item["status"] not in STATUSES or type(item["due_at"]) is not str
            or due_text(item["due_at"]) != item["due_at"]
            or type(item["priority"]) is not int or not 0 <= item["priority"] <= PRIORITY_MAX
            or type(item["paused"]) is not int or item["paused"] not in (0, 1)
            or type(item["control_revision"]) is not int or not 0 <= item["control_revision"] <= MAX_REVISION
            or (item["priority"] and item["tool"] not in CONTROL_TOOLS)
            or (item["paused"] and (item["status"] != "queued" or item["tool"] not in CONTROL_TOOLS))):
        raise ServiceUnavailable("Invalid AGENT queue metadata")
    item["paused"] = bool(item["paused"])
    item["dependency_state"] = dependency_state(graph.get(item["id"], []))
    item["is_due"] = item["status"] == "queued" and item["due_at"] <= now
    return item


def queue_page(path, protected=(), *, scope="all", after=None, now=None):
    # Validate direct callers too. Cursor scope is bound, not an access token.
    scope, after = parse_page_parameters([("filter", scope)] + ([("after", after)] if after is not None else []))
    observed = due_text(now)
    with _snapshot(path, protected) as (_, db, version):
        result = {"available": version == DEPENDENCY_VERSION,
                  "migration_required": version != DEPENDENCY_VERSION, "schema_version": version,
                  "filter": scope, "after": after, "next_after": None, "items": [],
                  "totals": None, "observed_at": observed}
        if version != DEPENDENCY_VERSION:
            return result
        graph, _ = read_graph(db)
        # Exact safe aggregate counts from the same SQLite snapshot as the page.
        # Overlapping queue filters are intentionally not mutually exclusive.
        totals = dict(db.execute("SELECT " + ", ".join(
            f'count(CASE WHEN {predicate} THEN 1 END) AS "{name}"'
            for name, predicate in FILTERS.items()) + f" FROM {TABLE}", {"now": observed}).fetchone())
        if (any(type(n) is not int or not 0 <= n <= MAX_COUNT for n in totals.values())
                or totals["all"] != sum(totals[s] for s in STATUSES)):
            raise ServiceUnavailable("Invalid AGENT queue totals")
        # Stable immutable task id, not mutable due time/priority/status; live
        # filters may change between calls, so refresh to see new/changed jobs.
        rows = db.execute(f"""SELECT {PAGE_PROJECTION} FROM {TABLE}
            WHERE ({FILTERS[scope]}) AND id>:cursor ORDER BY id LIMIT :limit""",
            {"now": observed, "cursor": after.split(":", 1)[1] if after else "", "limit": PAGE_SIZE+1}).fetchall()
        items = [_metadata(row, graph, observed) for row in rows]  # validate lookahead too
        result["items"] = items[:PAGE_SIZE]
        result["totals"] = totals
        if len(items) > PAGE_SIZE:
            result["next_after"] = f'{scope}:{items[PAGE_SIZE-1]["id"]}'
        return result
