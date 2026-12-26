"""Finite explicit local scheduler for one previously activated staged v5 plan."""
import argparse
import json
import sqlite3
import threading
import time

from agent.bounded_scheduler import validate_schedule,install_stop_handlers
from agent.local_service import _check_path
from agent.plan_ledger import MAP_TABLE
from agent.plan_runtime import (RuntimeConflict,TASK,_exact,_protected,_standalone,
                                _transaction,offline_memory_registry,run_plan)
from agent.tools import ToolRegistry


def schedule_plan(path,pid,digest,*,confirm=False,interval_seconds=15,max_ticks=8,
                  memory_copy=None,stop=None):
    """Run at most one existing eligible step per tick; no auto activation/retry.

    No long-held service lock: each tick uses run_plan's existing nonblocking
    POSIX worker lock, never nests it. A competing active tick refuses the
    schedule rather than waiting/retrying. Operator-owned files must remain
    isolated and stable throughout this bounded session.
    """
    if confirm is not True:
        raise RuntimeConflict("Explicit local scheduler confirmation required")
    validate_schedule(interval_seconds,max_ticks)
    from backend import config
    # The scheduler is an offline operator path, not a way to run against an
    # HTTP-configured staged copy, even when that bridge is disabled.
    configured=tuple(x for x in (config.AGENT_PLAN_RUNTIME_PATH,
        config.AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH) if x)
    protected=(*configured,*((memory_copy,) if memory_copy else ()))
    queue,identity=_standalone(path,protected=_protected(protected))
    with _transaction(queue,identity,write=False) as db:
        _exact(db,pid,digest,activated=True)
        needs_memory=db.execute(f"""SELECT 1 FROM {MAP_TABLE} m JOIN {TASK} t ON t.id=m.task_id
            WHERE m.plan_id=? AND t.tool='memory.search_count' LIMIT 1""",(pid,)).fetchone() is not None
    if needs_memory and not memory_copy:
        raise RuntimeConflict("Explicit verified offline memory copy required")
    memory=memory_identity=None
    if memory_copy:
        memory,memory_identity=_standalone(memory_copy,version=None,
            protected=_protected((*configured,queue)))
        registry=offline_memory_registry(memory,queue)
        protected=(*configured,memory)
    else:
        registry=ToolRegistry()
    stop=stop if stop is not None else threading.Event()
    ticks=succeeded=failed=idle=0
    deadline=time.monotonic()+interval_seconds*max_ticks
    for _ in range(max_ticks):
        if stop.is_set() or time.monotonic()>=deadline:
            break
        _check_path(queue,identity)
        if memory is not None:
            _check_path(memory,memory_identity)
        report=run_plan(queue,pid,digest,registry,confirm=True,max_ticks=1,protected=protected)
        ticks+=1
        if not report["events"]:
            idle+=1
        elif report["events"][0]["status"]=="succeeded":
            succeeded+=1
        else:
            failed+=1
        # The current claim finishes durably before SIGTERM stops further
        # polling. No wait after the last permitted tick.
        remaining=deadline-time.monotonic()
        if ticks<max_ticks and (remaining<=0 or stop.wait(min(interval_seconds,remaining))):
            break
    return {"plan_id":pid,"ticks":ticks,"succeeded":succeeded,"failed":failed,
            "idle":idle,"stopped":stop.is_set(),"execution_bounded":True}


class _SchedulerParser(argparse.ArgumentParser):
    def error(self,message):
        self.exit(2,"AGENT staged scheduler refused: invalid_cli_arguments.\n")


def main():
    parser=_SchedulerParser(prog="python -m agent.plan_scheduler",description=__doc__,allow_abbrev=False)
    parser.add_argument("--queue",required=True)
    parser.add_argument("--plan-id",required=True)
    parser.add_argument("--intent-sha256",required=True)
    parser.add_argument("--confirm-local-scheduler",action="store_true")
    parser.add_argument("--interval-seconds",type=int,required=True)
    parser.add_argument("--max-ticks",type=int,required=True)
    parser.add_argument("--memory-copy")
    args=parser.parse_args()
    stop=threading.Event()
    install_stop_handlers(stop)
    try:
        report=schedule_plan(args.queue,args.plan_id,args.intent_sha256,
            confirm=args.confirm_local_scheduler,interval_seconds=args.interval_seconds,
            max_ticks=args.max_ticks,memory_copy=args.memory_copy,stop=stop)
    except (OSError,ValueError,TypeError,sqlite3.Error,RecursionError,RuntimeError):
        parser.exit(1,"AGENT staged scheduler refused; no automatic retry.\n")
    print(json.dumps(report,sort_keys=True))


if __name__=="__main__":
    main()
