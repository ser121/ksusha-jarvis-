"""Bounded explicit local text statistics, not an AGENT permission."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agent.plans import InvalidPlan,validate_plan_draft
from agent.text_stats import (InvalidTextStats,MAX_REQUEST_BYTES,MAX_TEXT_CODEPOINTS,
                              analyze_text,catalog,parse_request)
from agent.tools import ToolRegistry
from test_agent_plans import plan,step

SECRET="Привет, мир! 😀\r\n\nе\u0301ж 42\n"


class TextStatsTests(unittest.TestCase):
    def test_exact_unicode_and_line_semantics(self):
        expected={"characters":24,"utf8_bytes":39,
                  "non_whitespace_characters":17,"words":4,"lines":3,
                  "blank_lines":1,"longest_line_characters":14}
        self.assertEqual(analyze_text(SECRET),expected)
        self.assertEqual(analyze_text(""),dict.fromkeys(expected,0))
        self.assertEqual(analyze_text("  \t\r\n")["blank_lines"],1)
        self.assertEqual(analyze_text("a\u2028b\u2029")["lines"],2)
        self.assertEqual(analyze_text("e\u0301-é_42 中文 😀")["words"],4)
        self.assertEqual(analyze_text("\u0301! 😀")["words"],0)
        report=parse_request(json.dumps({"text":SECRET},ensure_ascii=False).encode())
        self.assertEqual(report,{"tool":"text.stats","stats":expected,"persisted":False,"agent_execution_enabled":False})
        self.assertNotIn(SECRET,json.dumps(report,ensure_ascii=False))

    def test_bounds_and_strict_json_refusals(self):
        max_text="😀"*MAX_TEXT_CODEPOINTS
        report=parse_request(json.dumps({"text":max_text}).encode())
        self.assertEqual(report["stats"]["characters"],MAX_TEXT_CODEPOINTS)
        self.assertEqual(report["stats"]["utf8_bytes"],MAX_TEXT_CODEPOINTS*4)
        for raw in (b"",b"\xff",b"[]",b"{}",b'{"text":42}',b'{"text":NaN}',
                    b'{"text":1e999}',b'{"text":"x","text":"y"}',b'{"text":"x","path":"/private"}',
                    b'{"text":"\\ud800"}',b'{"text":"\\udc00"}',b'{"text":[]}',b"["*2000,
                    b" "*(MAX_REQUEST_BYTES+1),json.dumps({"text":max_text+"a"}).encode()):
            with self.subTest(length=len(raw)):
                with self.assertRaises(InvalidTextStats):parse_request(raw)
        for value in (None,True,b"text","\ud800","x"*(MAX_TEXT_CODEPOINTS+1)):
            with self.assertRaises(InvalidTextStats):analyze_text(value)

    def test_no_runtime_registry_permission_and_no_io(self):
        contract=catalog()
        self.assertFalse(contract["ordinary_agent_enabled"])
        self.assertFalse(contract["staged_agent_enabled"])
        registry=ToolRegistry()
        self.assertNotIn("text.stats",[row["name"] for row in registry.catalog()])
        with self.assertRaises(ValueError):registry.execute("text.stats",{"text":SECRET})
        with self.assertRaises(InvalidPlan):validate_plan_draft(plan(step("a",tool="text.stats",args={"text":SECRET})))
        with patch("builtins.open",side_effect=AssertionError("unexpected file")), \
             patch("os.open",side_effect=AssertionError("unexpected file")), \
             patch("pathlib.Path.open",side_effect=AssertionError("unexpected file")), \
             patch("sqlite3.connect",side_effect=AssertionError("unexpected database")), \
             patch("socket.socket",side_effect=AssertionError("unexpected socket")), \
             patch("subprocess.Popen",side_effect=AssertionError("unexpected process")):
            self.assertEqual(parse_request(b'{"text":"hi"}')["stats"]["words"],1)
            self.assertEqual(catalog(),contract)

    def test_actual_cli_has_fixed_output_and_no_store_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);sentinel=root/"synthetic.db";sentinel.write_bytes(b"untouched")
            missing=root/"not-created.db"
            env={"PATH":os.defpath,"HOME":str(root),"TMPDIR":str(root),"LANG":"C.UTF-8",
                 "PYTHONDONTWRITEBYTECODE":"1","AGENT_DB_PATH":str(sentinel),"MEMORY_DB_PATH":str(sentinel),
                 "SESSION_DB_PATH":str(missing),"AI_REMOTE_DURABLE_BUDGET_PATH":str(missing),
                 "AGENT_PLAN_RUNTIME_PATH":str(missing)}
            def cli(raw,*args):
                return subprocess.run([sys.executable,"-m","agent.text_stats",*args],
                                      input=raw,env=env,capture_output=True,timeout=10)
            raw=json.dumps({"text":SECRET},ensure_ascii=False).encode()
            result=cli(raw)
            self.assertEqual((result.returncode,result.stderr),(0,b""))
            self.assertEqual(json.loads(result.stdout),parse_request(raw))
            self.assertNotIn(SECRET.encode(),result.stdout)
            self.assertEqual(json.loads(cli(b"","--catalog").stdout),catalog())
            # Path-like input is ordinary text, not an instruction to open it.
            result=cli(json.dumps({"text":str(sentinel)}).encode())
            self.assertEqual(result.returncode,0)
            for bad in (cli(raw,str(sentinel)),cli(raw,"--private="+SECRET),
                        cli(b'{"text":"\\ud800"}'),cli(b"x"*(MAX_REQUEST_BYTES+1))):
                self.assertEqual((bad.returncode,bad.stdout),(2,b""))
                self.assertIn(bad.stderr,(b"Text statistics refused: invalid_cli_arguments\n",
                    b"Text statistics refused: invalid_text\n",b"Text statistics refused: invalid_body\n"))
                self.assertNotIn(str(sentinel).encode(),bad.stderr)
            self.assertEqual(sentinel.read_bytes(),b"untouched")
            self.assertEqual(set(root.iterdir()),{sentinel})


if __name__=="__main__":
    unittest.main()
