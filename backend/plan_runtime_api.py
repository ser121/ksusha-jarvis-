"""Default-off, owner-confirmed bridge to a separate existing staged v5 copy.

No ordinary TaskStore, migration, worker install, provider, or caller paths.
"""
from contextlib import contextmanager
import os
import sqlite3
import threading

from agent.plan_runtime import (RuntimeConflict, _protected, _standalone, _transaction,
    activate_plan, inspect_plan, offline_memory_registry, run_plan, plan_terminal_report)
from agent.local_service import _check_path, _companions, _validate_private_file
from agent.tools import ToolRegistry

MODES=("observe","confirmed")
MAX_COPY_BYTES=64*1024*1024
_gate=threading.BoundedSemaphore(1)


class RuntimeAPIUnavailable(ValueError): pass
class RuntimeAPIForbidden(ValueError): pass
class RuntimeAPIConflict(ValueError): pass
class RuntimeAPIBusy(ValueError): pass


def require_mode(mode, action):
    if mode not in MODES:
        raise RuntimeAPIUnavailable("Staged plan runtime unavailable")
    if action in ("activate","run-one") and mode!="confirmed":
        raise RuntimeAPIForbidden("Staged plan runtime is observation-only")


@contextmanager
def _operation():
    if not _gate.acquire(blocking=False):
        raise RuntimeAPIBusy("Staged plan runtime busy")
    try:
        yield
    finally:
        _gate.release()


def _bounded_copy(path,identity):
    _check_path(path,identity)
    if path.stat().st_size>MAX_COPY_BYTES:
        raise RuntimeAPIUnavailable("Staged plan runtime copy exceeds bound")
    _check_path(path,identity)


def _prepare(path,memory_copy,protected):
    """Read-only preflight; verify exact schema and any optional offline memory."""
    if type(path) is not str or not path or type(memory_copy) is not str:
        raise RuntimeAPIUnavailable("Staged plan runtime unavailable")
    # Include the ordinary AGENT lock/status companion names in both directions;
    # neither staged copy can occupy a real worker companion. SQLite sidecars
    # are checked by the existing separate-store guard.
    def related(value):
        return (value,str(value)+".worker.lock",str(value)+".worker-status.json")
    ordinary=tuple(item for value in protected for item in related(value))
    runtime_protected=(*ordinary,*(related(memory_copy) if memory_copy else ()))
    try:
        queue,identity=_standalone(path,protected=_protected(runtime_protected))
        _bounded_copy(queue,identity)
        lock,status=_companions(queue,_protected(runtime_protected))
        if os.path.lexists(status):
            raise RuntimeAPIUnavailable("Unexpected staged runtime status companion")
        if os.path.lexists(lock):
            _validate_private_file(lock)
        with _transaction(queue,identity,write=False):
            pass
        memory=None
        if memory_copy:
            candidate,mem_identity=_standalone(memory_copy,version=None,
                                                protected=_protected((*ordinary,*related(queue))))
            _bounded_copy(candidate,mem_identity)
            if any(os.path.lexists(str(candidate)+suffix) for suffix in
                   ("-wal","-shm","-journal",".worker.lock",".worker-status.json")):
                raise RuntimeAPIUnavailable("Offline memory copy has unexpected companions")
            # Guard checks include the exact main-module paths passed above,
            # even if they differ from backend.config defaults in tests.
            memory=offline_memory_registry(candidate,queue)
        return queue, (memory or ToolRegistry()), runtime_protected
    except (ValueError,TypeError,OSError,sqlite3.Error,OverflowError,RecursionError):
        raise RuntimeAPIUnavailable("Staged plan runtime unavailable") from None


def runtime_capabilities(mode,path,memory_copy,protected):
    enabled=mode in MODES
    result={"mode":mode if mode in ("disabled",*MODES) else "invalid",
            "enabled":enabled,"available":False,"schema_version":None,
            "execution_enabled":False,"memory_count_available":False,"max_run_ticks":0}
    if not enabled:
        # Even a supplied path is not opened in disabled or invalid mode.
        return result
    with _operation():
        try:
            _prepare(path,memory_copy,protected)
        except RuntimeAPIUnavailable:
            return result
        result.update(available=True,schema_version=5,execution_enabled=mode=="confirmed",
                      memory_count_available=bool(memory_copy),max_run_ticks=1 if mode=="confirmed" else 0)
        return result


def runtime_action(mode,path,memory_copy,protected,action,pid,digest,*,confirmed=False):
    require_mode(mode,action)
    if action in ("activate","run-one") and confirmed is not True:
        raise RuntimeAPIConflict("Explicit action confirmation required")
    with _operation():
        queue,registry,protected=_prepare(path,memory_copy,protected)
        try:
            if action=="status":
                return inspect_plan(queue,pid,digest,protected=protected)
            if action=="report":
                return plan_terminal_report(queue,pid,digest,protected=protected)
            if action=="activate":
                return activate_plan(queue,pid,digest,confirm=True,protected=protected)
            if action=="run-one":
                return run_plan(queue,pid,digest,registry,confirm=True,max_ticks=1,protected=protected)
            raise RuntimeAPIConflict("Unsupported staged runtime action")
        except RuntimeConflict:
            raise RuntimeAPIConflict("Staged plan operation refused") from None
        except (ValueError,TypeError,OSError,sqlite3.Error,OverflowError,RecursionError):
            raise RuntimeAPIUnavailable("Staged plan runtime unavailable") from None
