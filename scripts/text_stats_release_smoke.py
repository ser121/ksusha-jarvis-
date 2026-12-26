"""Synthetic-only offline utility smoke; no actual owner input or persistence."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from agent.tools import ToolRegistry

MARKER = 'K-01 offline text statistics exact Unicode/no runtime grant: OK'


def require(condition, label):
    if not condition:
        raise RuntimeError('Synthetic text utility smoke failed: ' + label)


def smoke():
    with tempfile.TemporaryDirectory(prefix='k01-text-stats-', dir='/tmp') as tmp:
        root = Path(tmp)
        sentinel = root/'sentinel.db'
        sentinel.write_bytes(b'synthetic sentinel')
        missing = root/'not-created.db'
        env = {'PATH':os.defpath,'HOME':str(root),'TMPDIR':str(root),'LANG':'C.UTF-8',
               'PYTHONDONTWRITEBYTECODE':'1','AGENT_DB_PATH':str(sentinel),'MEMORY_DB_PATH':str(sentinel),
               'SESSION_DB_PATH':str(missing)}
        def cli(args, raw=b''):
            return subprocess.run([sys.executable,'-m','agent.text_stats',*args],input=raw,env=env,
                                  capture_output=True,timeout=10)
        text = 'Привет, мир! 😀\r\n\nе\u0301ж 42\n'
        result=cli([],json.dumps({'text':text},ensure_ascii=False).encode())
        require(result.returncode==0 and not result.stderr,'actual CLI')
        expected={'tool':'text.stats','stats':{'characters':24,'utf8_bytes':39,
            'non_whitespace_characters':17,'words':4,'lines':3,'blank_lines':1,
            'longest_line_characters':14},'persisted':False,'agent_execution_enabled':False}
        require(json.loads(result.stdout)==expected and text.encode() not in result.stdout,'exact boundary metrics only')
        report=cli(['--catalog']);require(report.returncode==0 and not report.stderr,'catalog')
        contract=json.loads(report.stdout)
        require(contract['ordinary_agent_enabled'] is False and contract['staged_agent_enabled'] is False
                and 'text.stats' not in [r['name'] for r in ToolRegistry().catalog()], 'no runtime registration')
        for raw in (b'{"text":"x","text":"y"}', b'{"text":"x","path":"/synthetic-private"}', b' '*102401):
            refused=cli([],raw)
            require(refused.returncode!=0 and not refused.stdout and b'/synthetic-private' not in refused.stderr,'fixed refusal')
        require(set(root.iterdir())=={sentinel} and sentinel.read_bytes()==b'synthetic sentinel','no file or queue change')
    print(MARKER)


if __name__=='__main__':
    if sys.argv[1:]!=['--synthetic-only']:
        raise SystemExit('Synthetic-only smoke required')
    smoke()
