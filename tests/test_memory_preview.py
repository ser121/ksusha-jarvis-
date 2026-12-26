import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import main
from memory.ranked_search import ranked_json_bytes
from memory.sqlite_store import (MemoryStore, MAX_MEMORY_PAGE_BYTES, MAX_MEMORY_PAGE_OFFSET,
                                 MAX_MEMORY_PAGE_LIMIT)
from test_http_integration import env_for, local_api, request


class MemoryPreviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = MemoryStore(self.root / "memory.sqlite3")

    def test_owner_counts_and_pages_never_include_archived_or_shared(self):
        self.store.create_profile("other","Synthetic")
        self.store.create_profile("shared","Synthetic shared","shared")
        for profile in ("other","shared"):
            self.store.add_item(profile,"fact","OTHER PRIVATE","other")
        archived=self.store.add_item("sergio","fact","ARCHIVED","old")
        self.store.archive_item(archived,changed_by="sergio")
        ids=[self.store.add_item("sergio","project",f"Проект {i}",f"тест {i}") for i in range(25)]
        self.store.add_item("sergio","event","Событие","fixture")
        self.store.add_item("sergio","conversation_note","Разговор","fixture")
        with patch.object(MemoryStore,"_item_from_row",side_effect=AssertionError("full row forbidden")):
            first=self.store.list_preview_page("sergio",folder="projects")
            second=self.store.list_preview_page("sergio",folder="projects",offset=first["next_offset"])
            notes=self.store.list_preview_page("sergio",folder="notes")
        self.assertEqual(first["total_active"],27)
        self.assertEqual(first["counts"]["project"],25)
        self.assertEqual(first["counts"]["fact"],0)
        self.assertEqual(first["page_total"],25)
        self.assertEqual(first["next_offset"],20)
        self.assertEqual(second["next_offset"],None)
        self.assertEqual(set(x["id"] for x in first["items"]+second["items"]),set(ids))
        self.assertEqual(len(first["items"]+second["items"]),25)
        self.assertEqual(notes["page_total"],2)
        self.assertNotIn("OTHER PRIVATE",str(first))
        self.assertNotIn("ARCHIVED",str(first))

    def test_large_unicode_and_control_fields_are_projected_not_extracted(self):
        marker="PRIVATE_TAIL_DO_NOT_RETURN"
        for i in range(MAX_MEMORY_PAGE_LIMIT):
            self.store.add_item("sergio","fact","\x01"*800+"финиш",("😀\u0000"*10000)+marker,
                                key="и"*1000,metadata={"private":marker},source_ref=marker)
        data=self.store.list_preview_page("sergio")
        self.assertEqual(data["total_active"],MAX_MEMORY_PAGE_LIMIT)
        self.assertEqual(len(data["items"])+data["omitted"],MAX_MEMORY_PAGE_LIMIT)
        self.assertTrue(data["items"])
        self.assertLessEqual(len(ranked_json_bytes(data)),MAX_MEMORY_PAGE_BYTES)
        self.assertNotIn(marker,json.dumps(data,ensure_ascii=False))
        for item in data["items"]:
            self.assertTrue(item["preview_truncated"])
            self.assertLessEqual(len(item["title"]),160)
            self.assertLessEqual(len(item["item_key"]),80)
            self.assertLessEqual(len(item["content"]),320)
            self.assertNotIn("metadata",item)
            self.assertNotIn("source_ref",item)

    def test_small_string_preview_and_exact_editor_preserved(self):
        id=self.store.add_item("sergio","fact","Ксюша","Привет 😀")
        page=self.store.list_preview_page("sergio")
        self.assertEqual(page["items"][0]["content"],"Привет 😀")
        self.assertFalse(page["items"][0]["preview_truncated"])
        self.assertEqual(self.store.list_items("sergio")[0]["id"],id)
        self.assertEqual(self.store.list_items("sergio")[0]["content"],"Привет 😀")

    def test_invalid_historical_id_is_omitted_but_counted(self):
        id=self.store.add_item("sergio","fact","Fixture","sample")
        # No production data: bypass store only for synthetic damaged row.
        with sqlite3.connect(self.store.db_path) as c:
            c.execute("UPDATE memory_items SET id=? WHERE id=?",("x"*129,id))
        page=self.store.list_preview_page("sergio")
        self.assertEqual(page["total_active"],1)
        self.assertEqual(page["scanned"],1)
        self.assertEqual(page["omitted"],1)
        self.assertEqual(page["items"],[])
        self.assertEqual(page["next_offset"],None)

    def test_invalid_bounds_and_offset_past_end(self):
        for args in ({"offset":-1},{"offset":MAX_MEMORY_PAGE_OFFSET+1},{"limit":0},
                     {"limit":MAX_MEMORY_PAGE_LIMIT+1},{"folder":"other-profile"},{"limit":True}):
            with self.subTest(args=args),self.assertRaises(ValueError):
                self.store.list_preview_page("sergio",**args)
        page=self.store.list_preview_page("sergio",offset=20)
        self.assertEqual(page["scanned"],0);self.assertIsNone(page["next_offset"])

    def test_actual_http_requires_auth_and_counts_are_server_owned(self):
        self.store.create_profile("other","Synthetic")
        self.store.add_item("other","project","PRIVATE OTHER","not owner")
        self.store.add_item("sergio","project","Проект","fixture")
        with local_api(env_for(self.root)) as port:
            self.assertEqual(request(port,"/v2/memory/page",auth=False)[0],401)
            status,headers,data=request(port,"/v2/memory/page?folder=projects&profile_id=other&limit=1")
            self.assertEqual(status,200)
            self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertEqual(data["total_active"],1)
            self.assertEqual(data["items"][0]["title"],"Проект")
            self.assertNotIn("PRIVATE OTHER",str(data))
            for path in ("/v2/memory/page?limit=21","/v2/memory/page?folder=other","/v2/memory/page?offset=-1"):
                self.assertEqual(request(port,path)[0],422)
