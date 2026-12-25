"""Explicit one-task runner. Not installed or started as a background service."""
import argparse
import json
from dataclasses import asdict
import threading
from pathlib import Path

from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from agent.bounded_scheduler import run_bounded, validate_schedule, install_stop_handlers
from backend.config import AGENT_DB_PATH, MEMORY_DB_PATH, MEMORY_LEGACY_JSON_PATH


def open_task_store(path, memory_db, legacy_json):
    queue = Path(path)
    for protected in (Path(memory_db), Path(legacy_json)):
        if queue.resolve() == protected.resolve() or (
            queue.exists() and protected.exists() and queue.samefile(protected)
        ):
            raise ValueError("AGENT database must be separate from MEMORY data")
    return TaskStore(queue)


def owner_registry():
    # Delay import until a memory tool actually runs; retain the API guard and
    # fixed owner profile. No caller-supplied profile or raw SQL is accepted.
    def search_count(query):
        from backend.main import get_memory_store, MEMORY_PROFILE_ID
        return len(get_memory_store().search_items(MEMORY_PROFILE_ID, query, include_shared=False, limit=100))
    return ToolRegistry(search_count)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--once", action="store_true", help="Run at most one due task")
    modes.add_argument("--poll", action="store_true", help="Explicit bounded local runner (not a service)")
    parser.add_argument("--interval",type=int,default=15)
    parser.add_argument("--ticks",type=int,default=60)
    parser.add_argument("--confirm-local-worker",action="store_true")
    args = parser.parse_args()
    if args.poll:
        if not args.confirm_local_worker:parser.error("--poll requires --confirm-local-worker")
        try:validate_schedule(args.interval,args.ticks)
        except ValueError as error:parser.error(str(error))
    store=open_task_store(AGENT_DB_PATH,MEMORY_DB_PATH,MEMORY_LEGACY_JSON_PATH)
    registry=owner_registry()
    if args.once:
        task=store.run_one(registry)
        # Only state/id, never private arguments or results.
        print(json.dumps({"task_id":task["id"],"status":task["status"]} if task else {"status":"idle"}))
    else:
        stop=threading.Event();install_stop_handlers(stop)
        report=run_bounded(store,registry,interval_seconds=args.interval,max_ticks=args.ticks,stop=stop,
                           on_result=lambda item:print(json.dumps(item),flush=True))
        print(json.dumps({"bounded_scheduler":asdict(report)}))


if __name__ == "__main__":
    main()
