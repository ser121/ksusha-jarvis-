"""Synthetic-only actual CLI for read-only provenance reconciliation."""
from contextlib import closing
import hashlib,json,os,shutil,sqlite3,subprocess,sys,tempfile,unittest
from pathlib import Path
from memory import chat_export_draft as draft
from test_chat_export_preview import ID,OTHER,raw,ROOT,PRIVATE
from test_chat_export_draft import text_fixture


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def create_data(*convs):
    data=raw(*convs);ids=[c['id'] for c in convs]
    return draft.emit_private_draft(data,ids,draft.review(data,ids)['selection_sha256'],confirm_plaintext=True)


class ReconcileCLI(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.ordinary=self.root/'ordinary.db';self.ordinary.write_bytes(b'host sentinel')
        self.env={**os.environ,'HOME':str(self.root),'MEMORY_DB_PATH':str(self.ordinary),
                  'MEMORY_LEGACY_JSON_PATH':str(self.root/'legacy.json'),'AGENT_DB_PATH':str(self.root/'agent.db'),
                  'SESSION_DB_PATH':str(self.root/'session.db'),'AI_REMOTE_DURABLE_BUDGET_PATH':str(self.root/'budget.db'),
                  'AGENT_PLAN_RUNTIME_PATH':str(self.root/'runtime.db'),'AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH':str(self.root/'runtime-memory.db'),
                  'AI_API_KEY':PRIVATE,'PYTHONDONTWRITEBYTECODE':'1'}

    def stage(self,name,*convs):
        path=self.root/name;data=create_data(*convs)
        result=subprocess.run([sys.executable,'-m','memory.chat_export_stage','--stage-new',str(path),
                    '--expected-draft-sha256',hashlib.sha256(data).hexdigest(),'--confirm-isolated-stage'],
                    input=data,env=self.env,cwd=ROOT,capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        return path

    def run_reconcile(self,left,right,*,left_sha=None,right_sha=None,confirm=True):
        args=[sys.executable,'-m','memory.chat_export_reconcile','--source',str(left),'--target',str(right),
              '--source-sha256',left_sha or digest(left),'--target-sha256',right_sha or digest(right)]
        if confirm:args.append('--confirm-offline-copies')
        return subprocess.run(args,cwd=ROOT,env=self.env,capture_output=True,timeout=20)

    def assert_counts(self,left,right,new,identical,conflicting):
        before={p.name:digest(p) for p in self.root.iterdir()}
        result=self.run_reconcile(left,right)
        self.assertEqual(result.returncode,0,result.stderr)
        value=json.loads(result.stdout)
        self.assertEqual(value['new'],new);self.assertEqual(value['identical'],identical)
        self.assertEqual(value['conflicting'],conflicting);self.assertEqual(value['malformed'],0)
        self.assertEqual(value['source_count'],new+identical+conflicting)
        self.assertFalse(value['writes_performed']);self.assertFalse(value['source_origin_verified'])
        self.assertFalse(value['live_merge_performed']);self.assertNotIn(PRIVATE.encode(),result.stdout)
        self.assertNotIn(str(self.root).encode(),result.stdout)
        self.assertEqual({p.name:digest(p) for p in self.root.iterdir()},before)

    def assert_refused(self,left,right,**kwargs):
        before={p.name:digest(p) for p in self.root.iterdir() if p.is_file()}
        result=self.run_reconcile(left,right,**kwargs)
        self.assertEqual(result.returncode,2);self.assertEqual(result.stdout,b'')
        self.assertEqual(result.stderr,b'Offline chat reconciliation refused\n')
        self.assertEqual({p.name:digest(p) for p in self.root.iterdir() if p.is_file()},before)

    def test_identical_disjoint_and_conflicting_exact_provenance(self):
        left=self.stage('left.db',text_fixture())
        same=self.root/'same.db';shutil.copyfile(left,same);same.chmod(0o600)
        self.assert_counts(left,same,0,3,0)
        other=self.stage('other.db',text_fixture(OTHER));self.assert_counts(left,other,3,0,0)
        changed=text_fixture();changed['mapping']['a']['message']['content']['parts']=['changed synthetic']
        target=self.stage('changed.db',changed)
        # Even unchanged text has different reviewed provenance; no guessed merge.
        self.assert_counts(left,target,0,0,3)

    def test_identity_sha_protected_and_sidecar_refused(self):
        left=self.stage('left.db',text_fixture());other=self.stage('other.db',text_fixture(OTHER))
        self.assert_refused(left,other,confirm=False)
        self.assert_refused(left,other,left_sha='0'*64)
        self.assert_refused(left,left)
        self.assert_refused(left,self.ordinary)
        missing=self.root/'runtime.db';self.assert_refused(left,missing,right_sha='0'*64)
        sidecar=Path(str(other)+'-wal');sidecar.write_bytes(b'synthetic sidecar')
        self.assert_refused(left,other);sidecar.unlink()
        hard=self.root/'alias.db';hard.hardlink_to(other)
        self.assert_refused(left,hard)
        self.assertEqual(self.ordinary.read_bytes(),b'host sentinel')

    def test_malformed_duplicate_and_ordinary_target_refused_not_guessed(self):
        left=self.stage('left.db',text_fixture());other=self.stage('other.db',text_fixture(OTHER))
        for name,sql in [('ordinary',"UPDATE memory_items SET profile_id='sergio' WHERE rowid=(SELECT min(rowid) FROM memory_items)"),
                         ('duplicate',"UPDATE memory_items SET item_key=(SELECT item_key FROM memory_items LIMIT 1),source_ref=(SELECT source_ref FROM memory_items LIMIT 1),metadata_json=(SELECT metadata_json FROM memory_items LIMIT 1),content_json=(SELECT content_json FROM memory_items LIMIT 1)"),
                         ('malformed',"UPDATE memory_items SET metadata_json='{}'"), ('tampered',"UPDATE memory_items SET content_json=replace(content_json,'Привет','Изменено')")]:
            target=self.root/(name+'.db');shutil.copyfile(other,target);target.chmod(0o600)
            with closing(sqlite3.connect(target)) as db:
                db.execute(sql);db.commit()
            self.assert_refused(left,target)


if __name__=='__main__':unittest.main()
