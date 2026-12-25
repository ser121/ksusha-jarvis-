"""Small, bounded dependency DAG for already-authorized local read-only jobs."""
from collections import defaultdict, deque
import uuid

from agent.queue_schema import (CONTROL_TOOLS, DEPENDENCY_TASK_TABLE, DEPENDENCY_TABLE,
                                PLAN_TASK_TABLE, PLAN_DEPENDENCY_TABLE, PLAN_RUNTIME_TASK_TABLE, PLAN_RUNTIME_DEPENDENCY_TABLE)

MAX_PREDECESSORS = 8
MAX_EDGES = 1000
STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")


def canonical_id(value):
    if type(value) is not str or len(value) != 36:
        return False
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


def dependency_state(predecessors):
    statuses = {row["status"] for row in predecessors}
    if statuses & {"failed","cancelled"}:
        return "blocked"
    return "waiting" if statuses - {"succeeded"} else "ready"


def read_graph(connection, *, plan_ledger=False, plan_runtime=False):
    """Validate all edges and endpoint states, then check DAG iteratively.

    Limit the materialized rows even on a malformed/corrupt database; no
    recursive SQL or unbounded graph traversal. Caller holds its transaction.
    """
    task_table = PLAN_RUNTIME_TASK_TABLE if plan_runtime else PLAN_TASK_TABLE if plan_ledger else DEPENDENCY_TASK_TABLE
    edge_table = PLAN_RUNTIME_DEPENDENCY_TABLE if plan_runtime else PLAN_DEPENDENCY_TABLE if plan_ledger else DEPENDENCY_TABLE
    rows = connection.execute(f"""
        SELECT CASE WHEN length(CAST(d.task_id AS BLOB))=36 THEN d.task_id END,
               CASE WHEN length(CAST(d.predecessor_id AS BLOB))=36 THEN d.predecessor_id END,
               CASE WHEN t.tool IN ('clock.now','memory.search_count') THEN t.tool END,
               CASE WHEN t.status IN ('queued','running','succeeded','failed','cancelled') THEN t.status END,
               CASE WHEN p.tool IN ('clock.now','memory.search_count') THEN p.tool END,
               CASE WHEN p.status IN ('queued','running','succeeded','failed','cancelled') THEN p.status END
        FROM {edge_table} d
        LEFT JOIN {task_table} t ON t.id=d.task_id
        LEFT JOIN {task_table} p ON p.id=d.predecessor_id
        ORDER BY d.task_id,d.predecessor_id LIMIT ?
    """, (MAX_EDGES+1,)).fetchall()
    if len(rows) > MAX_EDGES:
        raise ValueError("AGENT dependency edge limit exceeded")
    graph = {}
    targets = {}
    indegree, reverse = defaultdict(int), defaultdict(list)
    seen = set()
    for task, predecessor, tool, status, ptool, pstatus in rows:
        if (not canonical_id(task) or not canonical_id(predecessor) or task == predecessor or
                (task,predecessor) in seen or tool not in CONTROL_TOOLS or ptool not in CONTROL_TOOLS or
                status not in STATUSES or pstatus not in STATUSES):
            raise ValueError("Invalid AGENT dependency endpoint")
        seen.add((task,predecessor))
        tasks = graph.setdefault(task, [])
        tasks.append({"id":predecessor,"status":pstatus})
        if len(tasks) > MAX_PREDECESSORS:
            raise ValueError("AGENT predecessor limit exceeded")
        if status in ("running","succeeded") and pstatus != "succeeded":
            raise ValueError("AGENT dependency was not satisfied before claim")
        targets[task] = status
        indegree[task] += 1
        indegree.setdefault(predecessor,0)
        reverse[predecessor].append(task)
    ready = deque(node for node,count in indegree.items() if count==0)
    visited = 0
    while ready:
        node = ready.popleft()
        visited += 1
        for successor in reverse[node]:
            indegree[successor] -= 1
            if indegree[successor] == 0:
                ready.append(successor)
    if visited != len(indegree):
        raise ValueError("AGENT dependencies contain a cycle")
    counts = {"edge_count":len(rows),"dependent_tasks":len(graph),"queued_waiting":0,"queued_blocked":0}
    for task, predecessors in graph.items():
        state = dependency_state(predecessors)
        if targets[task]=="queued" and state!="ready":
            counts["queued_"+state] += 1
    return graph, counts
