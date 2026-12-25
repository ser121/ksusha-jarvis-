"""Synthetic-only CLI union manifest, no SQLite output or merge."""
import hashlib,json,shutil,subprocess,sys,unittest
from memory import chat_export_reconcile as reconciliation
from test_chat_export_preview import ID,OTHER,ROOT,PRIVATE
from test_chat_export_draft import text_fixture
import test_chat_export_reconcile as fixtures

digest=fixtures.digest


class UnionPreflightCLI(unittest.TestCase):
    setUp=fixtures.ReconcileCLI.setUp
    stage=fixtures.ReconcileCLI.stage

    def run_union(self,left,right,*,left_sha=None,right_sha=None,confirm=True,extra=()):
        args=[sys.executable,'-m','memory.chat_export_union','--left',str(left),'--right',str(right),
              '--left-sha256',left_sha or digest(left),'--right-sha256',right_sha or digest(right)]
        if confirm:args.append('--confirm-offline-union-preflight')
        return subprocess.run(args+list(extra),cwd=ROOT,env=self.env,capture_output=True,timeout=20)

    def check(self,left,right,left_only,right_only,identical):
        snapshot={p.name:digest(p) for p in self.root.iterdir()}
        result=self.run_union(left,right)
        self.assertEqual(result.returncode,0,result.stderr)
        value=json.loads(result.stdout)
        self.assertEqual(value['left_only'],left_only);self.assertEqual(value['right_only'],right_only)
        self.assertEqual(value['identical'],identical);self.assertEqual(value['union_count'],left_only+right_only+identical)
        self.assertEqual(value['conflicting'],0);self.assertFalse(value['materialization_supported'])
        self.assertEqual(value['requires_multi_draft_schema'],bool(left_only or right_only))
        self.assertFalse(value['writes_performed']);self.assertFalse(value['source_origin_verified'])
        self.assertFalse(value['live_merge_performed']);self.assertNotIn(PRIVATE.encode(),result.stdout)
        self.assertNotIn(str(self.root).encode(),result.stdout);self.assertNotIn(ID.encode(),result.stdout)
        records={**reconciliation.inventory(left),**reconciliation.inventory(right)}
        binding={'profile':'chatgpt-offline-chat-union-preflight-v1','reviewed_copy_sha256':sorted([digest(left),digest(right)]),
                 'records':[{'source_message_id':mid,'source_conversation_id':cid,'exact_record_sha256':d}
                            for mid,(cid,d) in sorted(records.items())]}
        independent=hashlib.sha256((json.dumps(binding,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()
        self.assertEqual(value['union_manifest_sha256'],independent)
        self.assertEqual({p.name:digest(p) for p in self.root.iterdir()},snapshot)
        return value

    def denied(self,left,right,**kwargs):
        before={p.name:digest(p) for p in self.root.iterdir() if p.is_file()}
        result=self.run_union(left,right,**kwargs)
        self.assertEqual(result.returncode,2);self.assertEqual(result.stdout,b'')
        self.assertNotIn(PRIVATE.encode(),result.stderr);self.assertNotIn(str(self.root).encode(),result.stderr)
        self.assertEqual({p.name:digest(p) for p in self.root.iterdir() if p.is_file()},before)

    def test_identical_disjoint_union_count_and_order_invariant_hash(self):
        left=self.stage('left.db',text_fixture())
        clone=self.root/'clone.db';shutil.copyfile(left,clone);clone.chmod(0o600)
        self.check(left,clone,0,0,3)
        other=self.stage('other.db',text_fixture(OTHER))
        a=self.check(left,other,3,3,0);b=self.check(other,left,3,3,0)
        self.assertEqual(a['union_manifest_sha256'],b['union_manifest_sha256'])

    def test_conflicting_shared_uuid_and_divergent_conversation_refused(self):
        left=self.stage('left.db',text_fixture())
        altered=text_fixture();altered['mapping']['a']['message']['content']['parts']=['changed synthetic']
        changed=self.stage('changed.db',altered);self.denied(left,changed)
        # Same conversation but different source messages: no inferred branch merge.
        altered=text_fixture();alternate=text_fixture(OTHER)
        for nid in ('u','a','next'):
            altered['mapping'][nid]['message']['id']=alternate['mapping'][nid]['message']['id']
        divergent=self.stage('divergent.db',altered);self.denied(left,divergent)
        # Same source message IDs under a different conversation are also ambiguous.
        altered=text_fixture(OTHER);original=text_fixture()
        for nid in ('u','a','next'):
            altered['mapping'][nid]['message']['id']=original['mapping'][nid]['message']['id']
        crossing=self.stage('crossing.db',altered);self.denied(left,crossing)

    def test_protected_alias_missing_confirmation_bad_digest_no_output_option(self):
        left=self.stage('left.db',text_fixture());other=self.stage('other.db',text_fixture(OTHER))
        self.denied(left,other,confirm=False);self.denied(left,other,left_sha='0'*64)
        self.denied(left,left);self.denied(left,self.ordinary)
        self.denied(left,other,extra=('--out',str(self.root/'new.db')))
        self.assertFalse((self.root/'new.db').exists())
        hard=self.root/'alias.db';hard.hardlink_to(other);self.denied(left,hard)

if __name__=='__main__':unittest.main()
