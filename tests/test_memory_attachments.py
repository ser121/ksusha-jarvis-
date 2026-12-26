import concurrent.futures
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from agent.tasks import TaskStore
from memory.attachment_schema import validate_payload, MAX_ATTACHMENT_BYTES
from memory.attachments import AttachmentStore, AttachmentConflict, AttachmentUnavailable, create_attachment_staging
from memory.folders import FolderStore, create_folder_staging
from memory.links import LinkStore, create_link_staging
from memory.recovery import export_bundle, verify_bundle, restore_bundle
from memory.sqlite_store import MemoryStore
from test_http_integration import env_for, local_api, request


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.v1, self.v2, self.v3, self.v4 = [self.root / f"v{i}.sqlite3" for i in range(1, 5)]
        m = MemoryStore(self.v1)
        m.create_profile("other", "Synthetic other")
        self.a = m.add_item("sergio", "fact", "Synthetic A", "Synthetic secret A")
        self.b = m.add_item("sergio", "project", "Synthetic B", "Synthetic secret B")
        self.other = m.add_item("other", "fact", "Synthetic other", "Synthetic other secret")
        create_folder_staging(self.v1, self.v2)
        f = FolderStore(self.v2)
        self.folder = f.create("sergio", "Synthetic folder")
        f.assign("sergio", self.a, self.folder["id"], 0)
        create_link_staging(self.v2, self.v3)
        self.link = LinkStore(self.v3).create("sergio", self.a, self.b)
        self.hash = hashlib.sha256(self.v3.read_bytes()).hexdigest()
        create_attachment_staging(self.v3, self.v4)
        self.store = AttachmentStore(self.v4)

    def put(self, data=b"synthetic text", name="Тест.txt", kind="text/plain", owner="sergio", item=None, confirm=True):
        return self.store.create(owner, item or self.a, name, kind, data, confirm=confirm)

    def test_explicit_stage_preserves_previous_formats_and_rows(self):
        self.assertEqual(MemoryStore.verify_backup(self.v4)["row_counts"],
                         {**MemoryStore.verify_backup(self.v3)["row_counts"], "memory_attachments": 0})
        self.assertEqual(hashlib.sha256(self.v3.read_bytes()).hexdigest(), self.hash)
        for version, path in enumerate((self.v1, self.v2, self.v3), 1):
            with self.assertRaises(AttachmentUnavailable):
                AttachmentStore(path)
            self.assertEqual(MemoryStore.verify_backup(path)["schema_version"], version)
        self.assertEqual(FolderStore(self.v4).placement("sergio", self.a)["folder_id"], self.folder["id"])
        self.assertEqual(LinkStore(self.v4).list("sergio", self.a)["items"][0]["id"], self.link["id"])
        self.assertEqual(MemoryStore(self.v4).get_editable_item(self.a, "sergio"),
                         MemoryStore(self.v3).get_editable_item(self.a, "sergio"))
        with self.assertRaises(ValueError): create_attachment_staging(self.v3, self.v4)
        with self.assertRaises(ValueError): create_attachment_staging(self.v2, self.root/"bad")
        dest = self.root/"blocked"
        Path(str(dest)+"-wal").symlink_to(self.root/"missing")
        with self.assertRaises(ValueError): create_attachment_staging(self.v3, dest)

    def test_owner_bound_read_archive_restore_and_no_context(self):
        x = self.put()
        self.assertNotIn("contents", x)
        self.assertEqual(self.store.read("sergio", x["id"]), (x, b"synthetic text"))
        with self.assertRaises(KeyError): self.store.read("other", x["id"])
        with self.assertRaises(KeyError): self.put(item=self.other)
        with self.assertRaises(ValueError): self.put(confirm=1)
        with self.assertRaises(ValueError): self.store.set_status("sergio", x["id"], 0, "archived", confirm=False)
        with self.assertRaises(KeyError): self.store.list("sergio", self.other)
        with self.assertRaises(AttachmentConflict): self.put(name="another.txt")
        archived = self.store.set_status("sergio", x["id"], 0, "archived", confirm=True)
        self.assertEqual(archived["revision"], 1)
        with self.assertRaises(KeyError): self.store.read("sergio", x["id"])
        with self.assertRaises(AttachmentConflict): self.put()
        with self.assertRaises(AttachmentConflict): self.store.set_status("sergio", x["id"], 0, "active", confirm=True)
        self.store.set_status("sergio", x["id"], 1, "active", confirm=True)
        self.assertEqual(self.store.list("sergio", self.a)["total"], 1)
        self.assertNotIn("synthetic text", str(self.store.list("sergio", self.a)))
        self.assertNotIn("synthetic text", str(MemoryStore(self.v4).get_editable_item(self.a, "sergio")))
        MemoryStore(self.v4).archive_item(self.a, changed_by="sergio")
        with self.assertRaises(KeyError): self.store.read("sergio", x["id"])
        self.store.set_status("sergio", x["id"], 2, "archived", confirm=True)
        with self.assertRaises(KeyError): self.store.set_status("sergio", x["id"], 3, "active", confirm=True)
        self.assertEqual(MemoryStore.verify_backup(self.v4)["row_counts"]["memory_attachments"], 1)
        with sqlite3.connect(self.v4) as c:
            audit = str(c.execute("SELECT details_json FROM audit_log WHERE action LIKE 'attachment_%'").fetchall())
            self.assertNotIn("synthetic text", audit)
            self.assertNotIn("Тест.txt", audit)

    def test_envelope_and_limits(self):
        pdf = b"%PDF-1.4\nsynthetic envelope only\n%%EOF\n"
        self.assertEqual(validate_payload("fixture.pdf", "application/pdf", pdf), hashlib.sha256(pdf).hexdigest())
        for name, kind, data in (
            ("../x.txt","text/plain",b"x"), ("x/abc.txt","text/plain",b"x"),
            ("x\n.txt","text/plain",b"x"), ("x.html","text/html",b"<html>"),
            ("a.svg","image/svg+xml",b"<svg>"), ("a.pdf","application/pdf",b"%PDF-1.4\n"),
            ("a.jpg","image/jpeg",b"fake jpg"), ("a.png","image/png",b"\x89PNG"),
            ("a.txt","text/plain",b"\xff"), ("a.txt","text/plain",b"\x00"),
            ("a.txt","text/plain",b""), ("a.txt","text/plain",b"x"*(MAX_ATTACHMENT_BYTES+1)),
        ):
            with self.subTest(name=name,kind=kind):
                with self.assertRaises(ValueError): validate_payload(name,kind,data)
        self.assertEqual(validate_payload("a.txt","text/plain", b"x"*MAX_ATTACHMENT_BYTES),
                         hashlib.sha256(b"x"*MAX_ATTACHMENT_BYTES).hexdigest())

    def test_atomic_quota_and_duplicate_including_archives(self):
        with patch("memory.attachments.MAX_OWNER_BYTES", 10), patch("memory.attachments.MAX_OWNER_ATTACHMENTS", 2):
            def put(i):
                try: return self.put(data=f"data{i}".encode())
                except AttachmentConflict: return None
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                results = [r for r in pool.map(put, range(4)) if r]
            self.assertEqual(len(results), 2)
            self.store.set_status("sergio", results[0]["id"], 0, "archived", confirm=True)
            with self.assertRaises(AttachmentConflict): self.put(data=b"x")
            other = self.put(data=b"x", owner="other", item=self.other)
            self.assertEqual(self.store.read("other", other["id"])[1], b"x")

    def test_backup_verifier_and_corruption(self):
        x = self.put()
        backup = self.root/"backup.sqlite3"
        MemoryStore(self.v4).backup_to(backup)
        self.assertEqual(AttachmentStore(backup).read("sergio", x["id"]), (x, b"synthetic text"))
        for i, sql in enumerate((
            "UPDATE memory_attachments SET contents=zeroblob(size)",
            "UPDATE memory_attachments SET sha256=printf('%064d',0)",
            "UPDATE memory_attachments SET revision=1",
            "UPDATE memory_attachments SET profile_id='other'",
            "DROP INDEX idx_memory_attachments_scope",
            "PRAGMA user_version=3",
        )):
            dest = self.root/f"corrupt-{i}.sqlite3"
            MemoryStore(self.v4).backup_to(dest)
            with sqlite3.connect(dest) as c: c.execute(sql)
            with self.assertRaises(ValueError): MemoryStore.verify_backup(dest)
            with self.assertRaises(ValueError): MemoryStore(dest)

    def test_existing_http_links_and_folders_work_with_attachment_capabilities(self):
        root = self.root/"api"
        root.mkdir()
        MemoryStore(self.v4).backup_to(root/"memory.sqlite3")
        with local_api(env_for(root)) as port:
            self.assertEqual(request(port,"/v2/memory/links/capabilities")[2], {"enabled":True,"migration_required":False})
            self.assertTrue(request(port,"/v2/memory/folders/capabilities")[2]["enabled"])
            self.assertEqual(request(port,"/v2/memory/links?item_id="+self.a)[2]["items"][0]["id"], self.link["id"])
            self.assertTrue(request(port,"/v2/memory/attachments/capabilities")[2]["enabled"])
        self.assertEqual(MemoryStore.verify_backup(root/"memory.sqlite3")["schema_version"],4)

    def test_v4_agent_bundle_restores_active_and_archived_bytes(self):
        active = self.put(data=b"active fixture")
        archived = self.put(data=b"archived fixture")
        self.store.set_status("sergio", archived["id"], 0, "archived", confirm=True)
        agent = self.root/"agent.sqlite3"
        TaskStore(agent)
        bundle = self.root/"bundle"
        restored = self.root/"restored"
        manifest = export_bundle(self.v4, bundle, None, agent)
        self.assertEqual(manifest["row_counts"]["memory_attachments"], 2)
        self.assertEqual(verify_bundle(bundle), manifest)
        self.assertEqual(restore_bundle(bundle, restored), manifest)
        result = AttachmentStore(restored/"memory.sqlite3")
        self.assertEqual(result.read("sergio", active["id"]), (active, b"active fixture"))
        self.assertEqual(result.list("sergio", self.a, "archived")["items"][0]["revision"], 1)
        with self.assertRaises(KeyError): result.read("sergio", archived["id"])
        result.set_status("sergio", archived["id"], 1, "active", confirm=True)
        self.assertEqual(result.read("sergio", archived["id"])[1], b"archived fixture")
        self.assertEqual(LinkStore(restored/"memory.sqlite3").list("sergio", self.a)["items"][0]["id"], self.link["id"])
        self.assertEqual(FolderStore(restored/"memory.sqlite3").placement("sergio", self.a)["folder_id"], self.folder["id"])

    def test_duplicate_and_revision_race(self):
        def create(n):
            try: return self.put()
            except AttachmentConflict: return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            result = [r for r in pool.map(create, range(4)) if r]
        self.assertEqual(len(result), 1)
        def archive(n):
            try: return self.store.set_status("sergio", result[0]["id"], 0, "archived", confirm=True)
            except AttachmentConflict: return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            result = [r for r in pool.map(archive, range(4)) if r]
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["revision"], 1)

    def test_failed_migration_rolls_back_copy(self):
        source = self.root/"conflict.sqlite3"
        MemoryStore(self.v3).backup_to(source)
        with sqlite3.connect(source) as c:
            c.execute("CREATE INDEX idx_memory_attachments_scope ON memory_items(id)")
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        dest = self.root/"failed.sqlite3"
        with self.assertRaises(sqlite3.DatabaseError): create_attachment_staging(source, dest)
        self.assertEqual(MemoryStore.verify_backup(dest)["schema_version"], 3)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)

    def test_metadata_pages_no_blob_and_read_corruption_refused(self):
        for i in range(24):
            self.put(data=f"entry {i}".encode())
        first = self.store.list("sergio", self.a)
        self.assertEqual(first["total"], 24)
        self.assertEqual(len(first["items"]), 20)
        second = self.store.list("sergio", self.a, offset=20)
        self.assertEqual(len(second["items"]), 4)
        self.assertEqual(len({x["id"] for x in first["items"]+second["items"]}),24)
        self.assertTrue(all("contents" not in x for x in first["items"]+second["items"]))
        with self.assertRaises(ValueError): self.store.list("sergio", self.a, limit=21)
        with sqlite3.connect(self.v4) as c:
            c.execute("UPDATE memory_attachments SET contents=zeroblob(size) WHERE id=?", (first["items"][0]["id"],))
        with self.assertRaises(AttachmentUnavailable): self.store.read("sergio",first["items"][0]["id"])
