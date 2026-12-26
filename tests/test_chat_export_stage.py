"""Synthetic actual CLI isolated create-only staged SQLite verification."""
import hashlib,json,os,sqlite3,subprocess,sys,tempfile,unittest
from pathlib import Path
from contextlib import closing
from memory import chat_export_draft as draft
from test_chat_export_preview import ID,OTHER,raw,ROOT,PRIVATE
from test_chat_export_draft import text_fixture


def fixture_bytes():
    data=raw(text_fixture(),text_fixture(OTHER));ids=[ID,OTHER]
    return draft.emit_private_draft(data,ids,draft.review(data,ids)['selection_sha256'],confirm_plaintext=True)


class StageCLI(unittest.TestCase):
    def test_create_only_rollback_and_configured_path_refusal(self):
        data=fixture_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);sentinel=root/'ordinary.db';sentinel.write_bytes(b'host sentinel')
            target=root/'new-stage.db';missing=root/'protected-missing.db'
            env={**os.environ,'HOME':str(root),'MEMORY_DB_PATH':str(sentinel),'MEMORY_LEGACY_JSON_PATH':str(missing),
                'AGENT_DB_PATH':str(root/'agent.db'),'SESSION_DB_PATH':str(root/'session.db'),
                'AI_REMOTE_DURABLE_BUDGET_PATH':str(root/'budget.db'),'AGENT_PLAN_RUNTIME_PATH':str(root/'runtime.db'),
                'AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH':str(root/'runtime-memory.db'),'PYTHONDONTWRITEBYTECODE':'1'}
            def run(args,data=data,expected=None):
                digest=expected or hashlib.sha256(data).hexdigest()
                return subprocess.run([sys.executable,'-m','memory.chat_export_stage','--expected-draft-sha256',digest,*args],
                    input=data,env=env,cwd=ROOT,capture_output=True,timeout=20)
            before=set(root.iterdir())
            result=run(['--preflight']);self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)['message_count'],6);self.assertEqual(set(root.iterdir()),before)
            for path in (sentinel,missing,root/'agent.db',root/'session.db',root/'budget.db',root/'runtime.db',root/'runtime-memory.db',root/'agent.db-wal'):
                denied=run(['--stage-new',str(path),'--confirm-isolated-stage'])
                self.assertEqual(denied.returncode,2);self.assertEqual(denied.stdout,b'')
                self.assertEqual(denied.stderr,b'Private chat draft staging refused\n')
            self.assertEqual(set(root.iterdir()),before)
            self.assertEqual(run(['--stage-new',str(target)]).returncode,2)
            self.assertEqual(run(['--stage-new',str(target),'--confirm-isolated-stage'],expected='0'*64).returncode,2)
            self.assertEqual(set(root.iterdir()),before)
            result=run(['--stage-new',str(target),'--confirm-isolated-stage']);self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)['message_count'],6)
            self.assertNotIn(PRIVATE.encode(),result.stdout);self.assertNotIn(str(target).encode(),result.stdout)
            self.assertEqual(target.stat().st_mode&0o777,0o600);self.assertEqual(target.stat().st_nlink,1)
            fingerprint=target.read_bytes()
            with closing(sqlite3.connect(target.as_uri()+'?mode=ro',uri=True)) as con:
                self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                self.assertEqual(con.execute('PRAGMA journal_mode').fetchone()[0],'delete')
                self.assertEqual(con.execute('SELECT DISTINCT profile_id FROM memory_items').fetchall(),[('chat_export_staged',)])
                self.assertEqual(con.execute('SELECT COUNT(DISTINCT source_ref) FROM memory_items').fetchone()[0],6)
                self.assertEqual(con.execute('SELECT COUNT(*) FROM memory_items WHERE profile_id="sergio"').fetchone()[0],0)
            self.assertEqual(run(['--stage-new',str(target),'--confirm-isolated-stage']).returncode,2)
            self.assertEqual(target.read_bytes(),fingerprint)
            self.assertEqual(sentinel.read_bytes(),b'host sentinel');self.assertEqual(set(root.iterdir()),before|{target})

    def test_injected_second_record_failure_never_publishes_partial_file(self):
        data=fixture_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/'new.db'
            env={**os.environ,'HOME':str(root),'MEMORY_DB_PATH':str(root/'ordinary.db'),'PYTHONDONTWRITEBYTECODE':'1'}
            code="""from memory import chat_export_stage as stage
import sys
original=stage.MemoryStore.add_item
calls=0
def injected(self,*args,**kwargs):
    global calls
    calls+=1
    if calls==2:raise RuntimeError('synthetic write failure')
    return original(self,*args,**kwargs)
stage.MemoryStore.add_item=injected
raise SystemExit(stage.main(sys.argv[1:]))
"""
            result=subprocess.run([sys.executable,'-c',code,'--stage-new',str(target),
                '--confirm-isolated-stage','--expected-draft-sha256',hashlib.sha256(data).hexdigest()],
                input=data,cwd=ROOT,env=env,capture_output=True,timeout=20)
            self.assertEqual(result.returncode,2);self.assertEqual(result.stdout,b'')
            self.assertEqual(result.stderr,b'Private chat draft staging refused\n')
            self.assertEqual(list(root.iterdir()),[])

    def test_strict_canonical_duplicate_provenance_and_capacity_refusal(self):
        data=fixture_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/'new.db'
            env={**os.environ,'HOME':str(root),'MEMORY_DB_PATH':str(root/'ordinary.db'),'PYTHONDONTWRITEBYTECODE':'1'}
            variants=[data+b' ']
            for mutation in ('duplicate','oversized','unknown','hidden_role','bad_sequence'):
                obj=json.loads(data);msg=obj['conversations'][0]['messages'][1]
                if mutation=='duplicate':msg['source_message_id']=obj['conversations'][0]['messages'][0]['source_message_id']
                elif mutation=='oversized':msg['text_parts']=['x'*17000]
                elif mutation=='unknown':msg['attachment']='synthetic.invalid'
                elif mutation=='hidden_role':msg['role']='system'
                else:msg['sequence']=True
                variants.append(draft.canonical(obj))
            for value in variants:
                result=subprocess.run([sys.executable,'-m','memory.chat_export_stage','--stage-new',str(target),
                    '--confirm-isolated-stage','--expected-draft-sha256',hashlib.sha256(value).hexdigest()],input=value,
                    cwd=ROOT,env=env,capture_output=True,timeout=20)
                self.assertEqual(result.returncode,2);self.assertEqual(result.stdout,b'')
                self.assertEqual(result.stderr,b'Private chat draft staging refused\n')
                self.assertEqual(list(root.iterdir()),[])

if __name__=='__main__':unittest.main()
