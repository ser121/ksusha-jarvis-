"""Synthetic actual CLI private metadata-only ledger; no text or DB writes."""
import hashlib,json,shutil,subprocess,sys,unittest
from memory import chat_export_draft as draft
from test_chat_export_preview import ID,OTHER,ROOT,PRIVATE,raw
from test_chat_export_draft import text_fixture
import test_chat_export_reconcile as fixtures

digest=fixtures.digest
PROFILE='chatgpt-offline-chat-provenance-ledger-v1'


def canonical(value):return (json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()


def group(cid,copy_hashes):
    data=raw(text_fixture(cid));input_sha=hashlib.sha256(data).hexdigest()
    intent={'profile':draft.PROFILE,'input_sha256':input_sha,'selected_conversation_ids':[cid]}
    selection=hashlib.sha256(canonical(intent)).hexdigest()
    artifact=draft.emit_private_draft(data,[cid],selection,confirm_plaintext=True)
    draft_sha=hashlib.sha256(artifact).hexdigest()
    provenance={'source_input_sha256':input_sha,'source_selection_sha256':selection,'reviewed_draft_sha256':draft_sha}
    rows=[]
    for item in json.loads(artifact)['conversations'][0]['messages']:
        mid=item['source_message_id'];meta={**provenance,'source_conversation_id':cid,'source_message_id':mid}
        content={'role':item['role'],'source_created_at_utc':item['created_at_utc'],'sequence':item['sequence'],'text_parts':item['text_parts']}
        rows.append({'source_message_id':mid,'source_conversation_id':cid,
                     'exact_record_sha256':hashlib.sha256(canonical({'content':content,'provenance':meta})).hexdigest()})
    return {'original_draft':provenance,'reviewed_copy_sha256':sorted(copy_hashes),'messages':sorted(rows,key=lambda x:x['source_message_id'])}


class LedgerCLI(unittest.TestCase):
    setUp=fixtures.ReconcileCLI.setUp
    stage=fixtures.ReconcileCLI.stage

    def invoke(self,left,right,args,*,confirm=True,left_sha=None,right_sha=None):
        cmd=[sys.executable,'-m','memory.chat_export_provenance_ledger','--left',str(left),'--right',str(right),
             '--left-sha256',left_sha or digest(left),'--right-sha256',right_sha or digest(right)]
        if confirm:cmd.append('--confirm-offline-copies')
        return subprocess.run(cmd+args,cwd=ROOT,env=self.env,capture_output=True,timeout=20)

    def check(self,left,right,groups,unique,identical):
        before={p.name:digest(p) for p in self.root.iterdir()}
        expected={'profile':PROFILE,'privacy':'private_metadata_identifiers','reviewed_copy_sha256':sorted([digest(left),digest(right)]),
                  'drafts':sorted(groups,key=lambda g:g['original_draft']['reviewed_draft_sha256']),
                  'source_origin_verified':False,'writes_performed':False,'live_merge_performed':False,'materialization_supported':False}
        artifact=canonical(expected);sha=hashlib.sha256(artifact).hexdigest()
        review=self.invoke(left,right,['--review']);self.assertEqual(review.returncode,0,review.stderr)
        self.assertEqual(json.loads(review.stdout),{'profile':PROFILE,'mode':'review_counts_only','source_copy_count':2,
            'original_draft_count':len(groups),'unique_message_count':unique,'identical_message_count':identical,
            'artifact_sha256':sha,'writes_performed':False,'source_origin_verified':False,
            'materialization_supported':False,'live_merge_performed':False})
        self.assertNotIn(ID.encode(),review.stdout)
        args=['--emit-private-ledger','--expected-artifact-sha256',sha,'--confirm-private-identifiers']
        result=self.invoke(left,right,args);self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout,artifact)
        self.assertEqual(self.invoke(right,left,args).stdout,artifact)
        for marker in (PRIVATE,'Привет','Ответ','Финал',str(self.root)):
            self.assertNotIn(marker.encode(),result.stdout)
        self.assertEqual({p.name:digest(p) for p in self.root.iterdir()},before)
        return args

    def test_disjoint_preserves_both_originals_and_identical_dedups(self):
        left=self.stage('left.db',text_fixture());right=self.stage('right.db',text_fixture(OTHER))
        self.check(left,right,[group(ID,[digest(left)]),group(OTHER,[digest(right)])],6,0)
        clone=self.root/'clone.db';shutil.copyfile(left,clone);clone.chmod(0o600)
        self.check(left,clone,[group(ID,[digest(left),digest(clone)])],3,3)

    def test_explicit_confirmation_hash_protected_and_conflict_refusals(self):
        left=self.stage('left.db',text_fixture());right=self.stage('right.db',text_fixture(OTHER))
        args=self.check(left,right,[group(ID,[digest(left)]),group(OTHER,[digest(right)])],6,0)
        changed=text_fixture();changed['mapping']['a']['message']['content']['parts']=['changed synthetic']
        conflict=self.stage('conflict.db',changed)
        before={p.name:digest(p) for p in self.root.iterdir()}
        cases=[(left,right,args[:-1],{}),(left,right,args,{'confirm':False}),
               (left,right,['--emit-private-ledger','--expected-artifact-sha256','0'*64,'--confirm-private-identifiers'],{}),
               (left,right,['--review'],{'left_sha':'0'*64}),(left,conflict,['--review'],{}),
               (left,self.ordinary,['--review'],{}),(left,left,['--review'],{}),
               (left,right,args+['--out',str(self.root/'not-created')],{})]
        for a,b,flags,kwargs in cases:
            result=self.invoke(a,b,flags,**kwargs)
            self.assertEqual(result.returncode,2);self.assertEqual(result.stdout,b'')
            self.assertNotIn(PRIVATE.encode(),result.stderr);self.assertNotIn(str(self.root).encode(),result.stderr)
        self.assertEqual({p.name:digest(p) for p in self.root.iterdir()},before)


if __name__=='__main__':unittest.main()
