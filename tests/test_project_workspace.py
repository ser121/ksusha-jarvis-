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
import zipfile
from unittest.mock import patch

from projects.workspace import (ASSETS,FILES,MAX_REQUEST_BYTES,MAX_ASSET_BYTES,
    WorkspaceRefusal,canonical,create_project,inspect_project,draft_from_stdin,make_manifest,starter_assets,
    export_project,MAX_EXPORT_BYTES)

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

    def export_cli(self,digest,destination,*,pid=PID,extra=(),confirm=True):
        flags=("--export-root",str(destination),"--expect-manifest-sha256",digest)
        if confirm:flags+=("--confirm-plaintext-export",)
        return self.cli("export",pid=pid,extra=(*flags,*extra),draft=b"")

    def test_actual_create_revise_export_deterministic_zip_and_independent_extraction(self):
        old=self.create()
        revised=self.cli("revise",pid="demo-site-v2",extra=("--prior-project-id",PID,
            "--expect-prior-manifest-sha256",old["manifest_sha256"],"--confirm-revise"),
            draft={"title":"Новая версия 😀","description":"Текст & <script>не код</script>"})
        self.assertEqual(revised.returncode,0,revised.stderr)
        version=json.loads(revised.stdout);digest=version["manifest_sha256"]
        source=self.root/"demo-site-v2";before=fingerprints(source);original=fingerprints(self.root/PID)
        destinations=[self.base/name for name in ("export-one","export-two")]
        for destination in destinations:destination.mkdir(mode=0o700)
        reports=[]
        for destination in destinations:
            result=self.export_cli(digest,destination,pid="demo-site-v2")
            self.assertEqual((result.returncode,result.stderr),(0,b""))
            report=json.loads(result.stdout);reports.append(report)
            self.assertEqual(report["archive_name"],"demo-site-v2.zip")
            self.assertEqual(report["manifest_sha256"],digest)
            self.assertTrue(report["plaintext"])
            for flag in ("published","transferred","executed","agent_execution_enabled"):self.assertFalse(report[flag])
            self.assertNotIn("Новая версия".encode(),result.stdout)
            self.assertNotIn(str(self.base).encode(),result.stdout)
            self.assertEqual(set(destination.iterdir()),{destination/report["archive_name"]})
        self.assertEqual(reports[0],reports[1])
        archive_path=destinations[0]/"demo-site-v2.zip";raw=archive_path.read_bytes()
        self.assertEqual(raw,(destinations[1]/archive_path.name).read_bytes())
        self.assertEqual(len(raw),reports[0]["size_bytes"]);self.assertLessEqual(len(raw),MAX_EXPORT_BYTES)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),reports[0]["archive_sha256"])
        self.assertEqual(stat.S_IMODE(archive_path.stat().st_mode),0o600)
        # Independent strict verifier in the test, not a production archive
        # importer. Check fixed member names, metadata, size, hashes and CRC
        # BEFORE manually extracting the exact allowlisted bytes.
        allowed={"README.md","draft.json","index.html","manifest.json","styles.css"}
        with zipfile.ZipFile(archive_path,"r") as archive:
            entries=archive.infolist()
            self.assertEqual([entry.filename for entry in entries],sorted(allowed))
            self.assertEqual(archive.comment,b"");self.assertIsNone(archive.testzip())
            for entry in entries:
                self.assertIn(entry.filename,allowed);self.assertFalse(entry.is_dir())
                self.assertEqual(entry.compress_type,zipfile.ZIP_STORED)
                self.assertEqual(entry.compress_size,entry.file_size)
                self.assertLessEqual(entry.file_size,MAX_ASSET_BYTES)
                self.assertEqual(entry.date_time,(1980,1,1,0,0,0))
                self.assertEqual(entry.external_attr>>16,stat.S_IFREG|0o600)
                self.assertEqual(entry.extra,b"");self.assertEqual(entry.comment,b"")
            data={entry.filename:archive.read(entry) for entry in entries}
        self.assertEqual(hashlib.sha256(data["manifest.json"]).hexdigest(),digest)
        manifest=json.loads(data["manifest.json"])
        self.assertEqual(manifest,version["manifest"])
        self.assertEqual(manifest["parent"],{"project_id":PID,"manifest_sha256":old["manifest_sha256"]})
        self.assertEqual({row["name"] for row in manifest["assets"]},allowed-{"manifest.json"})
        for row in manifest["assets"]:
            self.assertEqual(len(data[row["name"]]),row["size_bytes"])
            self.assertEqual(hashlib.sha256(data[row["name"]]).hexdigest(),row["sha256"])
        extracted=self.base/"strict-test-extraction";extracted.mkdir(mode=0o700)
        for name in sorted(allowed):
            # No extractall or archive-derived path. The destination names
            # are known constants, and the data was independently verified.
            path=extracted/name
            with path.open("xb") as file:file.write(data[name])
            self.assertEqual(path.read_bytes(),(source/name).read_bytes())
        self.assertNotIn(b"<script>",(extracted/"index.html").read_bytes())
        self.assertIn(b"&lt;script&gt;",(extracted/"index.html").read_bytes())
        out_before=fingerprints(destinations[0])
        self.refusal(self.export_cli(digest,destinations[0],pid="demo-site-v2"))
        self.assertEqual(fingerprints(destinations[0]),out_before)
        self.assertEqual(fingerprints(source),before);self.assertEqual(fingerprints(self.root/PID),original)

    def test_export_refuses_unreviewed_paths_aliases_extra_assets_and_overwrite(self):
        report=self.create();digest=report["manifest_sha256"];project=self.root/PID
        destination=self.base/"export";destination.mkdir(mode=0o700)
        nested=self.root/"nested";nested.mkdir(mode=0o700)
        alias=self.base/"export-alias";alias.symlink_to(destination,target_is_directory=True)
        for result in (self.export_cli(digest,destination,confirm=False),
                       self.export_cli("0"*64,destination),
                       self.export_cli(digest,self.root),
                       self.export_cli(digest,nested),
                       self.export_cli(digest,self.data),
                       self.export_cli(digest,self.base/"missing"),
                       self.export_cli(digest,alias),
                       self.export_cli(digest,str(destination)+"/../export"),
                       self.export_cli(digest,destination,pid="../ordinary-data"),
                       self.export_cli(digest,destination,extra=("--confirm-read",)),
                       self.cli("inspect",extra=("--confirm-read","--expect-manifest-sha256",digest,"--export-root",str(destination)))):
            self.refusal(result)
        self.assertEqual(set(destination.iterdir()),set())
        target=destination/(PID+".zip")
        target.symlink_to(self.sentinel);self.refusal(self.export_cli(digest,destination));self.assertTrue(target.is_symlink())
        target.unlink();os.link(self.sentinel,target);self.refusal(self.export_cli(digest,destination));target.unlink()
        target.write_bytes(b"existing private export");before=fingerprints(destination)
        self.refusal(self.export_cli(digest,destination));self.assertEqual(fingerprints(destination),before)
        target.unlink()
        extra=project/"private-extra.txt";extra.write_bytes(b"private not exported")
        self.refusal(self.export_cli(digest,destination));self.assertEqual(extra.read_bytes(),b"private not exported")
        self.assertEqual(set(destination.iterdir()),set());extra.unlink()
        asset=project/"index.html";original=asset.read_bytes();asset.write_bytes(b"unreviewed")
        self.refusal(self.export_cli(digest,destination));self.assertEqual(set(destination.iterdir()),set())
        asset.write_bytes(original)
        before=fingerprints(project)
        with patch("socket.socket",side_effect=AssertionError("unexpected network")), \
             patch("subprocess.Popen",side_effect=AssertionError("unexpected process")), \
             patch("sqlite3.connect",side_effect=AssertionError("unexpected database")):
            with self.assertRaises(WorkspaceRefusal):
                export_project(str(self.root),PID,str(destination),expected_digest=digest)
            result=export_project(str(self.root),PID,str(destination),expected_digest=digest,confirm_plaintext=True)
            self.assertFalse(result["transferred"])
        self.assertEqual(fingerprints(project),before)

    def test_no_network_process_or_database_access(self):
        with patch("socket.socket",side_effect=AssertionError("unexpected network")), \
             patch("subprocess.Popen",side_effect=AssertionError("unexpected process")), \
             patch("sqlite3.connect",side_effect=AssertionError("unexpected database")):
            with self.assertRaises(WorkspaceRefusal):create_project(str(self.root),PID,DRAFT)
            report=create_project(str(self.root),PID,DRAFT,confirm=True)
            self.assertEqual(inspect_project(str(self.root),PID,expected_digest=report["manifest_sha256"],confirm=True),report)



# These are separate, actual CLI flows; the legacy starter remains byte-identical.
BUSINESS={"kind":"business-v1","title":"Мастерская «Пример»","description":"Демонстрационная страница",
          "services":[{"name":"Консультация","description":"Описание первого раздела"},
                      {"name":"Эскиз","description":"Без платежей <script>bad()</script>"}],
          "about":"Только синтетические материалы","contact":"Контакт появится после согласования"}


class BusinessSiteTests(unittest.TestCase):
    setUp=ProjectWorkspaceTests.setUp
    tearDown=ProjectWorkspaceTests.tearDown
    cli=ProjectWorkspaceTests.cli
    refusal=ProjectWorkspaceTests.refusal
    inspect=ProjectWorkspaceTests.inspect
    def business_create(self):
        result=self.cli("create",extra=("--confirm-create",),draft=BUSINESS)
        self.assertEqual((result.returncode,result.stderr),(0,b""))
        return json.loads(result.stdout)

    def test_business_actual_sections_single_field_edit_and_exact_export(self):
        first=self.business_create();source=self.root/PID;before=fingerprints(source)
        self.assertEqual(first["status"],"verified_business_site")
        self.assertEqual(first["manifest"]["kind"],"k01-local-business-site")
        self.assertFalse(first["published"]);self.assertFalse(first["agent_execution_enabled"])
        raw=(source/"index.html").read_bytes()
        for name in (b"services",b"about",b"contact"):
            self.assertIn(b'id="'+name+b'"',raw);self.assertIn(b'href="#'+name+b'"',raw)
        self.assertIn(b"&lt;script&gt;",raw)
        self.assertNotIn(b"<script>",raw);self.assertNotIn(b"<form",raw);self.assertNotIn(b"https://",raw)
        self.assertNotIn(b"mailto:",raw);self.assertIn(b'default-src \'none\'',raw)
        self.assertEqual(self.inspect(first["manifest_sha256"]).returncode,0)
        new="business-v2";changed="Отдельный обновлённый элемент & проверка"
        flags=("--prior-project-id",PID,"--expect-prior-manifest-sha256",first["manifest_sha256"],"--confirm-edit")
        edited=self.cli("edit",pid=new,extra=flags,draft={"field":"service-2-description","value":changed})
        self.assertEqual((edited.returncode,edited.stderr),(0,b""))
        second=json.loads(edited.stdout);dest=self.root/new
        self.assertEqual(second["manifest"]["parent"],{"project_id":PID,"manifest_sha256":first["manifest_sha256"]})
        expected=json.loads(json.dumps(BUSINESS));expected["services"][1]["description"]=changed
        self.assertEqual(json.loads((dest/"draft.json").read_bytes()),expected)
        self.assertEqual((dest/"styles.css").read_bytes(),(source/"styles.css").read_bytes())
        self.assertEqual(fingerprints(source),before)
        self.assertIn(changed.replace("&","&amp;").encode(),(dest/"index.html").read_bytes())
        self.assertEqual(self.cli("inspect",pid=new,extra=("--confirm-read","--expect-manifest-sha256",second["manifest_sha256"])).returncode,0)
        out=self.base/"out";out.mkdir(mode=0o700);export=self.cli("export",pid=new,extra=("--export-root",str(out),"--expect-manifest-sha256",second["manifest_sha256"],"--confirm-plaintext-export"))
        self.assertEqual(export.returncode,0,export.stderr)
        with zipfile.ZipFile(out/(new+".zip")) as zipped:
            self.assertEqual(set(zipped.namelist()),FILES)
            self.assertIsNone(zipped.testzip())
            self.assertTrue(all(zipped.read(name)==(dest/name).read_bytes() for name in FILES))
        self.assertEqual(fingerprints(source),before)

    def test_business_refuses_unreviewed_ambiguous_invalid_or_noop_edits(self):
        first=self.business_create();source=self.root/PID;before=fingerprints(source)
        flags=("--prior-project-id",PID,"--expect-prior-manifest-sha256",first["manifest_sha256"],"--confirm-edit")
        for draft in ({"field":"service-0-name","value":"x"},{"field":"services.0.name","value":"x"},
                      {"field":"service-3-name","value":"x"},{"field":"title","value":BUSINESS["title"]},
                      {"field":"title","value":""},{"field":"title","value":"x"*101},
                      {"field":"about","value":"x\n"}, {"field":"contact","value":True},
                      {"field":"about","value":"x","extra":"unreviewed"},
                      b'{"field":"title","field":"about","value":"x"}'):
            self.refusal(self.cli("edit",pid="candidate",extra=flags,draft=draft))
        for extra in (flags[:-1],(*flags,"--confirm-revise"),
                      ("--prior-project-id",PID,"--expect-prior-manifest-sha256","0"*64,"--confirm-edit")):
            self.refusal(self.cli("edit",pid="candidate",extra=extra,draft={"field":"title","value":"x"}))
        self.refusal(self.cli("edit",pid=PID,extra=flags,draft={"field":"title","value":"x"}))
        self.assertEqual(fingerprints(source),before);self.assertFalse((self.root/"candidate").exists())
        self.refusal(self.cli("create",pid="candidate",extra=("--confirm-create","--confirm-edit"),draft=BUSINESS))
        legacy=self.cli("create",pid="legacy",extra=("--confirm-create",))
        self.assertEqual(legacy.returncode,0)
        self.refusal(self.cli("edit",pid="candidate",extra=("--prior-project-id","legacy",
            "--expect-prior-manifest-sha256",json.loads(legacy.stdout)["manifest_sha256"],"--confirm-edit"),
            draft={"field":"title","value":"x"}))
        self.assertFalse((self.root/"candidate").exists())

    def test_business_schema_bounds_and_rehashed_active_content_refused(self):
        for draft in ({**BUSINESS,"services":[]},{**BUSINESS,"services":BUSINESS["services"]*2},
                      json.dumps({**BUSINESS,"title":"\ud800"}).encode(),{**BUSINESS,"services":[{"name":"x","description":"x","href":"https://example.invalid"}]},
                      {**BUSINESS,"contact":"x"*101},{**BUSINESS,"kind":"arbitrary-html"}):
            self.refusal(self.cli("create",extra=("--confirm-create",),draft=draft))
        maximum={"kind":"business-v1","title":"😀"*100,"description":"😀"*180,
                 "services":[{"name":"😀"*80,"description":"😀"*160}]*3,
                 "about":"😀"*180,"contact":"😀"*100}
        self.assertEqual(self.cli("create",pid="maximum",extra=("--confirm-create",),draft=maximum).returncode,0)
        first=self.business_create();dest=self.root/PID
        (dest/"index.html").write_bytes((dest/"index.html").read_bytes()+b"<form action='https://invalid'></form>")
        raw=canonical(make_manifest(PID,{name:(dest/name).read_bytes() for name in ASSETS},business=True))
        (dest/"manifest.json").write_bytes(raw)
        self.refusal(self.inspect(hashlib.sha256(raw).hexdigest()))

if __name__=="__main__":
    unittest.main()
