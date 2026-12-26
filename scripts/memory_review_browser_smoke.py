"""Optional real Chromium loopback regression for MEMORY suggestion review visibility."""
import argparse
from pathlib import Path
import sys
import tempfile

REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO),str(REPO/"tests")]
from memory.sqlite_store import MemoryStore
from test_http_integration import env_for,local_api,PASSWORD
from playwright.sync_api import sync_playwright,expect

TITLE="Синтетическое предложение"
CONTENT="Синтетическое содержимое для проверки видимости"
REVIEW="/v2/memory/suggestions/review"


def run(browser,w,h):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);store=MemoryStore(root/"memory.sqlite3")
        suggestion=store.create_suggestion("sergio","fact",TITLE,CONTENT,source_type="user_manual")
        decision="/v2/memory/suggestions/"+suggestion+"/decision"
        setup="import urllib.request\ndef denied(self,*args,**kwargs): raise AssertionError('Unexpected provider request')\nurllib.request.OpenerDirector.open=denied"
        with local_api(env_for(root),setup_code=setup) as port:
            origin=f"http://127.0.0.1:{port}"
            context=browser.new_context(viewport={"width":w,"height":h},is_mobile=True,has_touch=True,
                                        reduced_motion="reduce",service_workers="block")
            page=context.new_page();requests=[];errors=[];foreign=[]
            def local_only(route):
                if route.request.url.startswith(origin+"/"):route.continue_()
                else:foreign.append(route.request.url);route.abort()
            page.route("**/*",local_only)
            page.on("request",lambda r:requests.append((r.method,r.url)))
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(origin+"/app/");page.locator("#loginPassword").fill(PASSWORD)
            page.locator("#loginForm button").click();expect(page.locator("#mainApp")).to_be_visible(timeout=10000)
            page.locator(".nav-item[data-view=memory]").click()
            page.evaluate("""() => {
              window.fixtureHidden=false;
              Object.defineProperty(document,'hidden',{configurable:true,get:()=>window.fixtureHidden});
              window.fixtureVisibility=(hidden)=>{window.fixtureHidden=hidden;document.dispatchEvent(new Event('visibilitychange'));};
              window.fixtureOriginalFetch=window.fetch.bind(window);
              window.fixtureHold=(path)=>{
                let release;window.fixtureHeld=false;window.fixtureReleased=false;
                const waiting=new Promise(r=>release=r);window.fixtureRelease=release;
                window.fetch=async (input,opts)=>{
                  const result=await window.fixtureOriginalFetch(input,opts);
                  if(typeof input==='string'&&input.split('?')[0]===path){
                    window.fixtureHeld=true;await waiting;window.fixtureReleased=true;
                  }
                  return result;
                };
              };
            }""")
            def review_reads():return sum(m=="GET" and REVIEW in u for m,u in requests)
            def decisions():return sum(m=="POST" and u.endswith(decision) for m,u in requests)
            def no_review():
                expect(page.locator("#reviewPanel")).to_be_hidden()
                assert page.locator("#reviewOpen").get_attribute("aria-expanded")=="false"
                assert not page.locator("#reviewItems").text_content()
                assert not page.locator("#reviewStatus").text_content()
            def show_review():
                page.locator("#reviewOpen").click()
                row=page.locator("#reviewItems article").filter(has_text=TITLE)
                expect(row).to_be_visible(timeout=10000);assert row.locator("pre").text_content()==CONTENT
                return row
            def background():page.evaluate("fixtureVisibility(true)");no_review()
            def foreground():page.evaluate("fixtureVisibility(false)");no_review()
            def hold(path):page.evaluate("path=>fixtureHold(path)",path)
            def release():
                page.evaluate("fixtureRelease();window.fetch=fixtureOriginalFetch")
                page.wait_for_function("window.fixtureReleased")
                page.wait_for_timeout(100)
            row=show_review();row.get_by_role("button",name="Одобрить",exact=True).click()
            confirm=page.get_by_role("button",name="Подтвердить одобрение",exact=True)
            expect(confirm).to_be_visible();confirm.evaluate("el=>window.fixtureDetached=el")
            reads=review_reads();background();page.evaluate("fixtureDetached.click()");assert decisions()==0
            foreground();page.evaluate("fixtureDetached.click();delete window.fixtureDetached");assert decisions()==0
            assert review_reads()==reads and len(store.list_suggestions("sergio"))==1 and not store.list_items("sergio")
            # Native authenticated GET completes but its JS response is delayed across visibility loss.
            hold(REVIEW);page.locator("#reviewOpen").click();page.wait_for_function("window.fixtureHeld")
            reads=review_reads();background();release();no_review();foreground();assert review_reads()==reads
            # Explicit new review, explicit one decision, real server commits before response is delayed.
            row=show_review();row.get_by_role("button",name="Одобрить",exact=True).click()
            hold(decision);page.get_by_role("button",name="Подтвердить одобрение",exact=True).click()
            page.wait_for_function("window.fixtureHeld");assert decisions()==1
            assert not store.list_suggestions("sergio") and len(store.list_items("sergio"))==1
            reads=review_reads();background();release();no_review();foreground()
            assert review_reads()==reads and decisions()==1
            page.locator("#reviewOpen").click();expect(page.locator("#reviewStatus")).to_contain_text("0 из 0 ожидающих",timeout=10000)
            expect(page.locator("#reviewStatus")).to_contain_text("мог применить",timeout=10000)
            assert page.locator("#reviewItems article").count()==0
            assert decisions()==1 and len(store.list_items("sergio"))==1
            assert not foreign and not errors,(foreign,errors)
            assert all(u.startswith(origin+"/") for _,u in requests)
            assert not any(m=="POST" and "/v2/memory" in u and not u.endswith(decision) for m,u in requests)
            print(f"{w}x{h}: hidden review cleared; stale confirmation/GET ignored; committed decision not replayed; explicit fresh queue + uncertainty notice",flush=True)
            context.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--chromium",type=Path,required=True);args=parser.parse_args()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium),headless=True,args=["--disable-background-networking","--disable-dev-shm-usage"])
        try:
            for w,h in ((390,844),(320,568),(844,390)):run(browser,w,h)
        finally:browser.close()

if __name__=="__main__":main()
