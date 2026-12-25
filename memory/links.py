"""Owner-confirmed related-record links; never created by inference or startup."""
import argparse
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import uuid

from memory.folder_schema import FOLDER_SCHEMA_VERSION, MAX_REVISION
from memory.folders import MAX_LIST_LIMIT, _check_page, _check_revision, _audit, FolderStore
from memory.link_schema import (
    LINK_SCHEMA_VERSION, LINK_COMPATIBLE_VERSIONS, LINK_TABLES, LINK_SCHEMA_STATEMENTS,
    MAX_LINKS_PER_OWNER, tables_for_version, valid_record_id, valid_link_id,
)
from memory.sqlite_store import MemoryStore, _database, utc_now


class LinkUnavailable(ValueError):
    pass


class LinkConflict(ValueError):
    pass


def create_link_staging(source, destination):
    """Explicit v2 -> NEW v3 copy; source read-only, no overwrite or live migration."""
    from memory.recovery import _online_snapshot
    source, destination = Path(source), Path(destination)
    if source.resolve()==destination.resolve() or source.is_symlink() or not source.is_file():
        raise ValueError("Expected distinct regular input and new staging database")
    if destination.exists() or destination.is_symlink() or any(
        Path(str(destination)+suffix).exists() or Path(str(destination)+suffix).is_symlink()
        for suffix in ("-wal","-shm","-journal")
    ):
        raise ValueError("Staging destination must be new")
    if MemoryStore.verify_backup(source)["schema_version"] != FOLDER_SCHEMA_VERSION:
        raise ValueError("Link staging requires an existing v2 source database")
    before=_online_snapshot(source,destination)
    if before["schema_version"]!=FOLDER_SCHEMA_VERSION:
        raise ValueError("Staging snapshot schema changed")
    with _database(destination) as c:
        c.execute("BEGIN IMMEDIATE")
        for statement in LINK_SCHEMA_STATEMENTS:
            c.execute(statement)
        c.execute("PRAGMA user_version=3")
    result=MemoryStore.verify_backup(destination)
    if result["schema_version"]!=LINK_SCHEMA_VERSION or any(
        result["row_counts"][key]!=count for key,count in before["row_counts"].items()
    ) or any(result["row_counts"][key]!=0 for key in LINK_TABLES):
        raise ValueError("Staging link migration changed original rows")
    return result


@contextmanager
def _link_db(path):
    if path.is_symlink() or not path.is_file():
        raise LinkUnavailable("Links unavailable")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True,timeout=5)) as c:
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        if c.execute("PRAGMA user_version").fetchone()[0] not in LINK_COMPATIBLE_VERSIONS:
            raise LinkUnavailable("Links unavailable")
        with c:
            yield c


class LinkStore:
    """Symmetric, unique pair; durable archive/restore. Only authorized owner IDs."""
    def __init__(self,path):
        self.path=Path(path)
        if not self.path.is_file() or self.path.is_symlink():
            raise LinkUnavailable("Links unavailable")
        with closing(sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True)) as c:
            version=c.execute("PRAGMA user_version").fetchone()[0]
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if version not in LINK_COMPATIBLE_VERSIONS or tables!=tables_for_version(version):
            raise LinkUnavailable("Links unavailable")

    @staticmethod
    def _active_item(c,owner,item_id):
        if not valid_record_id(item_id):
            raise ValueError("Invalid record ID")
        if not c.execute("SELECT 1 FROM memory_items WHERE profile_id=? AND id=? AND status='active'",
                         (owner,item_id)).fetchone():
            raise KeyError("Record not found")

    @staticmethod
    def _link(c,owner,link_id):
        if not valid_link_id(link_id):
            raise ValueError("Invalid link ID")
        row=c.execute("SELECT * FROM memory_links WHERE profile_id=? AND id=?",(owner,link_id)).fetchone()
        if row is None:
            raise KeyError("Link not found")
        return row

    @staticmethod
    def _view(row):
        return {key:row[key] for key in ("id","item_a","item_b","status","revision","created_at","updated_at")}

    def create(self,owner,item_a,item_b):
        if not valid_record_id(item_a) or not valid_record_id(item_b) or item_a==item_b:
            raise ValueError("Invalid related record pair")
        a,b=sorted((item_a,item_b))
        with _link_db(self.path) as c:
            c.execute("BEGIN IMMEDIATE")
            self._active_item(c,owner,a);self._active_item(c,owner,b)
            if c.execute("SELECT 1 FROM memory_links WHERE profile_id=? AND item_a=? AND item_b=?",(owner,a,b)).fetchone():
                raise LinkConflict("Link already exists; use archive or restore")
            if c.execute("SELECT count(*) FROM memory_links WHERE profile_id=?",(owner,)).fetchone()[0]>=MAX_LINKS_PER_OWNER:
                raise LinkConflict("Link limit exceeded")
            link_id=str(uuid.uuid4());now=utc_now()
            try:
                c.execute("INSERT INTO memory_links(id,profile_id,item_a,item_b,status,revision,created_at,updated_at) VALUES(?,?,?,?,'active',0,?,?)",
                          (link_id,owner,a,b,now,now))
            except sqlite3.IntegrityError:
                raise LinkConflict("Link conflict") from None
            _audit(c,owner,"link_create","memory_link",link_id,{"revision":0})
            return self._view(self._link(c,owner,link_id))

    def set_status(self,owner,link_id,expected_revision,status):
        _check_revision(expected_revision)
        if status not in ("active","archived"):
            raise ValueError("Invalid link status")
        with _link_db(self.path) as c:
            c.execute("BEGIN IMMEDIATE");row=self._link(c,owner,link_id)
            if row["revision"]!=expected_revision or expected_revision>=MAX_REVISION or row["status"]==status:
                raise LinkConflict("Link revision or status conflict")
            if status=="active":
                self._active_item(c,owner,row["item_a"]);self._active_item(c,owner,row["item_b"])
            c.execute("UPDATE memory_links SET status=?,revision=revision+1,updated_at=? WHERE profile_id=? AND id=? AND revision=?",
                      (status,utc_now(),owner,link_id,expected_revision))
            _audit(c,owner,"link_restore" if status=="active" else "link_archive","memory_link",link_id,{"revision":expected_revision+1})
            return self._view(self._link(c,owner,link_id))

    def list(self,owner,item_id,status="active",offset=0,limit=MAX_LIST_LIMIT):
        _check_page(offset,limit)
        if status not in ("active","archived"):
            raise ValueError("Invalid link status")
        with _link_db(self.path) as c:
            c.execute("BEGIN");self._active_item(c,owner,item_id)
            # Both endpoints must still be active and owned. Archiving an
            # endpoint hides the relation from navigation but never deletes it.
            scope="""FROM memory_links l
                JOIN memory_items m ON m.profile_id=l.profile_id
                  AND m.id=CASE WHEN l.item_a=? THEN l.item_b ELSE l.item_a END
                WHERE l.profile_id=? AND (l.item_a=? OR l.item_b=?)
                  AND l.status=? AND m.status='active'"""
            args=(item_id,owner,item_id,item_id,status)
            total=c.execute("SELECT count(*) "+scope,args).fetchone()[0]
            rows=c.execute("SELECT l.*,m.id AS related_id,m.item_type AS related_type,"
                           "substr(m.title,1,160) AS related_title "+scope+
                           " ORDER BY l.updated_at DESC,l.id LIMIT ? OFFSET ?",(*args,limit,offset)).fetchall()
            items=[{**self._view(r),"related_id":r["related_id"],
                    "related_type":r["related_type"],"related_title":r["related_title"]} for r in rows]
            return {**FolderStore._page(total,offset,limit,items),"item_id":item_id,"status":status}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True)
    parser.add_argument("--staging",type=Path,required=True)
    args=parser.parse_args()
    try:
        result=create_link_staging(args.source,args.staging)
    except (OSError,ValueError,sqlite3.DatabaseError) as error:
        parser.exit(1,f"Link staging migration refused: {error}\n")
    print(json.dumps({"schema_version":result["schema_version"],"row_counts":result["row_counts"]},sort_keys=True))


if __name__=="__main__":
    main()
