"""Actual offline workspace CLI, create-only and fixed safe asset boundary."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from projects.workspace import (ASSETS,FILES,MAX_REQUEST_BYTES,MAX_ASSET_BYTES,
    WorkspaceRefusal,canonical,create_project,inspect_project,draft_from_stdin,make_manifest,starter_assets)

DRAFT={"title":"Локальный <script>alert('x')</script> 😀","description":"Описание & «проект»"}
PID="demo-site"


def fingerprints(directory):
    return {p.name:(p.stat().st_mode,p.stat().st_ino,hashlib.sha256(p.read_bytes()).hexdigest())
            for p in directory.iterdir() if p.is_file() and not p.is_symlink()}


class ProjectWorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.base=Path(temp.name)
        self.root=self.base/"workspace";self.root.mkdir(mode=0o700)
        self.data=self.base/"ordinary-data";self.data.mkdir(mode=0o700)
        self.sentinel=self.data/"memory.db";self.sentinel.write_bytes(b"untouched")
        self.env={"PATH":os.defpath,"HOME":str(self.base),"TMPDIR":str(self.base),"LANG":"C.UTF-8",
                  "PYTHONDONTWRITEBYTECODE":"1","MEMORY_DB_PATH":str(self.sentinel),
                  "AGENT_DB_PATH":str(self.data/"agent.db"),"SESSION_DB_PATH":str(self.data/"session.db"),
                  "AI_REMOTE_DURABLE_BUDGET_PATH":str(self.data/"budget.db")}

    def tearDown(self):
        self.assertEqual(self.sentinel.read_bytes(),b"untouched")
        self.assertEqual(set(self.data.iterdir()),{self.sentinel})

    def cli(self,action,*,root=None,pid=PID,extra=(),draft=DRAFT):
        cmd=[sys.executable,"-m","projects.workspace",action,"--root",str(root or self.root),
             "--project-id",pid,*extra]
        raw=draft if isinstance(draft,bytes) else json.dumps(draft,ensure_ascii=False).encode()
        return subprocess.run(cmd,input=raw,env=self.env,capture_output=True,timeout=10)

    def refusal(self,result):
        self.assertEqual((result.returncode,result.stdout),(2,b""))
        self.assertNotIn(str(self.base).encode(),result.stderr)
        self.assertNotIn(DRAFT["title"].encode(),result.stderr)

    def create(self):
        result=self.cli("create",extra=("--confirm-create",))
        self.assertEqual((result.returncode,result.stderr),(0,b""))
        return json.loads(result.stdout)

    def inspect(self,digest):
        return self.cli("inspect",extra=("--confirm-read","--expect-manifest-sha256",digest))

    def test_actual_create_and_verified_inspect_are_local_and_create_only(self):
        unrelated=self.root/"existing-user.txt";unrelated.write_bytes(b"untouched existing")
        report=self.create();project=self.root/PID
        self.assertEqual(report["status"],"verified_static_starter")
        self.assertEqual(set(p.name for p in project.iterdir()),FILES)
        self.assertEqual(stat.S_IMODE(project.stat().st_mode),0o700)
        self.assertTrue(all(stat.S_IMODE(p.stat().st_mode)==0o600 and p.stat().st_nlink==1 for p in project.iterdir()))
        page=(project/"index.html").read_bytes()
        self.assertNotIn(b"<script>",page);self.assertIn(b"&lt;script&gt;",page)
        self.assertIn(b"default-src 'none'",page);self.assertIn(b'href="styles.css"',page)
        self.assertNotIn(b"https://",page)
        raw_manifest=(project/"manifest.json").read_bytes()
        self.assertEqual(report["manifest_sha256"],hashlib.sha256(raw_manifest).hexdigest())
        self.assertEqual(json.loads(raw_manifest),report["manifest"])
        self.assertNotIn(DRAFT["title"],json.dumps(report,ensure_ascii=False))
        self.assertFalse(report["published"]);self.assertFalse(report["executed"]);self.assertFalse(report["agent_execution_enabled"])
        before=fingerprints(project)
        checked=self.inspect(report["manifest_sha256"])
        self.assertEqual((checked.returncode,checked.stderr),(0,b""))
        self.assertEqual(json.loads(checked.stdout),report)
        self.refusal(self.inspect("0"*64))
        self.refusal(self.cli("create",extra=("--confirm-create",),draft={"title":"New","description":"Never overwrite"}))
        self.assertEqual(fingerprints(project),before)
        self.assertEqual(unrelated.read_bytes(),b"untouched existing")

    def test_explicit_bounds_traversal_and_root_guards(self):
        for result in (self.cli("create"),self.cli("inspect"),self.cli("inspect",extra=("--confirm-read",)),
               self.cli("create",extra=("--confirm-create","--confirm-read")),
               self.cli("create",root=self.data,extra=("--confirm-create",)),
               self.cli("create",root=self.base,extra=("--confirm-create",)),
               self.cli("create",root=self.root/"missing",extra=("--confirm-create",)),
               self.cli("create",root=str(self.root)+"/../workspace",extra=("--confirm-create",)),
               self.cli("create",root="workspace",extra=("--confirm-create",)),
               self.cli("create",pid="../ordinary-data",extra=("--confirm-create",)),
               self.cli("create",pid="/tmp/absolute",extra=("--confirm-create",)),
               self.cli("create",pid="x"*49,extra=("--confirm-create",)),
               self.cli("create",extra=("--confirm-create","--private="+str(self.base)))):
            self.refusal(result)
        self.root.chmod(0o755)
        self.refusal(self.cli("create",extra=("--confirm-create",)))
        self.root.chmod(0o700)
        for draft in (b"",b"\xff",b'{"title":"a","title":"b","description":"c"}',
                      b'{"title":"\\ud800","description":"c"}',b'{"title":"a","description":"c","path":"x"}',
                      b'{"title":NaN,"description":"c"}',b" "*(MAX_REQUEST_BYTES+1),
                      {"title":"x"*121,"description":"ok"},{"title":"ok","description":"x"*801},
                      {"title":"\n","description":"ok"}):
            self.refusal(self.cli("create",extra=("--confirm-create",),draft=draft))
        self.assertEqual(set(self.root.iterdir()),set())
        maximum={"title":"😀"*120,"description":"😀"*800}
        raw=json.dumps(maximum).encode();self.assertEqual(draft_from_stdin(raw),maximum)
        self.assertTrue(all(len(x)<=MAX_ASSET_BYTES for x in starter_assets(maximum).values()))

    def test_root_project_asset_symlink_and_hardlink_refusal(self):
        alias=self.base/"alias";alias.symlink_to(self.root,target_is_directory=True)
        self.refusal(self.cli("create",root=alias,extra=("--confirm-create",)))
        parent=self.base/"parent";parent.mkdir(mode=0o700);(parent/"workspace").mkdir(mode=0o700)
        parent_alias=self.base/"parent-alias";parent_alias.symlink_to(parent,target_is_directory=True)
        self.refusal(self.cli("create",root=parent_alias/"workspace",extra=("--confirm-create",)))
        dest=self.root/PID;dest.symlink_to(self.data,target_is_directory=True)
        self.refusal(self.cli("create",extra=("--confirm-create",)))
        self.refusal(self.inspect("0"*64))
        dest.unlink()
        report=self.create();asset=dest/"styles.css";original=asset.read_bytes()
        asset.unlink();asset.symlink_to(self.sentinel)
        self.refusal(self.inspect(report["manifest_sha256"]))
        asset.unlink();os.link(self.sentinel,asset)
        self.refusal(self.inspect(report["manifest_sha256"]))
        asset.unlink();asset.write_bytes(original);asset.chmod(0o600)
        asset.chmod(0o644);self.refusal(self.inspect(report["manifest_sha256"]))
        asset.unlink();os.mkfifo(asset,0o600)
        self.refusal(self.inspect(report["manifest_sha256"]))

    def test_corruption_rehashed_active_html_extra_files_and_manifest_mismatch(self):
        report=self.create();dest=self.root/PID;digest=report["manifest_sha256"]
        original=(dest/"index.html").read_bytes()
        (dest/"index.html").write_bytes(original+b"<script>bad()</script>")
        manifest=make_manifest(PID,{name:(dest/name).read_bytes() for name in ASSETS})
        (dest/"manifest.json").write_bytes(canonical(manifest))
        self.refusal(self.inspect(hashlib.sha256(canonical(manifest)).hexdigest()))
        (dest/"index.html").write_bytes(original)
        (dest/"manifest.json").write_bytes(canonical(report["manifest"])+b" ")
        self.refusal(self.inspect(digest))
        (dest/"manifest.json").write_bytes(canonical(report["manifest"]))
        (dest/"unexpected.txt").write_text("private not read")
        self.refusal(self.inspect(digest))
        self.assertEqual((dest/"unexpected.txt").read_text(),"private not read")
        (dest/"unexpected.txt").unlink()
        # A coherently replaced static draft is still not the reviewed manifest.
        new=starter_assets({"title":"Other","description":"Changed"})
        for name,value in new.items():(dest/name).write_bytes(value)
        (dest/"manifest.json").write_bytes(canonical(make_manifest(PID,new)))
        self.refusal(self.inspect(digest))

    def test_actual_create_revise_inspect_and_parent_provenance(self):
        old=self.create();source=self.root/PID;before=fingerprints(source)
        new_id="demo-site-v2";draft={"title":"Новая версия","description":"Изменённый текст"}
        flags=("--prior-project-id",PID,"--expect-prior-manifest-sha256",old["manifest_sha256"],"--confirm-revise")
        revised=self.cli("revise",pid=new_id,extra=flags,draft=draft)
        self.assertEqual((revised.returncode,revised.stderr),(0,b""))
        report=json.loads(revised.stdout)
        self.assertEqual(report["manifest"]["format_version"],2)
        self.assertEqual(report["manifest"]["parent"],{"project_id":PID,"manifest_sha256":old["manifest_sha256"]})
        self.assertEqual(report["project_id"],new_id)
        self.assertNotEqual(report["manifest_sha256"],old["manifest_sha256"])
        target=self.root/new_id;new_before=fingerprints(target)
        checked=self.cli("inspect",pid=new_id,extra=("--confirm-read","--expect-manifest-sha256",report["manifest_sha256"]))
        self.assertEqual((checked.returncode,checked.stderr),(0,b""))
        self.assertEqual(json.loads(checked.stdout),report)
        self.assertEqual(fingerprints(source),before)
        self.assertIn("Новая версия".encode(),(target/"index.html").read_bytes())
        self.refusal(self.cli("revise",pid=new_id,extra=flags,draft={"title":"Overwrite","description":"No"}))
        self.assertEqual(fingerprints(target),new_before)
        chain=self.cli("revise",pid="demo-site-v3",extra=("--prior-project-id",new_id,
             "--expect-prior-manifest-sha256",report["manifest_sha256"],"--confirm-revise"),draft=DRAFT)
        self.assertEqual(chain.returncode,0,chain.stderr)
        self.assertEqual(json.loads(chain.stdout)["manifest"]["parent"],{"project_id":new_id,"manifest_sha256":report["manifest_sha256"]})
        self.assertEqual(fingerprints(source),before)
        self.assertEqual(fingerprints(target),new_before)

    def test_revision_refuses_unreviewed_tampered_parent_same_id_and_collision(self):
        original=self.create();source=self.root/PID;before=fingerprints(source)
        digest=original["manifest_sha256"];flags=("--prior-project-id",PID,"--expect-prior-manifest-sha256",digest,"--confirm-revise")
        for result in (self.cli("revise",pid="new",extra=flags[:-1]),
                       self.cli("revise",pid=PID,extra=flags),
                       self.cli("revise",pid="new",extra=("--prior-project-id",PID,"--expect-prior-manifest-sha256","0"*64,"--confirm-revise")),
                       self.cli("revise",pid="new",extra=("--prior-project-id","missing","--expect-prior-manifest-sha256",digest,"--confirm-revise")),
                       self.cli("revise",pid="new",extra=("--prior-project-id","../ordinary-data","--expect-prior-manifest-sha256",digest,"--confirm-revise")),
                       self.cli("revise",pid="new",extra=(*flags,"--confirm-create"))):
            self.refusal(result)
        self.assertFalse((self.root/"new").exists())
        self.assertEqual(fingerprints(source),before)
        target=self.root/"new";target.symlink_to(self.data,target_is_directory=True)
        self.refusal(self.cli("revise",pid="new",extra=flags));self.assertTrue(target.is_symlink())
        target.unlink()
        (source/"index.html").write_bytes(b"tampered")
        tampered=fingerprints(source)
        self.refusal(self.cli("revise",pid="new",extra=flags))
        self.assertFalse(target.exists());self.assertEqual(fingerprints(source),tampered)
        (source/"index.html").write_bytes(starter_assets(DRAFT)["index.html"])
        revised=self.cli("revise",pid="new",extra=flags)
        self.assertEqual(revised.returncode,0,revised.stderr)
        report=json.loads(revised.stdout)
        manifest=report["manifest"];manifest["parent"]["project_id"]="new"
        altered=canonical(manifest);(target/"manifest.json").write_bytes(altered)
        self.refusal(self.cli("inspect",pid="new",extra=("--confirm-read","--expect-manifest-sha256",hashlib.sha256(altered).hexdigest())))
        self.assertEqual(fingerprints(source),before)

    def test_no_network_process_or_database_access(self):
        with patch("socket.socket",side_effect=AssertionError("unexpected network")), \
             patch("subprocess.Popen",side_effect=AssertionError("unexpected process")), \
             patch("sqlite3.connect",side_effect=AssertionError("unexpected database")):
            with self.assertRaises(WorkspaceRefusal):create_project(str(self.root),PID,DRAFT)
            report=create_project(str(self.root),PID,DRAFT,confirm=True)
            self.assertEqual(inspect_project(str(self.root),PID,expected_digest=report["manifest_sha256"],confirm=True),report)


if __name__=="__main__":
    unittest.main()
