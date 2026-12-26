import concurrent.futures
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from agent.tasks import TaskStore
from memory.folders import FolderStore, create_folder_staging
from memory.links import LinkStore, LinkConflict, LinkUnavailable, create_link_staging
from memory.recovery import export_bundle, verify_bundle, restore_bundle
from memory.sqlite_store import MemoryStore
from test_http_integration import env_for, local_api, request, OPENER, TOKEN


class MemoryLinkTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.v1=self.root/"v1.sqlite3";m=MemoryStore(self.v1)
        m.create_profile("other","Synthetic")
        self.a=m.add_item("sergio","project","Synthetic project","private fixture content A")
        self.b=m.add_item("sergio","task","Synthetic task","private fixture content B")
        self.c=m.add_item("sergio","fact","Synthetic fact","private fixture content C")
        self.foreign=m.add_item("other","fact","OTHER TITLE","private foreign content")
        self.foreign_b=m.add_item("other","task","OTHER TASK","private foreign B")
        self.v2=self.root/"v2.sqlite3";create_folder_staging(self.v1,self.v2)
        f=FolderStore(self.v2);self.folder=f.create("sergio","Synthetic folder")
        f.assign("sergio",self.a,self.folder["id"],0)
        self.before=hashlib.sha256(self.v2.read_bytes()).hexdigest()
        self.path=self.root/"v3.sqlite3";create_link_staging(self.v2,self.path)
        self.store=LinkStore(self.path)

    def test_new_staging_only_preserves_v2_records_folders_and_versions(self):
        v2=MemoryStore.verify_backup(self.v2);v3=MemoryStore.verify_backup(self.path)
        self.assertEqual((v2["schema_version"],v3["schema_version"]),(2,3))
        self.assertEqual(v3["row_counts"],{**v2["row_counts"],"memory_links":0})
        self.assertEqual(hashlib.sha256(self.v2.read_bytes()).hexdigest(),self.before)
        self.assertEqual(FolderStore(self.path).placement("sergio",self.a)["folder_id"],self.folder["id"])
        self.assertEqual(MemoryStore(self.path).get_editable_item(self.a,"sergio"),
                         MemoryStore(self.v2).get_editable_item(self.a,"sergio"))
        # Folder mutations remain available on v3 without affecting the source.
        folders=FolderStore(self.path)
        changed=folders.rename("sergio",self.folder["id"],"Renamed only in staging",0)
        self.assertEqual(changed["revision"],1)
        self.assertEqual(FolderStore(self.v2).get("sergio",self.folder["id"])["name"],"Synthetic folder")
        self.assertEqual(MemoryStore.verify_backup(self.path)["schema_version"],3)
        self.assertEqual(MemoryStore.verify_backup(self.v2)["schema_version"],2)
        for source in (self.v1,self.v2):
            with self.assertRaises(LinkUnavailable):LinkStore(source)
        for source,dest in ((self.v1,self.root/"new"),(self.v2,self.v2),(self.v2,self.path),
                            (self.path,self.root/"new3")):
            with self.assertRaises(ValueError):create_link_staging(source,dest)

    def test_failed_migration_rolls_back_new_copy_and_refuses_dangling_sidecar(self):
        source=self.root/"conflict.sqlite3";MemoryStore(self.v2).backup_to(source)
        with sqlite3.connect(source) as c:
            c.execute("CREATE INDEX idx_memory_links_a ON memory_items(id)")
        before=hashlib.sha256(source.read_bytes()).hexdigest()
        dest=self.root/"failed.sqlite3"
        with self.assertRaises(sqlite3.DatabaseError):create_link_staging(source,dest)
        self.assertEqual(MemoryStore.verify_backup(dest)["schema_version"],2)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),before)
        blocked=self.root/"blocked.sqlite3"
        Path(str(blocked)+"-wal").symlink_to(self.root/"missing")
        with self.assertRaises(ValueError):create_link_staging(self.v2,blocked)
        self.assertFalse(blocked.exists())

    def test_symmetric_unique_pair_graph_owner_and_no_content_changes(self):
        m=MemoryStore(self.path);original={r["id"]:r for r in m.list_items("sergio")}
        x=self.store.create("sergio",self.b,self.a)
        self.assertEqual([x["item_a"],x["item_b"]],sorted((self.a,self.b)))
        self.assertEqual(x["revision"],0)
        for a,b in ((self.a,self.b),(self.b,self.a)):
            with self.assertRaises(LinkConflict):self.store.create("sergio",a,b)
        with self.assertRaises(ValueError):self.store.create("sergio",self.a,self.a)
        with self.assertRaises(ValueError):self.store.create("sergio","../bad",self.a)
        with self.assertRaises(KeyError):self.store.create("sergio",self.a,self.foreign)
        foreign=self.store.create("other",self.foreign,self.foreign_b)
        with self.assertRaises(KeyError):self.store.set_status("sergio",foreign["id"],0,"archived")
        with self.assertRaises(KeyError):self.store.list("sergio",self.foreign)
        self.store.create("sergio",self.b,self.c);self.store.create("sergio",self.c,self.a)
        # Cycles in a nonhierarchical symmetric relation are valid.
        p=self.store.list("sergio",self.a)
        self.assertEqual({r["related_id"] for r in p["items"]},{self.b,self.c})
        self.assertEqual(p["item_id"],self.a);self.assertEqual(p["status"],"active")
        self.assertEqual(self.store.list("sergio",self.b)["total"],2)
        self.assertNotIn("private fixture",str(p));self.assertNotIn("OTHER",str(p))
        self.assertEqual({r["id"]:r for r in m.list_items("sergio")},original)
        with sqlite3.connect(self.path) as c:
            rows=c.execute("SELECT details_json FROM audit_log WHERE action='link_create'").fetchall()
            self.assertEqual(len(rows),4)
            self.assertTrue(all('private' not in row[0] and 'TITLE' not in row[0] for row in rows))

    def test_archive_restore_exact_cas_and_endpoint_archive_hides_links(self):
        x=self.store.create("sergio",self.a,self.b)
        with self.assertRaises(LinkConflict):self.store.set_status("sergio",x["id"],1,"archived")
        archived=self.store.set_status("sergio",x["id"],0,"archived")
        self.assertEqual((archived["status"],archived["revision"]),("archived",1))
        self.assertEqual(self.store.list("sergio",self.a)["total"],0)
        self.assertEqual(self.store.list("sergio",self.b,"archived")["items"][0]["id"],x["id"])
        with self.assertRaises(LinkConflict):self.store.create("sergio",self.a,self.b)
        with self.assertRaises(LinkConflict):self.store.set_status("sergio",x["id"],1,"archived")
        with self.assertRaises(ValueError):self.store.set_status("sergio",x["id"],True,"active")
        restored=self.store.set_status("sergio",x["id"],1,"active")
        self.assertEqual((restored["status"],restored["revision"]),("active",2))
        MemoryStore(self.path).archive_item(self.b,changed_by="sergio")
        self.assertEqual(self.store.list("sergio",self.a)["total"],0)
        with self.assertRaises(KeyError):self.store.list("sergio",self.b)
        self.store.set_status("sergio",x["id"],2,"archived")
        with self.assertRaises(KeyError):self.store.set_status("sergio",x["id"],3,"active")
        self.assertEqual(self.store.list("sergio",self.a,"archived")["total"],0)
        self.assertEqual(MemoryStore.verify_backup(self.path)["row_counts"]["memory_links"],1)

    def test_concurrent_duplicate_and_cas_only_one_wins(self):
        def create(n):
            try:return self.store.create("sergio",self.a,self.b)
            except LinkConflict:return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(create,range(4)))
        results=[value for value in result if value]
        self.assertEqual(len(results),1);link=results[0]
        def archive(n):
            try:return self.store.set_status("sergio",link["id"],0,"archived")
            except LinkConflict:return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(archive,range(4)))
        self.assertEqual(sum(r is not None for r in result),1)

    def test_bounded_pages_and_owner_quota_includes_archived(self):
        m=MemoryStore(self.path)
        for i in range(24):
            target=m.add_item("sergio","fact",f"Synthetic {i}","content")
            self.store.create("sergio",self.a,target)
        first=self.store.list("sergio",self.a)
        second=self.store.list("sergio",self.a,offset=first["next_offset"])
        self.assertEqual((first["total"],len(first["items"]),len(second["items"])),(24,20,4))
        self.assertEqual(len({r["id"] for r in first["items"]+second["items"]}),24)
        self.assertEqual(second["next_offset"],None)
        for kwargs in ({"limit":21},{"offset":-1},{"limit":True},{"status":"all"}):
            with self.assertRaises(ValueError):self.store.list("sergio",self.a,**kwargs)
        x=first["items"][0];self.store.set_status("sergio",x["id"],0,"archived")
        with patch("memory.links.MAX_LINKS_PER_OWNER",24):
            with self.assertRaises(LinkConflict):self.store.create("sergio",self.a,self.b)
            self.store.create("other",self.foreign,self.foreign_b)

    def test_backup_restore_includes_links_and_agent_preserves_archive(self):
        x=self.store.create("sergio",self.a,self.b)
        self.store.set_status("sergio",x["id"],0,"archived")
        self.store.create("sergio",self.a,self.c)
        agent=self.root/"agent.sqlite3";TaskStore(agent)
        bundle=self.root/"bundle";restored=self.root/"restored"
        manifest=export_bundle(self.path,bundle,None,agent)
        self.assertEqual(manifest["row_counts"]["memory_links"],2)
        self.assertEqual(verify_bundle(bundle),manifest)
        self.assertEqual(restore_bundle(bundle,restored),manifest)
        result=LinkStore(restored/"memory.sqlite3")
        self.assertEqual(result.list("sergio",self.a)["total"],1)
        self.assertEqual(result.list("sergio",self.a,"archived")["items"][0]["revision"],1)
        self.assertEqual(FolderStore(restored/"memory.sqlite3").placement("sergio",self.a)["folder_id"],self.folder["id"])

    def test_backup_refuses_corrupt_revision_pair_owner_and_downgrade(self):
        x=self.store.create("sergio",self.a,self.b)
        for i,statement in enumerate((
            "UPDATE memory_links SET revision=1",
            "UPDATE memory_links SET profile_id='other'",
            "DROP INDEX idx_memory_links_a",
            "PRAGMA user_version=2",
        )):
            copy=self.root/f"corrupt-{i}.sqlite3";MemoryStore(self.path).backup_to(copy)
            with sqlite3.connect(copy) as c:c.execute(statement)
            with self.assertRaises(ValueError):MemoryStore.verify_backup(copy)
            with self.assertRaises(ValueError):MemoryStore(copy)

    def test_http_v1_v2_capabilities_no_implicit_migration(self):
        for source,version in ((self.v1,1),(self.v2,2)):
            root=self.root/f"api-v{version}";root.mkdir();MemoryStore(source).backup_to(root/"memory.sqlite3")
            with local_api(env_for(root)) as port:
                self.assertEqual(request(port,"/v2/memory/links/capabilities",auth=False)[0],401)
                self.assertEqual(request(port,"/v2/memory/links/capabilities")[2],{"enabled":False,"migration_required":True})
                self.assertEqual(request(port,"/v2/memory/links?item_id="+self.a)[0],503)
                self.assertEqual(request(port,"/v2/memory/links",method="POST",
                                         body={"item_a":self.a,"item_b":self.b,"confirm":True})[0],503)
            self.assertEqual(MemoryStore.verify_backup(root/"memory.sqlite3")["schema_version"],version)

    def test_http_v3_strict_confirmation_owner_no_store_and_bounded_json(self):
        root=self.root/"api-v3";root.mkdir();MemoryStore(self.path).backup_to(root/"memory.sqlite3")
        with local_api(env_for(root)) as port:
            self.assertEqual(request(port,"/v2/memory/links/capabilities")[2],{"enabled":True,"migration_required":False})
            data={"item_a":self.a,"item_b":self.b,"confirm":True}
            route="/v2/memory/links"
            def post(body,auth=True):return request(port,route,method="POST",body=body,auth=auth)
            self.assertEqual(post(data,auth=False)[0],401)
            self.assertEqual(post({**data,"confirm":False})[0],422)
            self.assertEqual(post({**data,"confirm":"true"})[0],422)
            self.assertEqual(post({**data,"profile_id":"other"})[0],422)
            self.assertEqual(post({**data,"item_b":self.foreign})[0],404)
            self.assertEqual(post({**data,"extra":"x"*5000})[0],413)
            self.assertEqual(post({**data,"extra":"x"*5000},auth=False)[0],401)
            duplicate=('{"item_a":"'+self.a+'","item_b":"'+self.b+'","confirm":false,"confirm":true}').encode()
            for raw,ctype,expected in ((duplicate,"application/json",422),
                                        (b"{}", "text/plain",415)):
                req=urllib.request.Request(f"http://127.0.0.1:{port}{route}",data=raw,method="POST",
                                           headers={"Content-Type":ctype,"X-API-Key":TOKEN})
                with self.assertRaises(urllib.error.HTTPError) as err:OPENER.open(req,timeout=5)
                try:
                    self.assertEqual(err.exception.code,expected)
                finally:
                    err.exception.close()
            code,headers,link=post(data)
            self.assertEqual(code,200);self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertEqual(post({**data,"item_a":self.b,"item_b":self.a})[0],409)
            code,headers,page=request(port,route+"?item_id="+self.a)
            self.assertEqual(code,200);self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertEqual(page["items"][0]["related_id"],self.b)
            self.assertNotIn("private fixture",str(page))
            self.assertEqual(request(port,route+"?item_id="+self.foreign)[0],404)
            self.assertEqual(request(port,route+"?item_id="+self.a+"&limit=21")[0],422)
            self.assertEqual(request(port,route+"?item_id="+self.a,auth=False)[0],401)
            action=route+"/"+link["id"]
            self.assertEqual(request(port,action+"/archive",method="POST",body={"expected_revision":0,"confirm":True})[0],200)
            self.assertEqual(request(port,action+"/restore",method="POST",body={"expected_revision":0,"confirm":True})[0],409)
            self.assertEqual(request(port,action+"/restore",method="POST",body={"expected_revision":1,"confirm":True})[2]["revision"],2)
            self.assertTrue(request(port,"/v2/memory/folders/capabilities")[2]["enabled"])
