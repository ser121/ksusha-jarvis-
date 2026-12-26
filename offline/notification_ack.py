"""Explicit offline v3 terminal acknowledgement store; no API or delivery."""
import argparse
from contextlib import closing,contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
import uuid

from agent.dependency_graph import canonical_id
from agent.local_service import (canonical_queue,_check_path,_private_regular,_identity,
                                 require_separate_paths,protected_store_paths)
from agent.notifications import (_notification_page_in_snapshot,_canonical_timestamp,
                                 parse_notification_parameters,TERMINAL_STATES)
from agent.owner_status import _snapshot
from agent.queue_schema import DEPENDENCY_VERSION,_normalize,_objects
from agent.tasks import due_text
from backend.core_budget import configured_protected_paths,BUDGET_PATH

MAX_RECEIPTS=256
MAX_DB_BYTES=256*1024
MAX_JOURNAL_BYTES=512*1024
APPLICATION_ID=0x4B304143
SCHEMA_VERSION=1002
HEX=re.compile(r"[0-9a-f]{64}",re.ASCII)
NAME=re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}\.sqlite3",re.ASCII)
SOURCE="""CREATE TABLE acknowledgement_source (
 id INTEGER PRIMARY KEY CHECK(id=1), ledger_id TEXT NOT NULL,
 source_binding_sha256 TEXT NOT NULL, created_at TEXT NOT NULL
) STRICT"""
RECEIPTS="""CREATE TABLE acknowledgement_receipts (
 event_key TEXT PRIMARY KEY NOT NULL, task_id TEXT NOT NULL UNIQUE,
 finished_at TEXT NOT NULL, acknowledged_at TEXT NOT NULL
) STRICT"""
TRIGGERS={
 "ack_source_no_update":"CREATE TRIGGER ack_source_no_update BEFORE UPDATE ON acknowledgement_source BEGIN SELECT RAISE(ABORT,'immutable source'); END",
 "ack_source_no_delete":"CREATE TRIGGER ack_source_no_delete BEFORE DELETE ON acknowledgement_source BEGIN SELECT RAISE(ABORT,'immutable source'); END",
 "ack_source_no_replace":"""CREATE TRIGGER ack_source_no_replace BEFORE INSERT ON acknowledgement_source
 WHEN EXISTS(SELECT 1 FROM acknowledgement_source) BEGIN SELECT RAISE(ABORT,'immutable source'); END""",
 "ack_receipts_no_update":"CREATE TRIGGER ack_receipts_no_update BEFORE UPDATE ON acknowledgement_receipts BEGIN SELECT RAISE(ABORT,'immutable receipt'); END",
 "ack_receipts_no_delete":"CREATE TRIGGER ack_receipts_no_delete BEFORE DELETE ON acknowledgement_receipts BEGIN SELECT RAISE(ABORT,'immutable receipt'); END",
 "ack_receipts_no_replace":"""CREATE TRIGGER ack_receipts_no_replace BEFORE INSERT ON acknowledgement_receipts
 WHEN EXISTS(SELECT 1 FROM acknowledgement_receipts WHERE task_id=NEW.task_id OR event_key=NEW.event_key)
 BEGIN SELECT RAISE(ABORT,'immutable receipt'); END""",
}
DEFINITIONS={("table","acknowledgement_source"):SOURCE,("table","acknowledgement_receipts"):RECEIPTS,
             **{("trigger",name):sql for name,sql in TRIGGERS.items()}}


class AckRefused(ValueError):
    """Fixed safe refusal; never a source path or private task data."""


def fail(code):
    raise AckRefused(code)


def _paths(path):
    return (*protected_store_paths(path),Path(str(path)+".worker.lock"),Path(str(path)+".worker-status.json"),
            Path(str(path)+".ack.lock"))


def _protected():
    return (*configured_protected_paths(),*(_paths(BUDGET_PATH) if BUDGET_PATH else ()))


def _private_parent(path):
    parent=path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.geteuid() or stat.S_IMODE(parent.st_mode)!=0o700:
        fail("private_parent_required")


def _isolated_path(value,*,ledger=False):
    if os.name!="posix" or not isinstance(value,(str,Path)):fail("isolated_path_required")
    raw=str(value);path=Path(raw)
    if (len(raw)>1024 or any(ord(ch)<32 or ord(ch)==127 or 0xd800<=ord(ch)<=0xdfff for ch in raw)
            or not path.is_absolute() or path!=path.resolve()
            or path.is_relative_to(Path(__file__).resolve().parents[1]) or path.is_relative_to(Path("/data"))
            or (ledger and not NAME.fullmatch(path.name))):
        fail("isolated_path_required")
    _private_parent(path)
    return path


def _separate(queue,ledger):
    protected=_protected()
    if queue.parent==ledger.parent:fail("separate_ledger_directory_required")
    if any(queue.is_relative_to(Path(p).resolve().parent) or
           ledger.is_relative_to(Path(p).resolve().parent) for p in protected):
        fail("protected_directory")
    for item in _paths(queue):require_separate_paths(item,*protected,*_paths(ledger))
    for item in _paths(ledger):require_separate_paths(item,*protected)
    return protected


def _binding(queue,identity):
    value=json.dumps(["k01-v3-ack-source",str(queue),identity[0],identity[1]],ensure_ascii=True,
                     separators=(",",":")).encode("ascii")
    return hashlib.sha256(value).hexdigest()


def _event_key(value):
    if type(value) is not str or len(value)>64:fail("invalid_event_key")
    task,sep,state=value.partition(":")
    if not sep or not canonical_id(task) or state not in TERMINAL_STATES:fail("invalid_event_key")
    return task


def _stamp(value):
    if not _canonical_timestamp(value):fail("invalid_timestamp")
    return value


@contextmanager
def _ledger_lock(path,*,create=False):
    """One explicit private lock inode; never create incidentally or unlink."""
    import fcntl
    lock=Path(str(path)+".ack.lock")
    flags=os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC
    if create:flags|=os.O_CREAT|os.O_EXCL
    fd=os.open(lock,flags,0o600)
    try:
        info=os.fstat(fd)
        if not _private_regular(info) or info.st_size!=0:fail("invalid_ledger_lock")
        identity=_identity(info);_check_path(lock,identity)
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:fail("ledger_busy")
        _check_path(lock,identity)
        yield
        _check_path(lock,identity)
    finally:os.close(fd)


def _private_db(path):
    info=path.lstat()
    if not _private_regular(info) or not 100<=info.st_size<=MAX_DB_BYTES:fail("invalid_ledger_file")
    return _identity(info)


def _sidecars(path,*,allow_journal=False):
    for suffix in ("-wal","-shm"):
        if os.path.lexists(str(path)+suffix):fail("unsupported_ledger_sidecar")
    journal=Path(str(path)+"-journal")
    if os.path.lexists(journal):
        if not allow_journal:fail("unreviewed_ledger_journal")
        info=journal.lstat()
        if not _private_regular(info) or info.st_size>MAX_JOURNAL_BYTES:fail("invalid_ledger_journal")


def _guard_existing(path,identity,*,allow_journal=False):
    if _private_db(path)!=identity:fail("ledger_identity_changed")
    _private_parent(path);_sidecars(path,allow_journal=allow_journal)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    try:
        info=os.fstat(fd);header=os.read(fd,100)
        if (not _private_regular(info) or _identity(info)!=identity or len(header)!=100
                or header[:16]!=b"SQLite format 3\x00" or header[18:20]!=b"\x01\x01"
                or int.from_bytes(header[60:64],"big")!=SCHEMA_VERSION
                or int.from_bytes(header[68:72],"big")!=APPLICATION_ID):
            fail("invalid_ledger_header")
    finally:os.close(fd)


def _verify(db,binding):
    if (db.execute("PRAGMA application_id").fetchone()[0]!=APPLICATION_ID
            or db.execute("PRAGMA user_version").fetchone()[0]!=SCHEMA_VERSION
            or db.execute("PRAGMA journal_mode").fetchone()[0]!="delete"):
        fail("invalid_ledger_schema")
    objects=_objects(db)
    if set(objects)!=set(DEFINITIONS) or any(_normalize(objects[key][1])!=_normalize(sql) for key,sql in DEFINITIONS.items()):
        fail("invalid_ledger_schema")
    if db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:fail("invalid_ledger_integrity")
    source=db.execute("SELECT id,ledger_id,source_binding_sha256,created_at FROM acknowledgement_source LIMIT 2").fetchall()
    if (len(source)!=1 or source[0][0]!=1 or not canonical_id(source[0][1])
            or source[0][2]!=binding or not _canonical_timestamp(source[0][3])):
        fail("source_binding_mismatch")
    _,ledger_id,_,created=source[0]
    rows=db.execute("""SELECT event_key,task_id,finished_at,acknowledged_at
        FROM acknowledgement_receipts ORDER BY event_key LIMIT ?""",(MAX_RECEIPTS+1,)).fetchall()
    if len(rows)>MAX_RECEIPTS:fail("receipt_capacity_exceeded")
    records={};tasks=set()
    for key,task,finished,ack in rows:
        if (_event_key(key)!=task or task in tasks or not _canonical_timestamp(finished)
                or not _canonical_timestamp(ack) or ack<finished or ack<created):
            fail("invalid_ledger_receipt")
        tasks.add(task);records[key]={"event_key":key,"finished_at":finished,"acknowledged_at":ack}
    return ledger_id,created,records


@contextmanager
def _connection(path,*,write):
    identity=_private_db(path);_guard_existing(path,identity)
    with closing(sqlite3.connect(path.as_uri()+("?mode=rw" if write else "?mode=ro"),uri=True,timeout=2)) as db:
        deadline=time.monotonic()+2;steps=0
        def progress():
            nonlocal steps
            steps+=1000
            return int(steps>=2_000_000 or time.monotonic()>=deadline)
        db.set_progress_handler(progress,1000)
        if write:db.execute("PRAGMA synchronous=EXTRA")
        else:db.execute("PRAGMA query_only=ON")
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            _guard_existing(path,identity)
            yield db
            _guard_existing(path,identity,allow_journal=write)
        _guard_existing(path,identity)


def _flags():
    return {"queue_mutated":False,"delivery_attempted":False,"delivery_verified":False,
            "execution_enabled":False,"persisted":True}


def _exact_page(db,version,scope,after,observed):
    if version!=DEPENDENCY_VERSION:fail("existing_staged_v3_required")
    return _notification_page_in_snapshot(db,version,scope,after,observed)


def init_ledger(queue_path,ledger_path,*,confirm=False):
    if confirm is not True:fail("explicit_init_required")
    queue=_isolated_path(queue_path);ledger=_isolated_path(ledger_path,ledger=True)
    protected=_separate(queue,ledger);queue,identity=canonical_queue(queue)
    binding=_binding(queue,identity);now=due_text(None);ledger_id=str(uuid.uuid4())
    with _snapshot(queue,(*protected,*_paths(ledger))) as (_,db,version):
        _exact_page(db,version,"all",None,now)
        _check_path(queue,identity)
        if any(os.path.lexists(p) for p in _paths(ledger)):fail("new_ledger_required")
        with _ledger_lock(ledger,create=True):
            fd=os.open(ledger,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
            try:
                info=os.fstat(fd)
                if not _private_regular(info):fail("private_ledger_required")
                ledger_identity=_identity(info)
            finally:os.close(fd)
            if _identity(ledger.lstat())!=ledger_identity:fail("ledger_identity_changed")
            with closing(sqlite3.connect(ledger.as_uri()+"?mode=rw",uri=True,timeout=2)) as target:
                target.execute("PRAGMA journal_mode=DELETE")
                target.execute("PRAGMA synchronous=EXTRA")
                with target:
                    target.execute("BEGIN IMMEDIATE")
                    target.execute(SOURCE);target.execute(RECEIPTS)
                    for sql in TRIGGERS.values():target.execute(sql)
                    target.execute(f"PRAGMA application_id={APPLICATION_ID}")
                    target.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
                    target.execute("INSERT INTO acknowledgement_source VALUES(1,?,?,?)",(ledger_id,binding,now))
                    if _verify(target,binding)!=(ledger_id,now,{}):fail("invalid_ledger_schema")
                    _check_path(queue,identity)
                _guard_existing(ledger,ledger_identity)
            parentfd=os.open(ledger.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
            try:os.fsync(parentfd)
            finally:os.close(parentfd)
    return {"status":"initialized","ledger_id":ledger_id,"receipt_count":0,**_flags()}


def acknowledge(queue_path,ledger_path,event_key,finished_at,*,confirm=False,scope="all",after=None):
    if confirm is not True:fail("explicit_ack_required")
    task=_event_key(event_key);finished_at=_stamp(finished_at)
    scope,after=parse_notification_parameters([("filter",scope)]+([("after",after)] if after is not None else []))
    queue=_isolated_path(queue_path);ledger=_isolated_path(ledger_path,ledger=True)
    protected=_separate(queue,ledger);queue,identity=canonical_queue(queue);binding=_binding(queue,identity)
    now=due_text(None)
    # The actual feed snapshot stays open across the separate ledger commit.
    with _ledger_lock(ledger):
        with _snapshot(queue,(*protected,*_paths(ledger))) as (_,source,version):
            page=_exact_page(source,version,scope,after,now)
            if not any(row["event_key"]==event_key and row["finished_at"]==finished_at for row in page["items"]):
                fail("exact_terminal_event_not_observed")
            with _connection(ledger,write=True) as db:
                ledger_id,created,rows=_verify(db,binding)
                if now<finished_at or now<created or any(now<row["acknowledged_at"] for row in rows.values()):
                    fail("acknowledgement_clock_invalid")
                current=rows.get(event_key)
                if current is not None:
                    if current["finished_at"]!=finished_at:fail("terminal_identity_conflict")
                    receipt=current;state="already_acknowledged"
                else:
                    if any(_event_key(key)==task for key in rows):fail("terminal_identity_conflict")
                    if len(rows)>=MAX_RECEIPTS:fail("receipt_capacity_exceeded")
                    db.execute("INSERT INTO acknowledgement_receipts VALUES(?,?,?,?)",(event_key,task,finished_at,now))
                    receipt={"event_key":event_key,"finished_at":finished_at,"acknowledged_at":now}
                    if _verify(db,binding)!=(ledger_id,created,{**rows,event_key:receipt}):fail("ledger_write_conflict")
                    state="acknowledged"
                _check_path(queue,identity);_separate(queue,ledger)
    return {"status":state,"ledger_id":ledger_id,"receipt":receipt,**_flags()}


def inspect_ledger(queue_path,ledger_path,*,confirm=False):
    if confirm is not True:fail("explicit_read_required")
    queue=_isolated_path(queue_path);ledger=_isolated_path(ledger_path,ledger=True)
    protected=_separate(queue,ledger);queue,identity=canonical_queue(queue);binding=_binding(queue,identity)
    with _ledger_lock(ledger):
        with _snapshot(queue,(*protected,*_paths(ledger))) as (_,source,version):
            _exact_page(source,version,"all",None,due_text(None))
            with _connection(ledger,write=False) as db:
                ledger_id,created,rows=_verify(db,binding)
                _check_path(queue,identity)
    return {"status":"stored_acknowledgements","ledger_id":ledger_id,"created_at":created,
            "receipt_count":len(rows),"receipts":list(rows.values()),**_flags()}


class _Parser(argparse.ArgumentParser):
    def error(self,message):self.exit(2,"Notification acknowledgement refused: invalid_cli_arguments\n")


def main():
    parser=_Parser(prog="python -m offline.notification_ack",description=__doc__,allow_abbrev=False)
    parser.add_argument("action",choices=("init","ack","inspect"))
    parser.add_argument("--queue",required=True);parser.add_argument("--ledger",required=True)
    parser.add_argument("--confirm-init",action="store_true");parser.add_argument("--confirm-ack",action="store_true")
    parser.add_argument("--confirm-read",action="store_true")
    parser.add_argument("--event-key");parser.add_argument("--finished-at")
    parser.add_argument("--filter");parser.add_argument("--after")
    args=parser.parse_args()
    try:
        flags=(args.confirm_init,args.confirm_ack,args.confirm_read)
        extra=(args.event_key,args.finished_at,args.filter,args.after)
        if args.action=="init" and flags==(True,False,False) and all(v is None for v in extra):
            result=init_ledger(args.queue,args.ledger,confirm=True)
        elif args.action=="ack" and flags==(False,True,False):
            result=acknowledge(args.queue,args.ledger,args.event_key,args.finished_at,confirm=True,
                               scope=args.filter if args.filter is not None else "all",after=args.after)
        elif args.action=="inspect" and flags==(False,False,True) and all(v is None for v in extra):
            result=inspect_ledger(args.queue,args.ledger,confirm=True)
        else:fail("explicit_action_required")
    except AckRefused as error:parser.exit(2,"Notification acknowledgement refused: "+error.args[0]+"\n")
    except (OSError,ValueError,TypeError,RuntimeError,sqlite3.Error,RecursionError,OverflowError):
        parser.exit(2,"Notification acknowledgement refused: local_storage_unavailable\n")
    print(json.dumps(result,ensure_ascii=True,sort_keys=True,separators=(",",":")))


if __name__=="__main__":
    main()
