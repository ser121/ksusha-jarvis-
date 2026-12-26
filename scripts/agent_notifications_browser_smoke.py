"""Actual optional Chromium PWA terminal-event observation on disposable staged queues."""
import argparse
from datetime import datetime,timedelta,timezone
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import sys

REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO),str(REPO/"tests")]
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies
from agent.tasks import TaskStore
from test_http_integration import env_for,local_api,PASSWORD
from playwright.sync_api import sync_playwright,expect

SECRET="synthetic-private-argument-or-result"
REMINDER="Вымышленное напоминание"
def fingerprint(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def seed(root):
    v0,v2,v3=[root/f"v{i}.sqlite3" for i in (0,2,3)]
    TaskStore(v0);stage_queue_controls(v0,v2);stage_queue_dependencies(v2,v3)
    store=TaskStore(v3);now=datetime.now(timezone.utc);past=now-timedelta(hours=2)
    def terminal(state,tool="memory.search_count"):
        args={"query":SECRET} if tool=="memory.search_count" else {"text":REMINDER} if tool=="reminder.local" else {}
        task=store.schedule(tool,args,past,now=past-timedelta(hours=1))
        if state=="cancelled":return store.cancel(task["id"])
        claim=store.claim_due();assert claim["id"]==task["id"]
        return store.finish(task["id"],result={"synthetic":SECRET},failed=(state=="failed"))
    terminal_rows=[terminal("succeeded") for _ in range(22)]
    terminal_rows.append(terminal("succeeded","reminder.local"))
    terminal_rows.append(terminal("failed"))
    terminal_rows.append(terminal("cancelled","clock.now"))
    running=store.schedule("clock.now",{},past);assert store.claim_due()["id"]==running["id"]
    queued=store.schedule("memory.search_count",{"query":SECRET},now+timedelta(days=1))
    return v0,v2,v3,terminal_rows,running,queued

def login(context,port):
    page=context.new_page();page.goto(f"http://127.0.0.1:{port}/app/",wait_until="domcontentloaded")
    page.locator("#loginPassword").fill(PASSWORD);page.locator("#loginForm button").click()
    expect(page.locator("#mainApp")).to_be_visible(timeout=10000)
    return page

def keys(page):return page.locator("#notificationItems article").evaluate_all("(els)=>els.map(x=>x.dataset.eventKey)")
def run(browser,w,h,screenshots=None):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);v0,v2,v3,events,running,queued=seed(root)
        original=fingerprint(v3)
        ordered=sorted(events,key=lambda r:(r["finished_at"],r["id"]),reverse=True)
        expected=[r["id"]+":"+r["status"] for r in ordered]
        expected_dates={r["id"]+":"+r["status"]:r["finished_at"] for r in ordered}
        with local_api(env_for(root,AGENT_DB_PATH=str(v3))) as port:
            context=browser.new_context(viewport={"width":w,"height":h},device_scale_factor=1,is_mobile=True,has_touch=True)
            page=login(context,port);calls=[];errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.on("request",lambda r:calls.append((r.method,r.url)))
            endpoint="/agent/notifications/page"
            page.locator(".nav-item[data-view=work]").click()
            expect(page.locator("#agentRun")).to_be_enabled(timeout=10000)
            expect(page.locator("#notificationOpen")).to_be_enabled()
            assert not any(endpoint in u for _,u in calls)
            page.locator("#notificationOpen").click()
            expect(page.locator("#notificationItems article")).to_have_count(20,timeout=10000)
            assert keys(page)==expected[:20]
            assert SECRET not in page.locator("#notificationItems").inner_text()
            assert REMINDER not in page.locator("#notificationItems").inner_text()
            assert running["id"] not in page.locator("#notificationItems").inner_text()
            assert queued["id"] not in page.locator("#notificationItems").inner_text()
            def snap(name,sel):
                if screenshots:
                    page.locator(sel).evaluate("(e)=>e.scrollIntoView({block:'start'})")
                    page.wait_for_timeout(150)
                    page.screenshot(path=str(screenshots/f"{name}-{w}x{h}.png"))
            def review_facts(scope,after):
                row=page.locator("#notificationItems article").first
                summary=row.locator("summary")
                facts=row.locator(".terminal-review-facts")
                expect(facts).to_be_hidden();before=len([u for _,u in calls if endpoint in u])
                summary.click();expect(facts).to_be_visible()
                assert summary.bounding_box()["height"]>=44
                observed=json.loads(facts.inner_text());event=keys(page)[0]
                assert observed=={"event_key":event,"finished_at":expected_dates[event],"filter":scope,"after":after},observed
                assert SECRET not in facts.inner_text() and REMINDER not in facts.inner_text()
                assert len([u for _,u in calls if endpoint in u])==before
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                summary.click();expect(facts).to_be_hidden()
                return observed
            review_facts("all",None)
            snap("terminal-feed","#notificationPanel")
            snap("terminal-outcomes","#notificationItems")
            page.locator("#notificationNext").click()
            expect(page.locator("#notificationItems article")).to_have_count(5,timeout=10000)
            assert keys(page)==expected[20:]
            boundary=ordered[19];after="all|"+boundary["finished_at"]+"|"+boundary["id"]
            copied_facts=review_facts("all",after)
            expect(page.locator("#notificationNext")).to_be_disabled()
            page.locator("#notificationFirst").click()
            expect(page.locator("#notificationItems article")).to_have_count(20)
            assert keys(page)==expected[:20]
            page.locator("#notificationRefresh").click()
            expect(page.locator("#notificationItems article")).to_have_count(20)
            assert keys(page)==expected[:20]
            for state in ("failed","cancelled","succeeded"):
                page.locator("#notificationFilter").select_option(state)
                expect(page.locator("#notificationItems article")).to_have_count(20 if state=="succeeded" else 1)
                assert all(k.endswith(":"+state) for k in keys(page))
                review_facts(state,None)
                if state=="failed":snap("terminal-failed","#notificationPanel")
                if state=="succeeded":
                    page.locator("#notificationNext").click()
                    expect(page.locator("#notificationItems article")).to_have_count(3)
                    assert all(k.endswith(":succeeded") for k in keys(page))
            count=len([u for _,u in calls if endpoint in u])
            page.locator("#notificationClose").click();expect(page.locator("#notificationPanel")).to_be_hidden()
            assert not page.locator("#notificationItems").inner_text()
            assert not page.locator("#notificationObserved").inner_text()
            page.wait_for_timeout(300)
            assert len([u for _,u in calls if endpoint in u])==count
            page.locator("#notificationOpen").click();expect(page.locator("#notificationItems article")).to_have_count(20)
            page.locator(".nav-item[data-view=memory]").click()
            expect(page.locator("#notificationPanel")).to_be_hidden()
            assert not page.locator("#notificationItems").inner_text()
            assert not page.locator("#notificationObserved").inner_text()
            count=len([u for _,u in calls if endpoint in u])
            page.locator(".nav-item[data-view=work]").click();expect(page.locator("#notificationOpen")).to_be_enabled(timeout=10000)
            assert len([u for _,u in calls if endpoint in u])==count
            page.locator("#notificationOpen").click();expect(page.locator("#notificationItems article")).to_have_count(20)
            page.evaluate("""() => {window.fixtureHidden=true;Object.defineProperty(document,'hidden',{configurable:true,get:()=>window.fixtureHidden});document.dispatchEvent(new Event('visibilitychange'));}""")
            expect(page.locator("#notificationPanel")).to_be_hidden()
            assert not page.locator("#notificationItems").inner_text()
            count=len([u for _,u in calls if endpoint in u])
            page.wait_for_timeout(300)
            assert len([u for _,u in calls if endpoint in u])==count
            page.evaluate("()=>{window.fixtureHidden=false;document.dispatchEvent(new Event('visibilitychange'));}")
            expect(page.locator("#notificationOpen")).to_be_enabled(timeout=10000)
            assert len([u for _,u in calls if endpoint in u])==count
            page.locator("#notificationOpen").click();expect(page.locator("#notificationItems article")).to_have_count(20)
            page.locator(".nav-item[data-view=more]").click();page.locator("#logoutButton").click();expect(page.locator("#loginPassword")).to_be_visible()
            assert not page.locator("#notificationItems").inner_text()
            assert not page.locator("#notificationStatus").inner_text()
            assert not any(m!="GET" and "/agent/" in u for m,u in calls)
            assert not any(u.endswith("/agent/tasks") for _,u in calls)
            assert not errors,errors
            assert fingerprint(v3)==original
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            print(f"{w}x{h}: terminal 25 events, 20+5, exact UTC and scoped review fields, stable keys/refresh/all filters, no writes, hidden/view/logout cleanup")
            context.close()
        if w==390:
            # This explicit synthetic operator test is separate from the PWA.
            # Copy the quiesced fixture to its own private source directory.
            source_dir=root/"review_source";source_dir.mkdir(mode=0o700)
            ledger_dir=root/"review_ledger";ledger_dir.mkdir(mode=0o700)
            protected_dir=root/"review_protected";protected_dir.mkdir(mode=0o700)
            queue=source_dir/"queue.sqlite3";shutil.copyfile(v3,queue);queue.chmod(0o600)
            ledger=ledger_dir/"receipts.sqlite3";source_digest=fingerprint(queue)
            env={**env_for(protected_dir),"PATH":os.defpath,"PYTHONDONTWRITEBYTECODE":"1"}
            cmd=[sys.executable,"-m","offline.notification_ack"]
            args=["--queue",str(queue),"--ledger",str(ledger)]
            def run_cli(action,extra):
                result=subprocess.run([*cmd,action,*args,*extra],cwd=REPO,env=env,capture_output=True,timeout=10)
                assert (result.returncode,result.stderr)==(0,b""),result.stderr
                return json.loads(result.stdout)
            assert run_cli("init",["--confirm-init"])["receipt_count"]==0
            record=run_cli("ack",["--event-key",copied_facts["event_key"],"--finished-at",copied_facts["finished_at"],
                                 "--filter",copied_facts["filter"],"--after",copied_facts["after"],"--confirm-ack"])
            assert record["status"]=="acknowledged"
            assert record["receipt"]["event_key"]==copied_facts["event_key"]
            assert record["receipt"]["finished_at"]==copied_facts["finished_at"]
            assert not any(record[k] for k in ("queue_mutated","delivery_attempted","delivery_verified","execution_enabled"))
            assert run_cli("inspect",["--confirm-read"])["receipts"]==[record["receipt"]]
            assert fingerprint(queue)==source_digest and fingerprint(v3)==original
            print(f"{w}x{h}: exact second-page facts accepted by separate explicit offline ack CLI on synthetic copy; no delivery or queue mutation")
            for path,version in ((v0,0),(v2,2)):
                original=fingerprint(path)
                with local_api(env_for(root,AGENT_DB_PATH=str(path))) as port:
                    context=browser.new_context(viewport={"width":w,"height":h},is_mobile=True,has_touch=True)
                    page=login(context,port);calls=[];page.on("request",lambda r:calls.append((r.method,r.url)))
                    page.locator(".nav-item[data-view=work]").click();expect(page.locator("#notificationOpen")).to_be_enabled(timeout=10000)
                    page.locator("#notificationOpen").click();expect(page.locator("#notificationStatus")).to_contain_text(f"v{version}")
                    assert not page.locator("#notificationItems").inner_text()
                    assert not any(u.endswith("/agent/tasks") for _,u in calls)
                    assert fingerprint(path)==original;context.close()
                print(f"{w}x{h}: v{version} migration-required without fallback")
            missing=root/"not-created.sqlite3"
            with local_api(env_for(root,AGENT_DB_PATH=str(missing))) as port:
                context=browser.new_context(viewport={"width":w,"height":h},is_mobile=True,has_touch=True)
                page=login(context,port);calls=[];page.on("request",lambda r:calls.append(r.url))
                page.locator(".nav-item[data-view=work]").click();expect(page.locator("#notificationOpen")).to_be_enabled(timeout=10000)
                page.locator("#notificationOpen").click();expect(page.locator("#notificationStatus")).to_contain_text("недоступны")
                assert not missing.exists()
                assert not any("/agent/tasks" in u or "/agent/reminders" in u for u in calls)
                assert not page.locator("#notificationItems").inner_text()
                context.close()
            print(f"{w}x{h}: missing feed unavailable, queue not created, no fallback")
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--chromium",type=Path,required=True);parser.add_argument("--screenshots",type=Path)
    args=parser.parse_args()
    if args.screenshots:args.screenshots.mkdir(parents=True,exist_ok=False)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium),headless=True,args=["--disable-dev-shm-usage"])
        try:
            for w,h in ((390,844),(320,568),(844,390)):run(browser,w,h,args.screenshots)
        finally:browser.close()
if __name__=="__main__":main()
