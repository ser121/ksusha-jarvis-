"""Owner-scoped real folder hierarchy, explicit v2 staging migration only.

All content remains in existing memory_items. Placements are separate CAS
records; moving a record never rewrites its content or deletes it.
"""
import argparse
from contextlib import closing,contextmanager
import re
import json
from pathlib import Path
import sqlite3
import uuid

from memory.folder_schema import (
    BASE_TABLES, FOLDER_TABLES, FOLDER_SCHEMA_VERSION, MAX_FOLDERS_PER_OWNER,
    MAX_REVISION, SCHEMA_STATEMENTS, normalize_name, verify_tree,
)
from memory.sqlite_store import MEMORY_PAGE_FOLDERS, MemoryStore, _database, utc_now
from memory.link_schema import FOLDER_COMPATIBLE_VERSIONS, tables_for_version


MAX_LIST_LIMIT = 20
MAX_LIST_OFFSET = 100_000


class FolderUnavailable(ValueError):
    pass


class FolderConflict(ValueError):
    pass


def create_folder_staging(source: Path | str, destination: Path | str) -> dict:
    """Copy and migrate an existing verified v1 DB into a NEW file only.

    The source is opened read-only by the existing snapshot helper. A failure
    may leave a new staging copy for inspection; never overwrite source or an
    existing target. Deployment and use on real data require separate approval.
    """
    from memory.recovery import _online_snapshot
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("Staging destination must differ from source")
    if destination.exists() or destination.is_symlink() or any(
        Path(str(destination)+suffix).exists() for suffix in ("-wal","-shm","-journal")
    ):
        raise ValueError("Staging destination must be new")
    if source.is_symlink() or not source.is_file():
        raise ValueError("Expected regular source database")
    report = MemoryStore.verify_backup(source)
    if report["schema_version"] != 1:
        raise ValueError("Staging migration requires a v1 source database")
    verification = _online_snapshot(source, destination)
    if verification["schema_version"] != 1:
        raise ValueError("Staging snapshot schema changed")
    with _database(destination) as connection:
        connection.execute("BEGIN IMMEDIATE")
        for statement in SCHEMA_STATEMENTS:
            connection.execute(statement)
        connection.execute("PRAGMA user_version=2")
    migrated = MemoryStore.verify_backup(destination)
    if any(migrated["row_counts"][key] != verification["row_counts"][key] for key in BASE_TABLES):
        raise ValueError("Staging changed original row counts")
    if any(migrated["row_counts"][key] != 0 for key in FOLDER_TABLES):
        raise ValueError("New staging folder tables must be empty")
    return migrated


@contextmanager
def _folder_db(path):
    # Existing v2/v3 DB only, no implicit create even if path disappears.
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True,timeout=5)) as c:
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        if c.execute("PRAGMA user_version").fetchone()[0] not in FOLDER_COMPATIBLE_VERSIONS:
            raise FolderUnavailable("Folder schema unavailable")
        with c:yield c


def _check_revision(value) -> None:
    if type(value) is not int or not 0 <= value <= MAX_REVISION:
        raise ValueError("Invalid revision")


def _check_page(offset, limit):
    if (type(offset) is not int or not 0 <= offset <= MAX_LIST_OFFSET
            or type(limit) is not int or not 1 <= limit <= MAX_LIST_LIMIT):
        raise ValueError("Invalid folder page")


def _category_types(category):
    if category is None:
        return None
    if type(category) is not str or category == "all" or category not in MEMORY_PAGE_FOLDERS:
        raise ValueError("Invalid memory category")
    return MEMORY_PAGE_FOLDERS[category]


def _audit(connection, owner, action, entity, entity_id, details):
    connection.execute(
        "INSERT INTO audit_log(id,actor_profile_id,action,entity_type,entity_id,details_json,created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (str(uuid.uuid4()),owner,action,entity,entity_id,json.dumps(details,separators=(",",":")),utc_now()),
    )


class FolderStore:
    """Existing v2/v3 DB only. Constructor never migrates or creates a database."""
    def __init__(self, path: Path | str):
        self.path=Path(path)
        if not self.path.is_file():
            raise FolderUnavailable("Folder schema unavailable")
        # No write/create in the capability check.
        with closing(sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True)) as c:
            version=c.execute("PRAGMA user_version").fetchone()[0]
            tables={row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if version not in FOLDER_COMPATIBLE_VERSIONS or tables!=tables_for_version(version):
            raise FolderUnavailable("Folder schema unavailable")

    @staticmethod
    def _active_folder(c,owner,folder_id):
        row=c.execute("SELECT * FROM memory_folders WHERE profile_id=? AND id=? AND status='active'",(owner,folder_id)).fetchone()
        if row is None:raise KeyError("Folder not found")
        return row

    @staticmethod
    def _profile(c,owner):
        if not c.execute("SELECT 1 FROM profiles WHERE id=?",(owner,)).fetchone():
            raise KeyError("Profile not found")

    @staticmethod
    def _tree(c,owner):
        rows=c.execute("SELECT id,parent_id,status FROM memory_folders WHERE profile_id=? LIMIT ?",(owner,MAX_FOLDERS_PER_OWNER+1)).fetchall()
        if len(rows)>MAX_FOLDERS_PER_OWNER:raise FolderConflict("Folder limit exceeded")
        return {r["id"]:(r["parent_id"],r["status"]) for r in rows}

    @staticmethod
    def _view(row):
        return {k:row[k] for k in ("id","parent_id","name","status","revision","created_at","updated_at")}

    @staticmethod
    def _revision(row,revision):
        _check_revision(revision)
        if row["revision"]!=revision or revision>=MAX_REVISION:
            raise FolderConflict("Folder revision is stale or exhausted")

    def get(self,owner,folder_id):
        with _folder_db(self.path) as c:
            return self._view(self._active_folder(c,owner,folder_id))

    def create(self,owner,name,parent_id=None):
        name,key=normalize_name(name);folder_id=str(uuid.uuid4());now=utc_now()
        with _folder_db(self.path) as c:
            c.execute("BEGIN IMMEDIATE");self._profile(c,owner)
            if parent_id is not None:self._active_folder(c,owner,parent_id)
            tree=self._tree(c,owner);tree[folder_id]=(parent_id,"active")
            try:
                verify_tree(tree)
                c.execute("""INSERT INTO memory_folders(id,profile_id,parent_id,name,name_key,status,revision,created_at,updated_at)
                    VALUES(?,?,?,?,?,'active',0,?,?)""",(folder_id,owner,parent_id,name,key,now,now))
            except (sqlite3.IntegrityError,ValueError):
                raise FolderConflict("Folder name, count or depth conflict") from None
            _audit(c,owner,"folder_create","memory_folder",folder_id,{"parent_id":parent_id,"revision":0})
            return self._view(self._active_folder(c,owner,folder_id))

    def rename(self,owner,folder_id,name,expected_revision):
        name,key=normalize_name(name)
        with _folder_db(self.path) as c:
            c.execute("BEGIN IMMEDIATE");row=self._active_folder(c,owner,folder_id);self._revision(row,expected_revision)
            if row["name"]==name:return self._view(row)
            try:
                c.execute("UPDATE memory_folders SET name=?,name_key=?,revision=revision+1,updated_at=? WHERE profile_id=? AND id=? AND revision=?",
                    (name,key,utc_now(),owner,folder_id,expected_revision))
            except sqlite3.IntegrityError:raise FolderConflict("Folder name conflict") from None
            _audit(c,owner,"folder_rename","memory_folder",folder_id,{"revision":expected_revision+1})
            return self._view(self._active_folder(c,owner,folder_id))

    def move(self,owner,folder_id,parent_id,expected_revision):
        with _folder_db(self.path) as c:
            c.execute("BEGIN IMMEDIATE");row=self._active_folder(c,owner,folder_id);self._revision(row,expected_revision)
            if parent_id is not None:self._active_folder(c,owner,parent_id)
            if row["parent_id"]==parent_id:return self._view(row)
            tree=self._tree(c,owner);tree[folder_id]=(parent_id,"active")
            try:
                verify_tree(tree)
                c.execute("UPDATE memory_folders SET parent_id=?,revision=revision+1,updated_at=? WHERE profile_id=? AND id=? AND revision=?",
                    (parent_id,utc_now(),owner,folder_id,expected_revision))
            except (ValueError,sqlite3.IntegrityError):raise FolderConflict("Folder cycle, depth or name conflict") from None
            _audit(c,owner,"folder_move","memory_folder",folder_id,{"parent_id":parent_id,"revision":expected_revision+1})
            return self._view(self._active_folder(c,owner,folder_id))

    def archive_empty(self,owner,folder_id,expected_revision):
        with _folder_db(self.path) as c:
            c.execute("BEGIN IMMEDIATE");row=self._active_folder(c,owner,folder_id);self._revision(row,expected_revision)
            if c.execute("SELECT 1 FROM memory_folders WHERE profile_id=? AND parent_id=? AND status='active' LIMIT 1",(owner,folder_id)).fetchone() or c.execute(
                "SELECT 1 FROM memory_folder_items WHERE profile_id=? AND folder_id=? LIMIT 1",(owner,folder_id)).fetchone():
                raise FolderConflict("Move records and active subfolders before archiving")
            c.execute("UPDATE memory_folders SET status='archived',revision=revision+1,updated_at=? WHERE profile_id=? AND id=? AND revision=?",
                      (utc_now(),owner,folder_id,expected_revision))
            _audit(c,owner,"folder_archive","memory_folder",folder_id,{"revision":expected_revision+1})
            return self._view(c.execute("SELECT * FROM memory_folders WHERE profile_id=? AND id=?",(owner,folder_id)).fetchone())

    def _category_children(self,c,owner,parent_id,offset,limit,category,types):
        """Project the existing tree through active records of one category.

        Only the bounded owner's tree and grouped counts are read. Ancestors
        of matching descendants stay visible; empty/nonmatching folders do
        not become synthetic categories. Nothing is written.
        """
        tree=self._tree(c,owner)
        try:
            verify_tree(tree)
        except ValueError:
            raise FolderConflict("Folder tree unavailable") from None
        placeholders=",".join("?" for _ in types)
        rows=c.execute(
            "SELECT f.id,count(*) AS n FROM memory_folders f "
            "JOIN memory_folder_items p ON p.profile_id=f.profile_id AND p.folder_id=f.id "
            "JOIN memory_items m ON m.profile_id=p.profile_id AND m.id=p.item_id "
            "WHERE f.profile_id=? AND f.status='active' AND m.status='active' "
            "AND m.item_type IN ("+placeholders+") GROUP BY f.id",
            (owner,*types)).fetchall()
        counts={r["id"]:r["n"] for r in rows}
        visible=set()
        for folder_id in counts:
            while folder_id is not None and folder_id not in visible:
                visible.add(folder_id)
                folder_id=tree[folder_id][0]
        children=[f for f in visible if tree[f][0]==parent_id]
        if not children:
            return {**self._page(0,offset,limit,[]),"category":category}
        child_counts={}
        for f in visible:
            parent=tree[f][0]
            child_counts[parent]=child_counts.get(parent,0)+1
        placeholders=",".join("?" for _ in children)
        rows=c.execute(
            "SELECT * FROM memory_folders WHERE profile_id=? AND status='active' AND id IN ("
            +placeholders+") ORDER BY name_key,id LIMIT ? OFFSET ?",
            (owner,*children,limit,offset)).fetchall()
        items=[{**self._view(r),"folder_count":child_counts.get(r["id"],0),
                "item_count":counts.get(r["id"],0)} for r in rows]
        return {**self._page(len(children),offset,limit,items),"category":category}

    def list_children(self,owner,parent_id=None,offset=0,limit=MAX_LIST_LIMIT,category=None):
        _check_page(offset,limit);types=_category_types(category)
        with _folder_db(self.path) as c:
            c.execute("BEGIN");self._profile(c,owner)
            if parent_id is not None:self._active_folder(c,owner,parent_id)
            if types is not None:return self._category_children(c,owner,parent_id,offset,limit,category,types)
            total=c.execute("SELECT count(*) FROM memory_folders WHERE profile_id=? AND parent_id IS ? AND status='active'",(owner,parent_id)).fetchone()[0]
            rows=c.execute("""SELECT f.*,
                (SELECT count(*) FROM memory_folders AS child WHERE child.profile_id=f.profile_id AND child.parent_id=f.id AND child.status='active') AS folder_count,
                (SELECT count(*) FROM memory_folder_items p JOIN memory_items m ON m.id=p.item_id AND m.profile_id=p.profile_id
                   WHERE p.profile_id=f.profile_id AND p.folder_id=f.id AND m.status='active') AS item_count
              FROM memory_folders f WHERE f.profile_id=? AND f.parent_id IS ? AND f.status='active'
              ORDER BY f.name_key,f.id LIMIT ? OFFSET ?""",(owner,parent_id,limit,offset)).fetchall()
            items=[{**self._view(r),"folder_count":r["folder_count"],"item_count":r["item_count"]} for r in rows]
            return self._page(total,offset,limit,items)

    @staticmethod
    def _page(total,offset,limit,items,scanned=None,omitted=0):
        scanned=len(items) if scanned is None else scanned
        next_offset=offset+scanned if scanned and offset+scanned<total else None
        capped=next_offset is not None and next_offset>MAX_LIST_OFFSET
        return {"total":total,"offset":offset,"limit":limit,"items":items,"omitted":omitted,"scanned":scanned,
                "next_offset":None if capped else next_offset,"pagination_limited":capped}

    @staticmethod
    def _active_item(c,owner,item_id):
        if not c.execute("SELECT 1 FROM memory_items WHERE profile_id=? AND id=? AND status='active'",(owner,item_id)).fetchone():
            raise KeyError("Memory item not found")

    @staticmethod
    def _placement(c,owner,item_id):
        row=c.execute("SELECT folder_id,revision FROM memory_folder_items WHERE profile_id=? AND item_id=?",(owner,item_id)).fetchone()
        return {"item_id":item_id,"folder_id":row["folder_id"] if row else None,"revision":row["revision"] if row else 0}

    def placement(self,owner,item_id):
        with _folder_db(self.path) as c:
            self._active_item(c,owner,item_id)
            return self._placement(c,owner,item_id)

    def assign(self,owner,item_id,folder_id,expected_revision):
        _check_revision(expected_revision)
        with _folder_db(self.path) as c:
            c.execute("BEGIN IMMEDIATE");self._active_item(c,owner,item_id)
            if folder_id is not None:self._active_folder(c,owner,folder_id)
            old=self._placement(c,owner,item_id)
            if old["revision"]!=expected_revision or expected_revision>=MAX_REVISION:
                raise FolderConflict("Placement revision is stale or exhausted")
            if old["folder_id"]==folder_id:return old
            revision=expected_revision+1
            if expected_revision==0:
                c.execute("INSERT INTO memory_folder_items(item_id,profile_id,folder_id,revision,updated_at) VALUES(?,?,?,?,?)",
                            (item_id,owner,folder_id,revision,utc_now()))
            else:
                c.execute("UPDATE memory_folder_items SET folder_id=?,revision=?,updated_at=? WHERE profile_id=? AND item_id=? AND revision=?",
                          (folder_id,revision,utc_now(),owner,item_id,expected_revision))
            _audit(c,owner,"folder_assign","memory_item",item_id,{"folder_id":folder_id,"placement_revision":revision})
            return self._placement(c,owner,item_id)

    def list_entries(self,owner,folder_id=None,offset=0,limit=MAX_LIST_LIMIT,category=None):
        _check_page(offset,limit);types=_category_types(category)
        with _folder_db(self.path) as c:
            c.execute("BEGIN");self._profile(c,owner)
            if folder_id is not None:self._active_folder(c,owner,folder_id)
            scope="""FROM memory_items m LEFT JOIN memory_folder_items p ON p.item_id=m.id AND p.profile_id=m.profile_id
                WHERE m.profile_id=? AND m.status='active' AND p.folder_id IS ?"""
            args=(owner,folder_id)
            if types is not None:
                scope+=" AND m.item_type IN ("+",".join("?" for _ in types)+")"
                args+=types
            total=c.execute("SELECT count(*) "+scope,args).fetchone()[0]
            rows=c.execute("SELECT CASE WHEN length(CAST(m.id AS BLOB))<=128 THEN m.id END id,m.item_type,substr(m.title,1,160) title,coalesce(p.revision,0) placement_revision "
                           +scope+" ORDER BY m.importance DESC,m.updated_at DESC,m.id LIMIT ? OFFSET ?",
                           (*args,limit,offset)).fetchall()
            items=[dict(r) for r in rows if isinstance(r["id"],str) and r["id"] not in (".","..") and re.fullmatch(r"[-!#$&'()*+,.:;=@_~a-zA-Z0-9]+",r["id"])]
            result=self._page(total,offset,limit,items,len(rows),len(rows)-len(items))
            if category is not None:result["category"]=category
            return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True)
    parser.add_argument("--staging",type=Path,required=True)
    args=parser.parse_args()
    try:
        report=create_folder_staging(args.source,args.staging)
    except (OSError,ValueError,sqlite3.DatabaseError) as error:
        parser.exit(1,f"Folder staging migration refused: {error}\n")
    print(json.dumps({"schema_version":report["schema_version"],"row_counts":report["row_counts"]},sort_keys=True))


if __name__=="__main__":
    main()
