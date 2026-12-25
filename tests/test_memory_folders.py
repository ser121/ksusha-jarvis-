import concurrent.futures
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest

from memory.folder_schema import MAX_FOLDER_DEPTH
from memory.folders import FolderStore, FolderConflict, FolderUnavailable, create_folder_staging
from memory.recovery import export_bundle, restore_bundle, verify_bundle
from memory.sqlite_store import MemoryStore
from test_http_integration import env_for, local_api, request


class FolderTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.source=self.root/"source.sqlite3";self.original=MemoryStore(self.source)
        self.original.create_profile("other","Synthetic")
        self.item=self.original.add_item("sergio","project","Проект","synthetic content")
        self.foreign=self.original.add_item("other","fact","PRIVATE OTHER","synthetic")
        self.path=self.root/"stage.sqlite3"
        self.before=hashlib.sha256(self.source.read_bytes()).hexdigest()
        create_folder_staging(self.source,self.path)
        self.store=FolderStore(self.path)

    def test_staging_source_unchanged_v1_remains_compatible_v2_startup_preserves(self):
        self.assertEqual(MemoryStore.verify_backup(self.source)["schema_version"],1)
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(),self.before)
        self.assertEqual(MemoryStore.verify_backup(self.path)["schema_version"],2)
        self.assertEqual(MemoryStore(self.path).list_items("sergio")[0]["id"],self.item)
        self.assertEqual(MemoryStore.verify_backup(self.path)["schema_version"],2)
        with self.assertRaises(FolderUnavailable):FolderStore(self.source)
        for dest in (self.source,self.path):
            with self.assertRaises(ValueError):create_folder_staging(self.source,dest)
        with self.assertRaises(ValueError):create_folder_staging(self.path,self.root/"v3.sqlite3")
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(),self.before)

    def test_real_hierarchy_and_normalized_duplicate_names(self):
        root=self.store.create("sergio","Проекты")
        child=self.store.create("sergio","Ксюша",root["id"])
        with self.assertRaises(FolderConflict):self.store.create("sergio","ПРОЕКТЫ")
        self.assertEqual(len(self.store.list_children("sergio")["items"]),1)
        listed=self.store.list_children("sergio",root["id"])
        self.assertEqual(listed["items"][0]["id"],child["id"])
        self.assertEqual(listed["items"][0]["folder_count"],0)
        self.assertEqual(self.store.list_children("sergio")["items"][0]["folder_count"],1)
        for bad in ("..","x/y","x\\y","a\nB","x"*81):
            with self.assertRaises(ValueError):self.store.create("sergio",bad)

    def test_move_cycle_depth_and_cas(self):
        root=self.store.create("sergio","A")
        child=self.store.create("sergio","B",root["id"])
        with self.assertRaises(FolderConflict):self.store.move("sergio",root["id"],child["id"],0)
        moved=self.store.move("sergio",child["id"],None,0)
        self.assertIsNone(moved["parent_id"]);self.assertEqual(moved["revision"],1)
        with self.assertRaises(FolderConflict):self.store.rename("sergio",child["id"],"stale",0)
        parent=root["id"]
        for i in range(1,MAX_FOLDER_DEPTH):
            parent=self.store.create("sergio",f"level {i}",parent)["id"]
        with self.assertRaises(FolderConflict):self.store.create("sergio","too deep",parent)
        with self.assertRaises(FolderConflict):self.store.move("sergio",child["id"],parent,1)

    def test_owner_scope_and_assignment_keeps_memory_content(self):
        own=self.store.create("sergio","Мои")
        other=self.store.create("other","Чужие")
        for action in (lambda:self.store.get("sergio",other["id"]),
                       lambda:self.store.create("sergio","Child",other["id"]),
                       lambda:self.store.move("sergio",own["id"],other["id"],0),
                       lambda:self.store.assign("sergio",self.item,other["id"],0),
                       lambda:self.store.assign("sergio",self.foreign,own["id"],0),
                       lambda:self.store.list_children("sergio",other["id"])):
            with self.assertRaises(KeyError):action()
        original=MemoryStore(self.path).list_items("sergio")[0]
        self.assertEqual(self.store.placement("sergio",self.item)["revision"],0)
        placed=self.store.assign("sergio",self.item,own["id"],0)
        self.assertEqual(placed["revision"],1)
        self.assertEqual(self.store.list_entries("sergio",own["id"])["items"][0]["id"],self.item)
        self.assertEqual(self.store.list_children("sergio")["items"][0]["item_count"],1)
        self.assertEqual(self.store.list_entries("sergio")["total"],0)
        with self.assertRaises(FolderConflict):self.store.assign("sergio",self.item,None,0)
        with self.assertRaises(FolderConflict):self.store.archive_empty("sergio",own["id"],0)
        moved=self.store.assign("sergio",self.item,None,1)
        self.assertEqual(moved["revision"],2)
        self.assertEqual(self.store.list_entries("sergio")["items"][0]["id"],self.item)
        archived=self.store.archive_empty("sergio",own["id"],0)
        self.assertEqual(archived["status"],"archived")
        self.assertEqual(self.store.list_children("sergio")["total"],0)
        self.assertEqual(MemoryStore(self.path).list_items("sergio")[0],original)
        with sqlite3.connect(self.path) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM memory_folder_items").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_log WHERE action='folder_assign'").fetchone()[0],2)

    def test_rename_cas_concurrent_one_wins_and_noop_is_not_new_revision(self):
        folder=self.store.create("sergio","Initial")
        def rename(n):
            try:return self.store.rename("sergio",folder["id"],f"Rename {n}",0)["name"]
            except FolderConflict:return "conflict"
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(rename,range(4)))
        self.assertEqual(result.count("conflict"),3)
        latest=self.store.get("sergio",folder["id"])
        same=self.store.rename("sergio",folder["id"],latest["name"],1)
        self.assertEqual(same["revision"],1)

    def test_bounded_folder_pages_and_archive_preserves_visible_tree(self):
        root=self.store.create("sergio","Root")
        children=[self.store.create("sergio",f"Child {i:02}",root["id"]) for i in range(25)]
        p=self.store.list_children("sergio",root["id"])
        q=self.store.list_children("sergio",root["id"],p["next_offset"])
        self.assertEqual((len(p["items"]),len(q["items"])),(20,5))
        self.assertEqual({x["id"] for x in p["items"]+q["items"]},{x["id"] for x in children})
        with self.assertRaises(FolderConflict):self.store.archive_empty("sergio",root["id"],0)
        for args in ({"limit":21},{"offset":-1},{"limit":True}):
            with self.assertRaises(ValueError):self.store.list_children("sergio",**args)

    def test_backup_manifest_and_restore_include_both_folder_tables(self):
        folder=self.store.create("sergio","Тест")
        self.store.assign("sergio",self.item,folder["id"],0)
        bundle=self.root/"bundle";restored=self.root/"restored"
        manifest=export_bundle(self.path,bundle,None)
        self.assertEqual(manifest["row_counts"]["memory_folders"],1)
        self.assertEqual(manifest["row_counts"]["memory_folder_items"],1)
        self.assertEqual(verify_bundle(bundle),manifest)
        self.assertEqual(restore_bundle(bundle,restored),manifest)
        rebuilt=FolderStore(restored/"memory.sqlite3")
        self.assertEqual(rebuilt.get("sergio",folder["id"])["name"],"Тест")
        self.assertEqual(rebuilt.placement("sergio",self.item)["folder_id"],folder["id"])

    def test_backup_semantic_verifier_refuses_cycle_and_schema_downgrade(self):
        a=self.store.create("sergio","A")
        b=self.store.create("sergio","B",a["id"])
        with sqlite3.connect(self.path) as c:
            c.execute("UPDATE memory_folders SET parent_id=? WHERE id=?",(b["id"],a["id"]))
        with self.assertRaisesRegex(ValueError,"cycle"):
            MemoryStore.verify_backup(self.path)
        with sqlite3.connect(self.path) as c:
            c.execute("PRAGMA user_version=1")
        with self.assertRaises(ValueError):MemoryStore(self.path)

    def test_http_v1_capability_no_implicit_migration_and_v2_owner_only(self):
        # Use separate synthetic server paths, never the source/live server.
        v1=self.root/"v1-api";v1.mkdir();self.original.backup_to(v1/"memory.sqlite3")
        with local_api(env_for(v1)) as port:
            self.assertEqual(request(port,"/v2/memory/folders/capabilities",auth=False)[0],401)
            self.assertFalse(request(port,"/v2/memory/folders/capabilities")[2]["enabled"])
            self.assertEqual(request(port,"/v2/memory/folders",method="POST",body={"name":"Test","confirm":True})[0],503)
        self.assertEqual(MemoryStore.verify_backup(v1/"memory.sqlite3")["schema_version"],1)
        v2=self.root/"v2-api";v2.mkdir();MemoryStore(self.path).backup_to(v2/"memory.sqlite3")
        with local_api(env_for(v2)) as port:
            self.assertTrue(request(port,"/v2/memory/folders/capabilities")[2]["enabled"])
            self.assertEqual(request(port,"/v2/memory/folders",method="POST",body={"name":"Test","confirm":False})[0],422)
            self.assertEqual(request(port,"/v2/memory/folders",method="POST",body={"name":"Test","confirm":True,"profile_id":"other"})[0],422)
            code,headers,folder=request(port,"/v2/memory/folders",method="POST",body={"name":"Проекты","confirm":True})
            self.assertEqual(code,200);self.assertEqual(headers["Cache-Control"],"no-store")
            path="/v2/memory/folders/placement"
            self.assertEqual(request(port,path,method="POST",body={"item_id":self.foreign,"folder_id":folder["id"],"expected_revision":0,"confirm":True})[0],404)
            data={"item_id":self.item,"folder_id":folder["id"],"expected_revision":0,"confirm":True}
            self.assertEqual(request(port,path,method="POST",body=data)[0],200)
            self.assertEqual(request(port,path,method="POST",body=data)[0],409)
            page=request(port,"/v2/memory/folders/entries?folder_id="+folder["id"])[2]
            self.assertEqual(page["total"],1);self.assertEqual(page["items"][0]["id"],self.item)
            self.assertNotIn("PRIVATE OTHER",str(page))

    def test_category_projection_preserves_ancestors_and_filters_direct_counts(self):
        memory=MemoryStore(self.path)
        top=self.store.create("sergio","Mixed")
        child=self.store.create("sergio","Project child",top["id"])
        sibling=self.store.create("sergio","Only facts",top["id"])
        empty=self.store.create("sergio","Empty")
        foreign_folder=self.store.create("other","PRIVATE OTHER FOLDER")
        fact=memory.add_item("sergio","fact","Fact","synthetic")
        event=memory.add_item("sergio","event","Event","synthetic")
        note=memory.add_item("sergio","conversation_note","Note","synthetic")
        root_project=memory.add_item("sergio","project","Root project","synthetic")
        self.store.assign("sergio",self.item,child["id"],0)
        self.store.assign("sergio",fact,sibling["id"],0)
        self.store.assign("sergio",event,child["id"],0)
        self.store.assign("sergio",note,child["id"],0)
        self.store.assign("other",self.foreign,foreign_folder["id"],0)
        projects=self.store.list_children("sergio",category="projects")
        self.assertEqual(projects["category"],"projects")
        self.assertEqual([(r["id"],r["folder_count"],r["item_count"]) for r in projects["items"]],[(top["id"],1,0)])
        self.assertEqual([r["id"] for r in self.store.list_children("sergio",top["id"],category="projects")["items"]],[child["id"]])
        self.assertEqual([r["id"] for r in self.store.list_entries("sergio",child["id"],category="projects")["items"]],[self.item])
        self.assertEqual([r["id"] for r in self.store.list_entries("sergio",category="projects")["items"]],[root_project])
        notes=self.store.list_entries("sergio",child["id"],category="notes")
        self.assertEqual({r["id"] for r in notes["items"]},{event,note})
        self.assertEqual(self.store.list_children("sergio",top["id"],category="notes")["items"][0]["item_count"],2)
        self.assertEqual(self.store.list_children("sergio",category="knowledge")["total"],0)
        self.assertEqual({r["id"] for r in self.store.list_children("sergio")["items"]},{top["id"],empty["id"]})
        for operation in (self.store.list_children,self.store.list_entries):
            for bad in ("all","bad",True,""):
                with self.assertRaises(ValueError):operation("sergio",category=bad)
            with self.assertRaises(KeyError):operation("sergio",foreign_folder["id"],category="people")
        memory.archive_item(self.item,changed_by="sergio")
        self.assertEqual(self.store.list_children("sergio",category="projects")["total"],0)
        self.assertEqual(self.store.list_entries("sergio",child["id"],category="projects")["total"],0)
        self.assertEqual(self.store.list_children("sergio",category="notes")["total"],1)

    def test_category_pagination_and_no_writes(self):
        m=MemoryStore(self.path)
        roots=[]
        for i in range(23):
            f=self.store.create("sergio",f"Категория {i:02}")
            roots.append(f["id"])
            record=m.add_item("sergio","task",f"Task {i}","synthetic")
            self.store.assign("sergio",record,f["id"],0)
        before=MemoryStore.verify_backup(self.path)
        first=self.store.list_children("sergio",category="tasks")
        second=self.store.list_children("sergio",offset=first["next_offset"],category="tasks")
        self.assertEqual([r["id"] for r in first["items"]+second["items"]],roots)
        self.assertEqual(first["total"],23)
        self.assertEqual(second["next_offset"],None)
        self.assertEqual(self.store.list_children("sergio",offset=90,category="tasks")["items"],[])
        self.assertEqual(before,MemoryStore.verify_backup(self.path))

    def test_category_http_scope_attestation_v1_and_owner_auth(self):
        v1=self.root/"category-v1";v1.mkdir();self.original.backup_to(v1/"memory.sqlite3")
        with local_api(env_for(v1)) as port:
            self.assertEqual(request(port,"/v2/memory/folders?category=projects")[0],503)
        own=self.store.create("sergio","Synthetic project folder")
        other=self.store.create("other","PRIVATE OTHER FOLDER")
        self.store.assign("sergio",self.item,own["id"],0)
        v2=self.root/"category-v2";v2.mkdir();MemoryStore(self.path).backup_to(v2/"memory.sqlite3")
        with local_api(env_for(v2)) as port:
            for endpoint in ("/v2/memory/folders","/v2/memory/folders/entries"):
                self.assertEqual(request(port,endpoint+"?category=projects",auth=False)[0],401)
                self.assertEqual(request(port,endpoint+"?category=wrong")[0],422)
                unscoped=request(port,endpoint)[2];self.assertNotIn("category",unscoped)
                code,headers,scoped=request(port,endpoint+"?category=projects")
                self.assertEqual(code,200);self.assertEqual(headers["Cache-Control"],"no-store")
                self.assertEqual(scoped["category"],"projects")
                self.assertNotIn("PRIVATE OTHER",str(scoped))
            self.assertEqual(request(port,"/v2/memory/folders?category=projects&parent_id="+other["id"])[0],404)
            self.assertEqual(request(port,"/v2/memory/folders/entries?category=projects&folder_id="+other["id"])[0],404)
            rows=request(port,"/v2/memory/folders/entries?category=projects&folder_id="+own["id"])[2]
            self.assertEqual(rows["items"][0]["id"],self.item)

    def test_failed_migration_rolls_back_new_copy_and_preserves_source(self):
        conflict=self.root/"conflict.sqlite3"
        self.original.backup_to(conflict)
        with sqlite3.connect(conflict) as c:
            c.execute("CREATE INDEX idx_memory_items_owner_id ON memory_items(id)")
        before=hashlib.sha256(conflict.read_bytes()).hexdigest()
        target=self.root/"failed-stage.sqlite3"
        with self.assertRaises(sqlite3.DatabaseError):create_folder_staging(conflict,target)
        self.assertEqual(MemoryStore.verify_backup(target)["schema_version"],1)
        self.assertEqual(hashlib.sha256(conflict.read_bytes()).hexdigest(),before)
