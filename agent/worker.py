"""Explicit local AGENT runner; nothing is installed or auto-started."""
import argparse
import json
from dataclasses import asdict
import threading
from pathlib import Path

from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from agent.bounded_scheduler import run_bounded, validate_schedule, install_stop_handlers
from agent.local_service import (ServiceUnavailable, automatic_worker_lock, canonical_queue,
                                 require_separate_store,
                                 run_local_service, service_status, validate_service_interval)
from backend.config import AGENT_DB_PATH, MEMORY_DB_PATH, MEMORY_LEGACY_JSON_PATH, SESSION_DB_PATH


def open_task_store(path, memory_db, legacy_json, session_db=None):
    queue = Path(path)
    protected = (memory_db, legacy_json, SESSION_DB_PATH if session_db is None else session_db)
    require_separate_store(queue, *protected)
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
    modes.add_argument("--serve", action="store_true", help="Explicit local v3 worker until stopped")
    modes.add_argument("--status", action="store_true", help="Read minimal local service heartbeat; does not execute")
    parser.add_argument("--interval",type=int,default=15)
    parser.add_argument("--ticks",type=int,default=None)
    parser.add_argument("--confirm-local-worker",action="store_true")
    args = parser.parse_args()
    ticks = args.ticks if args.ticks is not None else 60
    if args.poll or args.serve:
        if not args.confirm_local_worker:
            parser.error(("--poll" if args.poll else "--serve") + " requires --confirm-local-worker")
        try:
            if args.poll:
                validate_schedule(args.interval,ticks)
            else:
                if args.ticks is not None:
                    parser.error("--ticks is only for the bounded runner, not --serve")
                validate_service_interval(args.interval)
        except ValueError as error:
            parser.error(str(error))
    protected = (MEMORY_DB_PATH, MEMORY_LEGACY_JSON_PATH, SESSION_DB_PATH)
    try:
        if args.status:
            print(json.dumps(service_status(AGENT_DB_PATH, protected) or {"status":"not_started"}))
            return
        registry=owner_registry()
        if args.serve:
            stop=threading.Event()
            install_stop_handlers(stop)
            report=run_local_service(AGENT_DB_PATH,registry,protected=protected,
                                     interval_seconds=args.interval,stop=stop)
            print(json.dumps({"local_service":report}),flush=True)
            return
        store=open_task_store(AGENT_DB_PATH,*protected)
        if args.once:
            task=store.run_one(registry)
            # Only state/id, never private arguments or results.
            print(json.dumps({"task_id":task["id"],"status":task["status"]} if task else {"status":"idle"}))
        else:
            stop=threading.Event()
            install_stop_handlers(stop)
            queue,_=canonical_queue(store.path)
            with automatic_worker_lock(queue, protected):
                report=run_bounded(store,registry,interval_seconds=args.interval,max_ticks=ticks,stop=stop,
                                   on_result=lambda item:print(json.dumps(item),flush=True))
            print(json.dumps({"bounded_scheduler":asdict(report)}))
    except ServiceUnavailable as error:
        parser.exit(1,str(error)+"\n")
    except Exception:
        parser.exit(1,"AGENT worker unavailable; no automatic retry\n")


if __name__ == "__main__":
    main()
