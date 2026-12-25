"""Owner-only in-app terminal event feed, derived from existing durable task rows.

This is an observation, not delivery, execution, or a persistent inbox.
"""
from agent.dependency_graph import canonical_id, read_graph
from agent.local_service import ServiceUnavailable
from agent.owner_status import _snapshot, PAGE_SIZE, TABLE
from agent.queue_schema import CONTROL_TOOLS, DEPENDENCY_VERSION
from agent.tasks import due_text

TERMINAL_STATES = ("succeeded", "failed", "cancelled")
FILTERS = ("all", *TERMINAL_STATES)
TERMINAL = "status IN ('succeeded','failed','cancelled')"
# Project bounded values only, including malformed rows. Never select any
# argument, result, error code, or reminder text. SQLite can compare
# oversized invalid values internally; they are not materialized in Python.
SAFE_ID = "CASE WHEN typeof(id)='text' AND length(CAST(id AS BLOB))=36 THEN id END"
SAFE_TOOL = "CASE WHEN tool IN ('clock.now','memory.search_count','reminder.local') THEN tool END"
SAFE_STATUS = "CASE WHEN " + TERMINAL + " THEN status END"
SAFE_FINISHED = ("CASE WHEN typeof(finished_at)='text' AND "
                 "length(CAST(finished_at AS BLOB))<=64 THEN finished_at END")
SAFE_FIELDS = ", ".join((SAFE_ID, SAFE_TOOL, SAFE_STATUS, SAFE_FINISHED))


def _canonical_timestamp(value):
    try:
        return type(value) is str and len(value)<=64 and due_text(value)==value
    except (ValueError, TypeError, OverflowError):
        return False


def _valid_event(task_id, tool, state, finished_at):
    return int(canonical_id(task_id) and tool in (*CONTROL_TOOLS, "reminder.local")
               and state in TERMINAL_STATES and _canonical_timestamp(finished_at))


def parse_notification_parameters(pairs):
    if len(pairs)>2 or len(dict(pairs))!=len(pairs):
        raise ValueError("Invalid AGENT notification query")
    query = dict(pairs)
    if set(query)-{"filter", "after"}:
        raise ValueError("Invalid AGENT notification query")
    scope, after = query.get("filter","all"), query.get("after")
    if scope not in FILTERS:
        raise ValueError("Invalid AGENT notification filter")
    if after is not None:
        if type(after) is not str or len(after)>128:
            raise ValueError("Invalid AGENT notification cursor")
        parts = after.split("|")
        if (len(parts)!=3 or parts[0]!=scope or
                not _canonical_timestamp(parts[1]) or not canonical_id(parts[2])):
            raise ValueError("Invalid AGENT notification cursor")
    return scope, after


def _notification_page_in_snapshot(db, version, scope, after, observed):
    """Same bounded metadata page inside an existing validated read snapshot."""
    result = {"available":version==DEPENDENCY_VERSION,
              "migration_required":version!=DEPENDENCY_VERSION,
              "schema_version":version, "filter":scope, "after":after,
              "next_after":None, "items":[], "observed_at":observed}
    if version != DEPENDENCY_VERSION:
        return result
    read_graph(db)
    # A corrupt NULL/noncanonical timestamp must not disappear behind
    # keyset predicates. Validate terminal metadata across all terminal rows
    # using only bounded fields, under the shared SQLite progress budget.
    # This is deliberately not a full verification of private payloads.
    db.create_function("valid_terminal_metadata",4,_valid_event,deterministic=True)
    if db.execute(f"""SELECT 1 FROM {TABLE}
        WHERE ({TERMINAL}) AND valid_terminal_metadata({SAFE_FIELDS})<>1 LIMIT 1""").fetchone():
        raise ServiceUnavailable("Invalid AGENT terminal metadata")
    params = {"limit":PAGE_SIZE+1}
    predicate = TERMINAL
    if scope!="all":
        predicate += " AND status=:scope"
        params["scope"] = scope
    if after is not None:
        _, timestamp, task_id = after.split("|")
        predicate += " AND (finished_at<:timestamp OR (finished_at=:timestamp AND id<:id))"
        params.update(timestamp=timestamp,id=task_id)
    rows = db.execute(f"""SELECT {SAFE_FIELDS} FROM {TABLE}
        WHERE {predicate} ORDER BY finished_at DESC,id DESC LIMIT :limit""", params).fetchall()
    items=[]
    for task_id, tool, state, finished_at in rows:
        if not _valid_event(task_id,tool,state,finished_at):
            raise ServiceUnavailable("Invalid AGENT terminal metadata")
        items.append({"event_key":f"{task_id}:{state}", "task_id":task_id,
                      "tool":tool, "status":state, "finished_at":finished_at})
    result["items"] = items[:PAGE_SIZE]
    if len(items)>PAGE_SIZE:
        last=result["items"][-1]
        result["next_after"]=f'{scope}|{last["finished_at"]}|{last["task_id"]}'
    return result


def notifications_page(path, protected=(), *, scope="all", after=None, now=None):
    scope, after = parse_notification_parameters([("filter",scope)] +
        ([("after",after)] if after is not None else []))
    observed = due_text(now)
    with _snapshot(path, protected) as (_, db, version):
        return _notification_page_in_snapshot(db, version, scope, after, observed)
