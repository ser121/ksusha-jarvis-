"""Actual optional Chromium PWA task control tests against isolated queues.

Only synthetic local tasks and loopback; no deployment, real data or external
provider. Requires installed Chromium and Playwright; downloads nothing.
"""
import argparse
from datetime import datetime,timedelta,timezone
import hashlib
from pathlib import Path
import tempfile
import sys
import time

REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO),str(REPO/"tests")]
from agent.tasks import TaskStore
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies
from test_http_integration import env_for,local_api,PASSWORD,request
from playwright.sync_api import sync_playwright,expect


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seed(root,version):
    oldpath=root/"v0.sqlite3";old=TaskStore(oldpath)
    now=datetime.now(timezone.utc)
    target=old.schedule("clock.now",{},now-timedelta(minutes=2))
    pred=old.schedule("memory.search_count",{"query":"synthetic private predecessor"},now-timedelta(minutes=1))
    for i in range(24):
        old.schedule("memory.search_count",{"query":f"synthetic private future {i}"},now+timedelta(days=1))
    old.schedule("reminder.local",{"text":"Синтетическое напоминание"},now+timedelta(days=2))
    source=fingerprint(oldpath)
    if version==0:return oldpath,target["id"],pred["id"],{oldpath:source}
    v2=root/"v2.sqlite3";stage_queue_controls(oldpath,v2)
    if version==2:return v2,target["id"],pred["id"],{oldpath:source}
    prior={oldpath:source,v2:fingerprint(v2)}
    v3=root/"v3.sqlite3";stage_queue_dependencies(v2,v3)
    return v3,target["id"],pred["id"],prior


def run(browser,w,h,version,screenshots=None):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);path,target,pred,sources=seed(root,version)
        store=TaskStore(path)
        with local_api(env_for(root,AGENT_DB_PATH=str(path))) as port:
            context=browser.new_context(viewport={"width":w,"height":h},device_scale_factor=1,is_mobile=True,has_touch=True)
            page=context.new_page();errors=[];mutations=[];run_requests=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            def capture(req):
                if req.method=="POST" and (req.url.endswith("/control") or req.url.endswith("/dependencies")):
                    mutations.append((req.url,req.post_data_json))
                if req.method=="POST" and req.url.endswith("/run-one"):run_requests.append(req.url)
            page.on("request",capture)
            page.goto(f"http://127.0.0.1:{port}/app/",wait_until="domcontentloaded")
            page.locator("#loginPassword").fill(PASSWORD);page.locator("#loginForm button").click()
            expect(page.locator("#mainApp")).to_be_visible(timeout=10000)
            page.locator('.nav-item[data-view=work]').click()
            if version in (0,2):
                expect(page.locator("#agentLegacyOpen")).to_be_enabled(timeout=10000)
                page.locator("#agentLegacyOpen").click()
            else:
                expect(page.locator("#agentFilter")).to_be_visible(timeout=10000)
                page.locator("#agentFilter").select_option("due")
            row=page.locator("#agentTaskList article").filter(has=page.get_by_text("Текущее время",exact=True))
            expect(row).to_have_count(1,timeout=10000)
            row.get_by_role("button",name="Управлять",exact=True).click()
            expect(page.locator("#taskControlTitle")).to_contain_text(target)
            if version==0:
                expect(page.locator("#taskControlStatus")).to_contain_text("миграция v2")
                expect(page.locator("#taskControlFields")).to_be_hidden()
                assert not mutations
                page.locator("#taskControlClose").click()
                expect(page.locator("#taskControlPanel")).to_be_hidden()
                assert fingerprint(path)==sources[path]
                print(f"{w}x{h}: v0 truthful unavailable, source unchanged")
                context.close();return
            expect(page.locator("#taskControlMeta")).to_contain_text("версия 0",timeout=10000)
            expect(page.locator("#agentRun")).to_be_disabled()
            page.locator("#taskPriority").select_option("2")
            page.locator("#taskPriorityPrepare").click()
            expect(page.locator("#taskControlConfirmText")).to_contain_text("Высокий")
            assert not mutations
            page.locator("#taskControlCancel").click()
            expect(page.locator("#taskControlConfirmPanel")).to_be_hidden()
            assert not mutations
            page.locator("#taskPriorityPrepare").click();page.locator("#taskControlConfirm").click()
            expect(page.locator("#taskControlMeta")).to_contain_text("версия 1")
            assert store.get(target)["priority"]==2
            page.locator("#taskPausePrepare").click()
            expect(page.locator("#taskControlConfirmText")).to_contain_text("Приостановить")
            assert len(mutations)==1
            page.locator("#taskControlConfirm").click()
            expect(page.locator("#taskControlMeta")).to_contain_text("версия 2")
            assert store.get(target)["paused"] is True
            if version==2:
                expect(page.locator("#taskDependencyUnavailable")).to_be_visible()
                expect(page.locator("#taskDependencyFields")).to_be_hidden()
                assert len(mutations)==2
                page.locator(".nav-item[data-view=home]").click()
                expect(page.locator("#taskControlPanel")).to_be_hidden()
                assert page.locator("#taskControlTitle").inner_text()==""
                assert not errors,errors
                assert all(fingerprint(p)==digest for p,digest in sources.items())
                print(f"{w}x{h}: v2 exact control CAS and truthful dependencies unavailable")
                context.close();return
            expect(page.locator("#taskDependencyFields")).to_be_visible()
            page.locator("#taskCandidateFirst").click()
            expect(page.locator("#taskCandidateList article")).to_have_count(20,timeout=10000)
            assert page.locator("#taskCandidateList").inner_text().find("synthetic private")==-1
            assert len(mutations)==2
            # Verify actual keyset page traversal, then choose the due predecessor.
            page.locator("#taskCandidateNext").click()
            expect(page.locator("#taskCandidateList article")).to_have_count(5)
            if pred not in page.locator("#taskCandidateList").inner_text():
                page.locator("#taskCandidateFirst").click()
                expect(page.locator("#taskCandidateList article")).to_have_count(20)
            candidate=page.locator("#taskCandidateList article").filter(has_text=pred)
            expect(candidate).to_have_count(1)
            candidate.get_by_role("button",name="Выбрать",exact=True).click()
            expect(page.locator("#taskSelectedDeps")).to_contain_text(pred)
            # Selecting is only a local draft; navigating pages preserves it.
            page.locator("#taskCandidateFirst").click()
            expect(page.locator("#taskCandidateList article")).to_have_count(20)
            expect(page.locator("#taskSelectedDeps")).to_contain_text(pred)
            assert len(mutations)==2
            expect(page.locator("#taskSelectedHeading")).to_contain_text("не сохранён")
            expect(page.locator("#taskPausePrepare")).to_be_disabled()
            expect(page.locator("#taskPriorityPrepare")).to_be_disabled()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            if screenshots:
                page.locator("#taskControlPanel").scroll_into_view_if_needed()
                page.evaluate("document.querySelector('#taskControlPanel').scrollIntoView({block:'start'})")
                page.wait_for_timeout(150)
                page.screenshot(path=str(screenshots/f"agent-controls-{w}x{h}.png"))
            page.locator("#taskDependenciesPrepare").click()
            expect(page.locator("#taskControlConfirmText")).to_contain_text(pred)
            assert len(mutations)==2
            page.locator("#taskControlConfirm").click()
            expect(page.locator("#taskControlMeta")).to_contain_text("версия 3")
            expect(page.locator("#taskDependencyState")).to_contain_text("Ожидает предшественников")
            expect(page.locator("#taskSelectedHeading")).to_contain_text("Сохранённые")
            assert store.get(target)["paused"] is True
            assert [x["id"] for x in store.get(target)["dependencies"]]==[pred]
            page.locator("#taskPausePrepare").click()
            expect(page.locator("#taskControlConfirmText")).to_contain_text("Возобновить")
            assert len(mutations)==3 and not run_requests
            page.locator("#taskControlConfirm").click()
            expect(page.locator("#taskControlMeta")).to_contain_text("версия 4")
            assert not store.get(target)["paused"] and not run_requests
            assert [body["expected_revision"] for _,body in mutations]==[0,1,2,3]
            assert all(body["confirm"] is True for _,body in mutations)
            if screenshots:
                page.locator("#taskControlPanel").scroll_into_view_if_needed()
                page.evaluate("document.querySelector('#taskControlPanel').scrollIntoView({block:'start'})")
                page.wait_for_timeout(150)
                page.screenshot(path=str(screenshots/f"agent-waiting-{w}x{h}.png"))
            page.locator("#taskControlClose").click()
            expect(page.locator("#taskControlPanel")).to_be_hidden()
            expect(page.locator("#agentRun")).to_be_enabled()
            page.locator("#agentRun").click()
            for _ in range(50):
                if store.get(pred)["status"]=="succeeded":break
                time.sleep(.1)
            assert store.get(pred)["status"]=="succeeded",store.get(pred)
            assert store.get(target)["status"]=="queued"
            expect(page.locator("#agentRun")).to_be_enabled()
            page.locator("#agentRun").click()
            for _ in range(50):
                if store.get(target)["status"]=="succeeded":break
                time.sleep(.1)
            assert store.get(target)["status"]=="succeeded",store.get(target)
            assert len(run_requests)==2
            # A staged draft is cleared on switching sections, not applied.
            page.locator("#agentFilter").select_option("queued")
            future=page.locator("#agentTaskList article").filter(has=page.get_by_text("memory.search_count",exact=True)).filter(has=page.get_by_role("button",name="Управлять",exact=True)).first
            future.get_by_role("button",name="Управлять",exact=True).click()
            expect(page.locator("#taskControlMeta")).to_contain_text("версия 0")
            page.locator("#taskPausePrepare").click()
            expect(page.locator("#taskControlConfirmPanel")).to_be_visible()
            page.locator(".nav-item[data-view=memory]").click()
            expect(page.locator("#taskControlPanel")).to_be_hidden()
            assert page.locator("#taskControlTitle").inner_text()==""
            assert page.locator("#taskControlConfirmText").inner_text()==""
            assert len(mutations)==4,mutations
            # Dispatch actual app visibility lifecycle on this synthetic page.
            page.locator(".nav-item[data-view=work]").click()
            future=page.locator("#agentTaskList article").filter(has=page.get_by_text("memory.search_count",exact=True)).filter(has=page.get_by_role("button",name="Управлять",exact=True)).first
            future.get_by_role("button",name="Управлять",exact=True).click()
            expect(page.locator("#taskControlMeta")).to_contain_text("версия 0")
            page.locator("#taskPausePrepare").click()
            expect(page.locator("#taskControlConfirmPanel")).to_be_visible()
            page.evaluate("""() => {window.fixtureHidden=true;Object.defineProperty(document,'hidden',
                  {configurable:true,get:()=>window.fixtureHidden});document.dispatchEvent(new Event('visibilitychange'));}""")
            expect(page.locator("#taskControlPanel")).to_be_hidden()
            assert not page.locator("#taskControlConfirmText").inner_text()
            page.evaluate("()=>{window.fixtureHidden=false;document.dispatchEvent(new Event('visibilitychange'));}")
            future.get_by_role("button",name="Управлять",exact=True).click()
            expect(page.locator("#taskControlMeta")).to_contain_text("версия 0")
            page.locator("#taskPausePrepare").click()
            page.locator(".nav-item[data-view=more]").click()
            page.locator("#logoutButton").click();expect(page.locator("#loginPassword")).to_be_visible()
            assert not page.locator("#taskControlTitle").inner_text()
            assert not page.locator("#taskControlConfirmText").inner_text()
            assert len(mutations)==4,mutations
            assert all(fingerprint(p)==digest for p,digest in sources.items())
            assert not errors,errors
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            print(f"{w}x{h}: v3 4 confirmed CAS, 2 candidate pages, distinct pause/deps/resume, explicit 2 runs in dependency order, nav/hidden/logout cleanup")
            context.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium",type=Path,required=True)
    parser.add_argument("--screenshots",type=Path)
    args=parser.parse_args()
    if args.screenshots:args.screenshots.mkdir(parents=True,exist_ok=False)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium),headless=True,args=["--disable-dev-shm-usage"])
        try:
            run(browser,390,844,0)
            run(browser,390,844,2)
            for w,h in ((390,844),(320,568),(844,390)):
                run(browser,w,h,3,args.screenshots)
        finally:browser.close()


if __name__=="__main__":main()
