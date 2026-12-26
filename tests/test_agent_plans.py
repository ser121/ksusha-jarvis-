"""Pure plan draft and owner HTTP preview; never schedule or run anything."""
from copy import deepcopy
from http.cookies import SimpleCookie
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agent.plans import InvalidPlan, MAX_PLAN_BYTES, parse_plan_draft, validate_plan_draft
from agent.tasks import TaskStore
from test_agent_controls import fingerprint
from test_http_integration import env_for, local_api, request, PASSWORD
from test_memory_attachment_http import raw_post

PREVIEW="/agent/plans/preview"
PLAN_ID="05afed1b-83e4-4ba2-a034-53085415b17a"
SECRET="synthetic private plan query"


def step(name, *, tool="clock.now", args=None, due="2027-01-15T10:00:00+03:00",
         priority=1, parents=None):
    return {"id":name,"tool":tool,"arguments":{} if args is None else args,
            "due_at":due,"priority":priority,"predecessor_ids":[] if parents is None else parents}


def plan(*steps):
    return {"format_version":1,"plan_id":PLAN_ID,"steps":list(steps)}


def sample():
    return plan(step("z",tool="memory.search_count",args={"query":" "+SECRET+" "},parents=["b","a"],
                     due="2027-01-15T05:00:00Z"),
                step("b",parents=["a"],due="2027-01-15T08:30:00Z"),
                step("a"))


class PlanDraftTests(unittest.TestCase):
    def test_deterministic_canonical_digest_topology_and_transitive_eligibility(self):
        value=sample()
        draft=validate_plan_draft(value)
        self.assertEqual(value,sample())  # no input mutation
        self.assertEqual((draft["status"],draft["enqueued"],draft["plan_enqueue_supported"]),
                         ("validated_draft",False,False))
        self.assertEqual(draft["topological_order"],["a","b","z"])
        self.assertEqual([x["id"] for x in draft["draft"]["steps"]],["a","b","z"])
        self.assertEqual(draft["draft"]["steps"][2]["arguments"],{"query":SECRET})
        self.assertEqual(draft["earliest_eligible_at"],
                         {"a":"2027-01-15T07:00:00.000000+00:00","b":"2027-01-15T08:30:00.000000+00:00",
                          "z":"2027-01-15T08:30:00.000000+00:00"})
        self.assertEqual(validate_plan_draft(draft["draft"]),draft)
        alternative=sample();alternative["steps"].reverse()
        alternative["steps"][0]["due_at"]="2027-01-15T07:00:00Z"
        alternative["steps"][2]["predecessor_ids"].reverse()
        self.assertEqual(validate_plan_draft(alternative),draft)
        for key,new in (("priority",2),("due_at","2027-01-15T05:00:01Z"),
                        ("arguments",{"query":"different"}),("predecessor_ids",["b"])):
            changed=sample();changed["steps"][0][key]=new
            self.assertNotEqual(validate_plan_draft(changed)["intent_sha256"],draft["intent_sha256"])
        self.assertEqual(len(draft["intent_sha256"]),64)

    def test_eight_steps_maximal_dag_and_escaped_unicode_body_within_bound(self):
        names=["s"+str(i)+"a"*30 for i in range(8)]
        value=plan(*(step(name,tool="memory.search_count",args={"query":"😀"*160},
                          parents=names[:i]) for i,name in enumerate(names)))
        raw=json.dumps(value,ensure_ascii=True).encode("utf-8")
        self.assertLessEqual(len(raw),MAX_PLAN_BYTES)
        draft=parse_plan_draft(raw)
        self.assertEqual(draft["topological_order"],names)
        self.assertEqual(sum(len(s["predecessor_ids"]) for s in draft["draft"]["steps"]),28)
        self.assertEqual(draft["draft"]["steps"][-1]["arguments"],{"query":"😀"*160})

    def test_invalid_graphs_fields_tools_priorities_and_times(self):
        cases=[
            (plan(),"invalid_step_count"),(plan(*(step("s"+str(i)) for i in range(9))),"invalid_step_count"),
            (plan(step("a"),step("a")),"duplicate_step"),
            (plan(step("a",parents=["a"])),"invalid_dependencies"),
            (plan(step("a",parents=["b","b"]),step("b")),"invalid_dependencies"),
            (plan(step("a",parents=["b"])),"unknown_dependency"),
            (plan(step("a",parents=["b"]),step("b",parents=["a"])),"dependency_cycle"),
            (plan(step("a",parents=["b"]),step("b",parents=["c"]),step("c",parents=["a"])),"dependency_cycle"),
            (plan(step("A")),"invalid_step"),(plan(step("a"*33)),"invalid_step"),
            (plan(step("a",tool="reminder.local",args={"text":SECRET})),"unsupported_tool"),
            (plan(step("a",tool="shell.exec",args={"command":SECRET})),"unsupported_tool"),
            (plan(step("a",args={"query":SECRET})),"invalid_arguments"),
            (plan(step("a",tool="memory.search_count",args={"query":"x\ny"})),"invalid_arguments"),
            (plan(step("a",tool="memory.search_count",args={"query":"x"*161})),"invalid_arguments"),
            (plan(step("a",tool="memory.search_count",args={"query":"\ud800"})),"invalid_arguments"),
        ]
        for value in (True,False,"1",1.0,-1,3):
            cases.append((plan(step("a",priority=value)),"invalid_priority"))
        for value in (None,"tomorrow","2027-01-15","2027-01-15T10:00:00",
                      "2027-02-31T10:00:00Z","2027-01-15X10:00:00Z","2027-01-15T10:00:00+01:99",
                      "0001-01-01T00:00:00+01:00","2027-01-15T10:00:00.1234567Z"):
            cases.append((plan(step("a",due=value)),"invalid_due_at"))
        cases += [({**sample(),"extra":SECRET},"invalid_plan"),
                  ({**sample(),"format_version":True},"invalid_plan"),
                  ({**sample(),"plan_id":SECRET},"invalid_plan"),
                  (plan({**step("a"),"confirm":True}),"invalid_step")]
        for value,code in cases:
            with self.subTest(code=code):
                with self.assertRaises(InvalidPlan) as caught:validate_plan_draft(value)
                self.assertEqual(caught.exception.code,code)
                self.assertNotIn(SECRET,str(caught.exception))

    def test_strict_json_and_real_local_cli_never_create_queue(self):
        raw=json.dumps(sample()).encode()
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            env=env_for(root)
            output=subprocess.run([sys.executable,"-m","agent.plans"],input=raw,env=env,
                                  capture_output=True,check=True)
            self.assertEqual(json.loads(output.stdout),validate_plan_draft(sample()))
            self.assertEqual(output.stderr,b"")
            self.assertFalse(any(root.iterdir()))
            for bad in (b'{"plan_id":"one","plan_id":"two"}',b'{"x":NaN}',b'{"x":1e999}',
                        b'{"x":"\\ud800"}', b'\xff',b'['*2000,b'x'*(MAX_PLAN_BYTES+1)):
                with self.assertRaises(InvalidPlan):parse_plan_draft(bad)
                result=subprocess.run([sys.executable,"-m","agent.plans"],input=bad,env=env,capture_output=True)
                self.assertEqual((result.returncode,result.stdout),(2,b""))
                self.assertNotIn(b"Traceback",result.stderr)
            self.assertFalse(any(root.iterdir()))


class PlanHTTPTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)

    def test_owner_auth_no_store_and_zero_storage_or_tool_io(self):
        # Deny any SQLite connect or tool execution in the actual preview process.
        setup="""
import sqlite3
from agent.tools import ToolRegistry
def denied(*a,**kw):
    raise AssertionError('unexpected preview I/O')
sqlite3.connect=denied
ToolRegistry.execute=denied
"""
        with local_api(env_for(self.root),setup_code=setup) as port:
            c,h,body=request(port,PREVIEW,method="POST",body=sample(),auth=False)
            self.assertEqual((c,h["Cache-Control"]),(401,"no-store"))
            self.assertNotIn(SECRET,str(body))
            c,h,body=request(port,PREVIEW,method="POST",body=sample())
            self.assertEqual((c,h["Cache-Control"]),(200,"no-store"))
            self.assertEqual(body,validate_plan_draft(sample()))
            self.assertEqual(request(port,"/agent/plans/enqueue",method="POST",body=sample())[0],404)
        self.assertFalse(any(self.root.iterdir()))

    def test_auth_precedes_bounds_strict_errors_and_private_input_not_echoed(self):
        with local_api(env_for(self.root)) as port:
            for auth,want in ((False,401),(True,413)):
                for body,chunked in ((b"x"*(MAX_PLAN_BYTES+1),False),
                    ([b"x"*(MAX_PLAN_BYTES//2),b"x"*(MAX_PLAN_BYTES//2+1)],True)):
                    c,h,_=raw_post(port,PREVIEW,body,auth=auth,chunked=chunked)
                    self.assertEqual((c,h["Cache-Control"]),(want,"no-store"))
            for body,content_type,encoding,expected in [
                (b'{"x":1,"x":2}',"application/json",None,422),
                (b'{"x":"\\ud800"}',"application/json",None,422),
                (b'{"x":NaN}',"application/json",None,422),
                (b'\xff',"application/json",None,422),
                (b'['*2000,"application/json",None,422),
                (b'{}',"text/plain",None,415),
                (b'{}',"application/json","gzip",415),
            ]:
                c,h,body=raw_post(port,PREVIEW,body,content_type=content_type,encoding=encoding)
                self.assertEqual((c,h["Cache-Control"]),(expected,"no-store"))
            bad=sample();bad["steps"][0]["tool"]=SECRET
            c,h,body=request(port,PREVIEW,method="POST",body=bad)
            self.assertEqual((c,h["Cache-Control"],body),(422,"no-store",{"detail":{"code":"unsupported_tool"}}))
            self.assertNotIn(SECRET,str(body))
            self.assertEqual(request(port,PREVIEW+"?confirm=true",method="POST",body=sample())[0],422)
        self.assertFalse(any(self.root.iterdir()))

    def test_cookie_and_unmodified_existing_queue(self):
        queue=self.root/"legacy.db";store=TaskStore(queue);before=fingerprint(queue)
        with local_api(env_for(self.root,AGENT_DB_PATH=str(queue))) as port:
            c,h,_=request(port,"/auth/session",method="POST",body={"password":PASSWORD},auth=False)
            jar=SimpleCookie();jar.load(h["Set-Cookie"]);cookie=jar["k01_session"].OutputString().split(";",1)[0]
            c,h,body=request(port,PREVIEW,method="POST",body=sample(),auth=False,cookie=cookie)
            self.assertEqual((c,h["Cache-Control"],body["enqueued"]),(200,"no-store",False))
            self.assertEqual(store.list(),[])
        self.assertEqual(fingerprint(queue),before)
        self.assertFalse(Path(str(queue)+".worker-status.json").exists())
        self.assertFalse(Path(str(queue)+".worker.lock").exists())


if __name__=="__main__":
    unittest.main()
