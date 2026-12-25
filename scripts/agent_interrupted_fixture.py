"""Synthetic release rehearsal only. Claim a disposable, never-executed task.

There is no worker process to terminate and no tool/provider invocation.
Run only on the newly staged synthetic AGENT v3 test database.
"""
from datetime import datetime,timedelta,timezone
from pathlib import Path
import sys
from agent.tasks import TaskStore

INTERRUPTED_QUERY = "release-agent-interrupted-fixture"
TARGET_QUERY = "release-agent-target-fixture"
PREDECESSOR_QUERY = "release-agent-predecessor-fixture"


def seed_interrupted(path):
    store=TaskStore(path)
    if store.version!=3:
        raise ValueError("Synthetic v3 staging required")
    rows=store.list(limit=100)
    for query in (TARGET_QUERY,PREDECESSOR_QUERY):
        matches=[row for row in rows if row["tool"]=="memory.search_count" and row["arguments"]=={"query":query}]
        if len(matches)!=1 or matches[0]["status"]!="queued" or not matches[0]["paused"]:
            raise ValueError("Synthetic paused release fixtures required")
    if any(row["arguments"]=={"query":INTERRUPTED_QUERY} for row in rows):
        raise ValueError("Synthetic interruption already staged")
    now=datetime.now(timezone.utc)
    instant=now-timedelta(minutes=20)
    fixture=store.schedule("memory.search_count",{"query":INTERRUPTED_QUERY},instant-timedelta(minutes=1),now=instant)
    claim=store.claim_due(now=instant)
    if claim is None or claim["id"]!=fixture["id"] or claim["status"]!="running":
        raise RuntimeError("Unexpected synthetic claim")
    # Leave only the synthetic claim as running. Nothing has executed;
    # next boot exercises owner-confirmed resolution through actual HTTP.
    return fixture["id"]


if __name__=="__main__":
    if len(sys.argv)!=3 or sys.argv[1]!="--synthetic-only" or Path(sys.argv[2]).name!="agent-v3.sqlite3":
        raise SystemExit("Use only --synthetic-only <isolated>/agent-v3.sqlite3")
    seed_interrupted(Path(sys.argv[2]))
    print("K-01 isolated interrupted fixture: claim only; no worker/tool execution")
