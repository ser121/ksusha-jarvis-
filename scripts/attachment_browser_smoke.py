"""Optional genuine Chromium smoke for synthetic v4 attachments (loopback only).
Requires Playwright and a locally installed Chromium binary; never downloads anything.
"""
import argparse,sys,tempfile
from pathlib import Path
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(REPO))
sys.path.insert(0,str(REPO/"tests"))
from memory.sqlite_store import MemoryStore
from memory.folders import create_folder_staging
from memory.links import create_link_staging
from memory.attachments import create_attachment_staging, AttachmentStore
from test_http_integration import env_for,local_api,PASSWORD,request
from playwright.sync_api import sync_playwright,expect

def seed(root,v4):
    p=root/"v1.sqlite3";m=MemoryStore(p);ident=m.add_item("sergio","project","Тестовый проект K-01","Вымышленная тестовая запись")
    if v4:
        p2=root/"v2.sqlite3";p3=root/"v3.sqlite3";create_folder_staging(p,p2);create_link_staging(p2,p3);create_attachment_staging(p3,root/"memory.sqlite3")
        a=AttachmentStore(root/"memory.sqlite3")
        a.create("sergio",ident,"Описание проекта.txt","text/plain","Вымышленный файл".encode(),confirm=True)
    else:m.backup_to(root/"memory.sqlite3")
    return ident
def run(browser, w,h, v4=True, screenshots=None):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);ident=seed(root,v4)
        with local_api(env_for(root)) as port:
            context=browser.new_context(viewport={"width":w,"height":h},device_scale_factor=1,is_mobile=True,has_touch=True,accept_downloads=True)
            page=context.new_page();errors=[];posts=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.on("request", lambda r:posts.append(r.url) if r.method=="POST" and "/v2/memory/attachments" in r.url else None)
            page.goto(f"http://127.0.0.1:{port}/app/",wait_until="domcontentloaded")
            expect(page.locator("#loginPassword")).to_be_visible(timeout=10000)
            page.locator("#loginPassword").fill(PASSWORD);page.locator("#loginForm button").click()
            expect(page.locator("#mainApp")).to_be_visible(timeout=10000)
            page.locator(".nav-item[data-view=memory]").click()
            page.locator(".branch[data-folder=projects]").click()
            expect(page.get_by_text("Тестовый проект K-01",exact=True)).to_be_visible(timeout=10000)
            page.get_by_role("button",name="Редактировать",exact=True).click()
            expect(page.locator("#attachmentsOpen")).to_be_enabled(timeout=10000)
            page.locator("#attachmentsOpen").click()
            if not v4:
                expect(page.locator("#attachmentsStatus")).to_contain_text("миграция v4")
                expect(page.locator("#attachmentsControls")).to_be_hidden()
                assert not posts
                print(f"{w}x{h}: v1 unavailable")
                context.close();return
            expect(page.locator("#attachmentsList")).to_contain_text("Описание проекта.txt",timeout=10000)
            expect(page.locator("#attachmentsFile")).to_be_enabled()
            contents=b"synthetic upload only"
            page.locator("#attachmentsFile").set_input_files({"name":"Файл проверки.txt","mimeType":"text/plain","buffer":contents})
            expect(page.locator("#attachmentsConfirmText")).to_contain_text("Файл проверки.txt")
            assert not posts
            page.locator("#attachmentsConfirm").click()
            expect(page.locator("#attachmentsList")).to_contain_text("Файл проверки.txt",timeout=10000)
            expect(page.locator("#attachmentsStatus")).to_contain_text("подтверждено")
            assert len(posts)==1
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            if screenshots:
                page.locator("#attachmentsPanel").scroll_into_view_if_needed()
                page.evaluate("document.querySelector('#attachmentsPanel').scrollIntoView({block:'start'})")
                page.wait_for_timeout(200)
                page.screenshot(path=str(screenshots/"k01-attachments-390.png"),animations="disabled")
            row=page.locator("#attachmentsList article").filter(has_text="Файл проверки.txt")
            with page.expect_download(timeout=10000) as event: row.get_by_role("button",name="Скачать файл").click()
            dl=event.value
            assert dl.suggested_filename=="Файл проверки.txt",dl.suggested_filename
            assert Path(dl.path()).read_bytes()==contents
            expect(page.locator("#attachmentsStatus")).to_contain_text("Контрольная сумма совпала")
            row.get_by_role("button",name="Архивировать").click()
            expect(page.locator("#attachmentsConfirmText")).to_contain_text("Архивировать")
            page.locator("#attachmentsConfirm").click()
            expect(page.locator("#attachmentsList")).to_contain_text("Файл проверки.txt",timeout=10000)
            expect(page.locator("#attachmentsList")).not_to_contain_text("Описание проекта.txt")
            expect(page.locator("#attachmentsStatus")).to_contain_text("подтверждено")
            assert len(posts)==2
            if screenshots:
                page.evaluate("document.querySelector('#attachmentsPanel').scrollIntoView({block:'start'})")
                page.wait_for_timeout(200)
                page.screenshot(path=str(screenshots/"k01-attachments-archive-390.png"),animations="disabled")
            page.locator("#attachmentsList").get_by_role("button",name="Восстановить").click()
            page.locator("#attachmentsConfirm").click()
            expect(page.locator("#attachmentsList")).to_contain_text("Описание проекта.txt")
            expect(page.locator("#attachmentsList")).to_contain_text("Файл проверки.txt")
            assert len(posts)==3
            page.locator("#attachmentsFile").set_input_files({"name":"Не отправлять.txt","mimeType":"text/plain","buffer":b"never send"})
            expect(page.locator("#attachmentsConfirmText")).to_contain_text("Не отправлять")
            page.locator(".nav-item[data-view=work]").click()
            expect(page.locator("#attachmentsPanel")).to_be_hidden()
            assert page.locator("#attachmentsList").inner_text()==""
            assert page.locator("#attachmentsSource").inner_text()==""
            assert page.locator("#attachmentsFile").input_value()==""
            assert len(posts)==3
            assert not errors,errors
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            api=request(port,"/v2/memory/attachments?item_id="+ident)[2]
            assert api["total"]==2
            print(f"{w}x{h}: real HTTP, upload exact download CAS archive/restore, cleanup, {len(posts)} POST")
            context.close()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium",type=Path,required=True,help="Local Chromium headless binary")
    parser.add_argument("--screenshots",type=Path,help="Optional NEW directory for synthetic screenshots")
    args=parser.parse_args()
    if not args.chromium.is_file():
        parser.error("Expected a local Chromium executable")
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=False)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium.resolve()),headless=True,args=["--disable-dev-shm-usage"])
        try:
            run(browser,390,844,screenshots=args.screenshots)
            run(browser,320,568)
            run(browser,844,390)
            run(browser,390,844,v4=False)
        finally:
            browser.close()


if __name__=="__main__":
    main()
