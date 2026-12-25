"""Opt-in bounded local runner; not a deployed service or push notification."""
from dataclasses import dataclass
import signal
import threading
import time
from typing import Callable


@dataclass(frozen=True)
class ScheduleReport:
    ticks: int
    completed: int
    idle: int
    stopped: bool


def validate_schedule(interval_seconds, max_ticks):
    if (type(interval_seconds) is not int or not 5<=interval_seconds<=120
            or type(max_ticks) is not int or not 1<=max_ticks<=120
            or interval_seconds*max_ticks>3600):
        raise ValueError("Scheduler interval/tick bounds invalid")


def run_bounded(store,registry,*,interval_seconds=15,max_ticks=60,
                stop=None,on_result: Callable|None=None,clock=time.monotonic):
    """At most one allowed due task per tick; finish current work before stop.

    No retries for failed/running tasks, no network/tool expansion. The caller
    chooses a trusted local registry and explicitly starts the runner.
    """
    validate_schedule(interval_seconds,max_ticks)
    stop=stop if stop is not None else threading.Event()
    ticks=completed=idle=0
    deadline=clock()+interval_seconds*max_ticks
    for step in range(max_ticks):
        if stop.is_set() or clock()>=deadline:break
        task=store.run_one(registry)
        ticks+=1
        if task is None:idle+=1
        else:completed+=1
        if on_result is not None:
            on_result({"task_id":task["id"],"status":task["status"]} if task else {"status":"idle"})
        remaining=deadline-clock()
        if step+1<max_ticks and (remaining<=0 or stop.wait(min(interval_seconds,remaining))):break
    return ScheduleReport(ticks,completed,idle,stop.is_set())


def install_stop_handlers(stop):
    def handle(_signum,_frame):
        stop.set()
    signal.signal(signal.SIGINT,handle)
    signal.signal(signal.SIGTERM,handle)
