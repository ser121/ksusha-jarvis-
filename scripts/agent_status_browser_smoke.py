"""Actual optional Chromium PWA read-only status/page smoke on staged synthetic data."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import tempfile
import sys
import uuid

REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO),str(REPO/"tests")]
from agent.local_service import write_status
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies
from agent.tasks import TaskStore,due_text
from test_http_integration import env_for,local_api,PASSWORD
from playwright.sync_api import sync_playwright,expect

SECRET="synthetic-private-agent-query"
def fingerprint(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def seed(root):
    v0,v2,v3=[root/f"v{i}.sqlite3" for i in (0,2,3)]
    old=TaskStore(v0);now=datetime.now(timezone.utc);past=now-timedelta(hours=2)
    jobs=[old.schedule("memory.search_count",{"query":SECRET},past) for _ in range(25)]
    stage_queue_controls(v0,v2);stage_queue_dependencies(v2,v3)
    store=TaskStore(v3)
    paused,blocked,waiting,pre,bad=jobs[:5]
    for task in (paused,blocked,waiting):store.set_control(task["id"],priority=2,paused=True,expected_revision=0,confirm=True)
    for task,pred in ((blocked,bad),(waiting,pre)):
        store.set_dependencies(task["id"],predecessor_ids=[pred["id"]],expected_revision=1,confirm=True)
        store.set_control(task["id"],priority=2,paused=False,expected_revision=2,confirm=True)
    store.cancel(bad["id"])
    store.schedule("reminder.local",{"text":"Синтетическое напоминание"},now+timedelta(days=2))
    return v0,v2,v3,paused,blocked,waiting,now

def login(context,port):
    page=context.new_page();page.goto(f"http://127.0.0.1:{port}/app/",wait_until="domcontentloaded")
    page.locator("#loginPassword").fill(PASSWORD);page.locator("#loginForm button").click()
    expect(page.locator("#mainApp")).to_be_visible(timeout=10000)
    return page

def run(browser,w,h,screenshots=None):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);v0,v2,v3,paused,blocked,waiting,now=seed(root)
        original=fingerprint(v3);status_path=v3.with_name(v3.name+".worker-status.json")
        with local_api(env_for(root,AGENT_DB_PATH=str(v3))) as port:
            context=browser.new_context(viewport={"width":w,"height":h},device_scale_factor=1,is_mobile=True,has_touch=True)
            page=login(context,port);calls=[];errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.on("request",lambda r:calls.append((r.method,r.url)))
            page.locator(".nav-item[data-view=work]").click()
            expect(page.locator("#agentWorkerStatus")).to_have_text("Нет записи о запуске")
            expect(page.locator("#agentTaskList article")).to_have_count(20,timeout=10000)
            expect(page.locator("#agentStatus")).to_contain_text("по фильтру: 26")
            assert SECRET not in page.locator("#agentTaskList").inner_text()
            assert not page.locator("#agentTaskList").inner_text().find("Синтетическое напоминание")>=0
            assert not status_path.exists()
            def snap(name,sel):
                if screenshots:
                    page.locator(sel).evaluate("(e)=>e.scrollIntoView({block:'start'})")
                    page.wait_for_timeout(150)
                    page.screenshot(path=str(screenshots/f"{name}-{w}x{h}.png"))
            snap("agent-observation-empty","#agentWorkerPanel")
            ids1=page.locator("#agentTaskList article").all_inner_texts()
            page.locator("#agentPageNext").click()
            expect(page.locator("#agentTaskList article")).to_have_count(6,timeout=10000)
            ids2=page.locator("#agentTaskList article").all_inner_texts()
            assert not set(ids1)&set(ids2)
            expect(page.locator("#agentPageNext")).to_be_disabled()
            page.locator("#agentPageFirst").click()
            expect(page.locator("#agentTaskList article")).to_have_count(20)
            for scope,item in (("paused",paused),("blocked",blocked),("waiting",waiting)):
                page.locator("#agentFilter").select_option(scope)
                expect(page.locator("#agentTaskList article")).to_have_count(1)
                expect(page.locator("#agentTaskList")).to_contain_text(item["id"])
                assert not page.locator("#agentPageNext").is_enabled()
                snap("agent-filter-"+scope,"#agentPageFields")
            for state,age,label,last in (
                ("running",1,"Сообщено о работе","idle"),
                ("running",500,"Устаревший heartbeat","idle"),
                ("stopped",1,"Сообщено об остановке","idle"),
                ("error",1,"Сообщено об ошибке","queue_error"),
            ):
                fixture={"format_version":1,"worker_id":str(uuid.uuid4()),"state":state,"previous_state":"none",
                         "started_at":due_text(now-timedelta(hours=2)),"heartbeat_at":due_text(datetime.now(timezone.utc)-timedelta(seconds=age)),
                         "last_outcome":last,"ticks":2,"succeeded":0,"failed":1,"idle":1}
                write_status(status_path,fixture)
                page.locator("#agentWorkerRefresh").click();expect(page.locator("#agentWorkerStatus")).to_have_text(label)
                expect(page.locator("#agentWorkerDetails")).to_contain_text("ошибок: 1")
                snap("agent-observation-"+state+str(age),"#agentWorkerPanel")
            # No status/queue request or mutation while user leaves the work view.
            page.locator(".nav-item[data-view=memory]").click()
            assert page.locator("#agentWorkerDetails").inner_text()==""
            assert page.locator("#agentTaskList").inner_text()==""
            assert page.locator("#agentTotals").inner_text()==""
            before=len([x for x in calls if "/agent/" in x[1]])
            page.wait_for_timeout(200)
            assert len([x for x in calls if "/agent/" in x[1]])==before
            page.locator(".nav-item[data-view=work]").click()
            expect(page.locator("#agentTaskList article")).to_have_count(20)
            assert page.locator("#agentFilter").input_value()=="all"
            page.evaluate("""() => {window.fixtureHidden=true;Object.defineProperty(document,'hidden',{configurable:true,get:()=>window.fixtureHidden});document.dispatchEvent(new Event('visibilitychange'));}""")
            assert page.locator("#agentWorkerDetails").inner_text()==""
            assert page.locator("#agentTaskList").inner_text()==""
            before=len([x for x in calls if "/agent/" in x[1]])
            page.wait_for_timeout(200);assert len([x for x in calls if "/agent/" in x[1]])==before
            page.evaluate("()=>{window.fixtureHidden=false;document.dispatchEvent(new Event('visibilitychange'));}")
            expect(page.locator("#agentTaskList article")).to_have_count(20)
            page.locator(".nav-item[data-view=more]").click();page.locator("#logoutButton").click()
            expect(page.locator("#loginPassword")).to_be_visible()
            assert page.locator("#agentWorkerDetails").inner_text()==""
            assert page.locator("#agentTaskList").inner_text()==""
            assert not any(m!="GET" and "/agent/" in u for m,u in calls),calls
            assert not any(u.endswith("/agent/tasks") for _,u in calls),calls
            assert not errors,errors
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert fingerprint(v3)==original
            print(f"{w}x{h}: exact 26 metadata tasks, 20+6 page, paused/blocked/waiting, all observation states, no old payload or writes; cleanup")
            context.close()
        if w==390:
            for path,version in ((v0,0),(v2,2)):
                original=fingerprint(path)
                with local_api(env_for(root,AGENT_DB_PATH=str(path))) as port:
                    context=browser.new_context(viewport={"width":w,"height":h},is_mobile=True,has_touch=True)
                    page=login(context,port);calls=[];page.on("request",lambda r:calls.append((r.method,r.url)))
                    page.locator(".nav-item[data-view=work]").click()
                    expect(page.locator("#agentStatus")).to_contain_text(f"v{version}")
                    assert not any(u.endswith("/agent/tasks") for _,u in calls)
                    page.locator("#agentLegacyOpen").click()
                    expect(page.locator("#agentTaskList article")).to_have_count(25)
                    assert SECRET not in page.locator("#agentTaskList").inner_text()
                    assert fingerprint(path)==original
                    context.close()
                print(f"{w}x{h}: v{version} explicit legacy only, no private text rendered")
            missing=root/"not-created.sqlite3"
            with local_api(env_for(root,AGENT_DB_PATH=str(missing))) as port:
                context=browser.new_context(viewport={"width":w,"height":h},is_mobile=True,has_touch=True)
                page=login(context,port);calls=[];page.on("request",lambda r:calls.append(r.url))
                page.locator(".nav-item[data-view=work]").click()
                expect(page.locator("#agentStatus")).to_contain_text("недоступно")
                expect(page.locator("#agentWorkerStatus")).to_contain_text("недоступно")
                assert not missing.exists()
                assert not any("/agent/tasks" in u or "/agent/reminders" in u for u in calls)
                expect(page.locator("#agentLegacyPanel")).to_be_hidden()
                expect(page.locator("#agentRun")).to_be_disabled()
                context.close()
            print(f"{w}x{h}: missing observation unavailable, no queue creation or fallback")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium",type=Path,required=True)
    parser.add_argument("--screenshots",type=Path)
    args=parser.parse_args()
    if args.screenshots:args.screenshots.mkdir(parents=True,exist_ok=False)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium),headless=True,args=["--disable-dev-shm-usage"])
        try:
            for w,h in ((390,844),(320,568),(844,390)):run(browser,w,h,args.screenshots)
        finally:browser.close()
if __name__=="__main__":main()
