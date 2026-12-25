from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from agent.bounded_scheduler import run_bounded
from agent.backup import verify_agent_backup
from test_http_integration import env_for,local_api,request


NOW=datetime(2026,12,25,0,0,tzinfo=timezone.utc)


class ReminderTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.store=TaskStore(self.root/"agent.sqlite3")

    def test_explicit_future_timezone_text_and_horizon_bounds(self):
        for due,args in ((None,{"text":"x"}),(NOW,{"text":"x"}),(NOW+timedelta(days=367),{"text":"x"}),
                         ("2026-12-25T01:00:00",{"text":"x"}),(NOW+timedelta(minutes=1),{"text":""}),
                         (NOW+timedelta(minutes=1),{"text":"x"*241}),(NOW+timedelta(minutes=1),{"text":"x","extra":True})):
            with self.subTest(due=due),self.assertRaises(ValueError):
                self.store.schedule("reminder.local",args,due,now=NOW)
        task=self.store.schedule("reminder.local",{"text":"  Проверить проект  "},"2026-12-25T04:30:00+03:00",now=NOW)
        self.assertEqual(task["due_at"],"2026-12-25T01:30:00.000000+00:00")
        self.assertEqual(task["arguments"],{"text":"Проверить проект"})
        self.assertEqual(task["status"],"queued")

    def test_future_due_in_app_and_reopen_no_retry(self):
        due=NOW+timedelta(minutes=30)
        task=self.store.schedule("reminder.local",{"text":"Фикстура"},due,now=NOW)
        self.assertIsNone(self.store.run_one(ToolRegistry(),now=NOW))
        self.assertEqual(self.store.list_reminders(now=NOW)["upcoming"],1)
        reopened=TaskStore(self.store.path)
        waiting=reopened.list_reminders(now=due)
        self.assertEqual(waiting["due_queued"],1);self.assertEqual(waiting["items"][0]["status"],"queued")
        result=reopened.run_one(ToolRegistry(),now=due)
        self.assertEqual(result["id"],task["id"])
        self.assertEqual(result["result"],{"message":"Фикстура","delivery":"in_app_only"})
        self.assertIsNone(reopened.run_one(ToolRegistry(),now=due))
        self.assertEqual(reopened.list_reminders(now=due)["items"][0]["status"],"succeeded")
        self.assertEqual(verify_agent_backup(self.store.path)["status_counts"]["succeeded"],1)

    def test_cancel_is_preserved_and_never_executed(self):
        due=NOW+timedelta(minutes=1)
        item=self.store.schedule("reminder.local",{"text":"Fixture"},due,now=NOW)
        self.store.cancel(item["id"])
        self.assertIsNone(self.store.run_one(ToolRegistry(),now=due))
        self.assertEqual(self.store.list_reminders(now=due)["items"][0]["status"],"cancelled")

    def test_bounded_list_counts_and_content_do_not_expose_generic_tasks(self):
        for i in range(25):self.store.schedule("reminder.local",{"text":"Фикстура "+str(i)},NOW+timedelta(minutes=i+1),now=NOW)
        self.store.schedule("memory.search_count",{"query":"PRIVATE OTHER"},NOW)
        data=self.store.list_reminders(now=NOW+timedelta(minutes=5))
        self.assertEqual((data["total"],data["due_queued"],data["upcoming"]),(25,5,20))
        self.assertEqual(len(data["items"]),20)
        self.assertTrue(data["truncated"])
        self.assertNotIn("PRIVATE OTHER",str(data))

    def test_actual_http_requires_confirmation_auth_no_generic_bypass(self):
        due=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        with local_api(env_for(self.root)) as port:
            self.assertEqual(request(port,"/agent/reminders",auth=False)[0],401)
            self.assertEqual(request(port,"/agent/reminders",method="POST",body={"text":"Fixture","due_at":due,"confirm":False})[0],422)
            self.assertEqual(request(port,"/agent/tasks",method="POST",body={"tool":"reminder.local","arguments":{"text":"Fixture"},"due_at":due})[0],422)
            code,headers,task=request(port,"/agent/reminders",method="POST",body={"text":"Fixture","due_at":due,"confirm":True})
            self.assertEqual(code,200);self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertEqual(request(port,"/agent/reminders")[2]["items"][0]["id"],task["id"])
            self.assertEqual(request(port,"/agent/tasks/run-one",method="POST")[2]["status"],"idle")


class BoundedSchedulerTests(unittest.TestCase):
    class FakeStop:
        def __init__(self):self.stopped=False;self.waits=[]
        def is_set(self):return self.stopped
        def wait(self,n):self.waits.append(n);return self.stopped

    def test_bounded_ticks_and_sanitized_output(self):
        calls=[]
        class Store:
            def run_one(self,registry):
                calls.append(registry)
                return {"id":"fixture","status":"succeeded","result":{"message":"PRIVATE TEXT"}} if len(calls)==1 else None
        stop=self.FakeStop();logs=[];registry=ToolRegistry()
        result=run_bounded(Store(),registry,interval_seconds=5,max_ticks=3,stop=stop,clock=lambda:0,on_result=logs.append)
        self.assertEqual((result.ticks,result.completed,result.idle),(3,1,2))
        self.assertEqual(stop.waits,[5,5])
        self.assertNotIn("PRIVATE TEXT",str(logs))
        self.assertEqual(len(calls),3)

    def test_stop_and_deadline_prevent_new_claim(self):
        times=iter([0,0,16])
        class Store:
            def run_one(self,registry):return None
        stop=self.FakeStop()
        report=run_bounded(Store(),ToolRegistry(),interval_seconds=5,max_ticks=3,stop=stop,clock=lambda:next(times))
        self.assertEqual(report.ticks,1)
        self.assertEqual(stop.waits,[])
        stop.stopped=True
        self.assertEqual(run_bounded(Store(),ToolRegistry(),interval_seconds=5,max_ticks=3,stop=stop,clock=lambda:0).ticks,0)

    def test_invalid_budget_refused_before_any_claim(self):
        class Store:
            def run_one(self,registry):raise AssertionError("Unexpected claim")
        for interval,ticks in ((1,1),(5,0),(120,120),(True,1),(5,121)):
            with self.assertRaises(ValueError):run_bounded(Store(),ToolRegistry(),interval_seconds=interval,max_ticks=ticks)
