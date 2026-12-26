"""Synthetic only: metadata projection, bounded rejection and CLI isolation."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from memory import chat_export_preview as preview

ID='16c64d17-9e97-4ad0-8d15-f03de0d446a0'
OTHER='29c64d17-9e97-4ad0-8d15-f03de0d446a0'
PRIVATE='synthetic-private-content-not-for-output'
ROOT=Path(__file__).resolve().parents[1]


def message(role, time=None, **extra):
    return {'author':{'role':role,'name':PRIVATE},'content':{'content_type':'text','parts':[PRIVATE]},
            'create_time':time, **extra}


def fixture(cid=ID):
    nodes={}
    for node,parent,msg in [('root',None,None),('sys','root',message('system')),
        ('u','sys',message('user',120)),('hidden','u',message('assistant',129,channel='analysis')),
        ('tool','hidden',message('tool')),('secret','tool',message('user',150,metadata={'is_user_system_message':True})),
        ('recipient','secret',message('assistant',151,recipient='private_tool')),
        ('a','recipient',message('assistant',100,channel='final')),('branch','u',{'malformed':PRIVATE}),
        ('next','a',message('user'))]:
        nodes[node]={'id':node,'parent':parent,'message':msg}
    return {'id':cid,'conversation_id':cid,'title':PRIVATE,'mapping':nodes,'current_node':'next'}


def raw(*items):
    return json.dumps(list(items),ensure_ascii=True).encode()


class ChatExportPreviewTests(unittest.TestCase):
    def test_inventory_and_selected_deterministic_roles_path_order(self):
        source=raw(fixture(OTHER),fixture())
        inventory=preview.preview(source)
        self.assertEqual(inventory,{'profile':preview.PROFILE,'mode':'inventory','conversation_count':2,
            'conversation_ids':[ID,OTHER],'writes_performed':False})
        result=preview.preview(source,selected_ids=[OTHER,ID])
        self.assertEqual(result,preview.preview(source,selected_ids=[ID,OTHER]))
        self.assertEqual([x['conversation_id'] for x in result['conversations']],[ID,OTHER])
        for row in result['conversations']:
            self.assertEqual(row['visible_message_count'],3)
            self.assertEqual(row['messages'],[
                {'sequence':1,'role':'user','created_at_utc':'1970-01-01T00:02:00.000000Z'},
                {'sequence':2,'role':'assistant','created_at_utc':'1970-01-01T00:01:40.000000Z'},
                {'sequence':3,'role':'user','created_at_utc':None}])
        self.assertNotIn(PRIVATE,json.dumps(result));self.assertNotIn(PRIVATE,json.dumps(inventory))

    def test_invalid_json_and_envelopes(self):
        for value in (b'',b'{}',b'[]',b'\xff',b'[{"id":1,"id":2}]',b'[NaN]',b'[1e999]',
                      b'['*2000+b']'*2000,raw(fixture(),fixture()),raw({'id':PRIVATE})):
            with self.subTest(value=value[:32]),self.assertRaises(preview.PreviewError):preview.preview(value)
        with patch.object(preview,'MAX_BYTES',10),self.assertRaises(preview.PreviewError):preview.preview(raw(fixture()))
        with patch.object(preview,'MAX_NODES',10),self.assertRaises(preview.PreviewError):preview.preview(raw(fixture(),fixture(OTHER)))
        with patch.object(preview,'MAX_CONVERSATIONS',1),self.assertRaises(preview.PreviewError):preview.preview(raw(fixture(),fixture(OTHER)))

    def test_selected_missing_cycles_node_mismatch_and_unselected_not_validated(self):
        for parent in ('missing','next','a'):
            changed=fixture(); changed['mapping']['a']['parent']=parent
            # Inventory does not pretend that selected ancestry is valid.
            self.assertEqual(preview.preview(raw(changed))['conversation_count'],1)
            with self.assertRaises(preview.PreviewError):preview.preview(raw(changed),selected_ids=[ID])
            self.assertEqual(preview.preview(raw(changed,fixture(OTHER)),selected_ids=[OTHER])['conversations'][0]['visible_message_count'],3)
        changed=fixture();changed['mapping']['a']['id']='different'
        with self.assertRaises(preview.PreviewError):preview.preview(raw(changed),selected_ids=[ID])
        for ids in ([],[OTHER],[ID,ID],[PRIVATE]):
            with self.assertRaises(preview.PreviewError):preview.preview(raw(fixture()),selected_ids=ids)

    def test_unsupported_visible_content_and_invalid_metadata(self):
        for alter in ({'content':{'content_type':'multimodal_text','parts':[PRIVATE]}},
                      {'content':{'content_type':'text','parts':[{'url':'https://synthetic.invalid'}]}},
                      {'content':{'content_type':'text','parts':['\ud800']}},
                      {'create_time':-1},{'create_time':True},{'create_time':'2026'},
                      {'metadata':{'is_visually_hidden_from_conversation':'true'}},
                      {'channel':'unknown'},{'author':{'role':'unknown'}}):
            changed=fixture();changed['mapping']['a']['message'].update(alter)
            with self.subTest(alter=alter),self.assertRaises(preview.PreviewError):preview.preview(raw(changed),selected_ids=[ID])
        changed=fixture();changed['mapping']['a']['message']['content']['parts']=['x'*100001]
        with self.assertRaises(preview.PreviewError):preview.preview(raw(changed),selected_ids=[ID])

    def test_actual_cli_success_refusal_and_no_database_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);sentinel=root/'sentinel.db';sentinel.write_bytes(b'synthetic sentinel')
            env={**os.environ,'MEMORY_DB_PATH':str(sentinel),'HOME':str(root),
                 'AI_API_KEY':PRIVATE,'HTTPS_PROXY':'http://synthetic.invalid:1','PYTHONDONTWRITEBYTECODE':'1'}
            command=[sys.executable,'-m','memory.chat_export_preview','--profile',preview.PROFILE,'--select',ID]
            result=subprocess.run(command,input=raw(fixture()),env=env,cwd=ROOT,capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0);self.assertEqual(result.stderr,b'')
            self.assertEqual(json.loads(result.stdout)['conversations'][0]['visible_message_count'],3)
            self.assertNotIn(PRIVATE.encode(),result.stdout)
            changed=fixture();changed['mapping']['next']['parent']=PRIVATE
            result=subprocess.run(command,input=raw(changed),env=env,cwd=ROOT,capture_output=True,timeout=10)
            self.assertEqual(result.returncode,2);self.assertEqual(result.stdout,b'')
            self.assertEqual(result.stderr,b'Conversation export preview refused\n')
            self.assertEqual(sentinel.read_bytes(),b'synthetic sentinel');self.assertEqual(set(root.iterdir()),{sentinel})


if __name__=='__main__':unittest.main()
