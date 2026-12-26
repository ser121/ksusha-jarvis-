"""Optional actual Chromium local voice smoke with a synthetic virtual microphone.
No real microphone, external model, paid service, or audio upload. Requires local
Chromium and Playwright; this script never downloads a browser.
"""
import argparse
from pathlib import Path
import tempfile
import sys

REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO),str(REPO/"tests")]
from test_http_integration import env_for,local_api,PASSWORD
from playwright.sync_api import sync_playwright,expect


def run(browser,w,h,screenshots=None):
    with tempfile.TemporaryDirectory() as tmp,local_api(env_for(Path(tmp))) as port:
        origin=f"http://127.0.0.1:{port}"
        context=browser.new_context(viewport={"width":w,"height":h},device_scale_factor=1,
                                    is_mobile=True,has_touch=True,permissions=["microphone"])
        page=context.new_page()
        page.add_init_script("""(() => {
            window.fixtureTracks=[];window.fixtureRevoked=[];
            const md=navigator.mediaDevices;if(!md)return;
            const gum=md.getUserMedia.bind(md);
            md.getUserMedia=async(...args)=>{
                const stream=await gum(...args);
                window.fixtureTracks.push(...stream.getTracks());return stream;
            };
            const revoke=URL.revokeObjectURL.bind(URL);
            URL.revokeObjectURL=url=>{window.fixtureRevoked.push(url);revoke(url);};
        })()""")
        errors=[];uploads=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.on("request",lambda r: uploads.append(r.url) if r.method=="POST" and ("/voice/" in r.url or r.url.endswith("/chat")) else None)
        page.goto(origin+"/app/",wait_until="domcontentloaded")
        page.locator("#loginPassword").fill(PASSWORD)
        page.locator("#loginForm button").click()
        expect(page.locator("#mainApp")).to_be_visible(timeout=10000)
        page.locator('.nav-item[data-view=chat]').click()
        assert page.evaluate("window.fixtureTracks.length") == 0
        expect(page.locator("#voiceStart")).to_be_enabled()
        page.locator("#voiceStart").click()
        expect(page.locator("#voiceStatus")).to_contain_text("Идёт запись",timeout=5000)
        page.wait_for_timeout(1550)
        expect(page.locator("#voiceStop")).to_be_enabled()
        page.locator("#voiceStop").click()
        expect(page.locator("#voicePreview")).to_be_visible(timeout=5000)
        expect(page.locator("#voiceStatus")).to_contain_text("Запись готова")
        expect(page.locator("#voiceTranscribe")).to_be_disabled()
        blob=page.locator("#voicePreview").get_attribute("src")
        assert blob and blob.startswith("blob:")
        result=page.evaluate("""async url=>{
            const b=await(await fetch(url)).blob();
            const ctx=new OfflineAudioContext(1,16000,16000);
            const audio=await ctx.decodeAudioData(await b.arrayBuffer());
            return {bytes:b.size,type:b.type,duration:audio.duration};
        }""",blob)
        assert 0<result["bytes"]<=5*1024*1024 and result["duration"]>0,result
        assert page.evaluate("window.fixtureTracks.length===1 && window.fixtureTracks.every(t=>t.readyState==='ended')")
        # Playback uses the native audio element, and never an external endpoint.
        page.evaluate("async()=>{await document.querySelector('#voicePreview').play()}")
        page.wait_for_function("document.querySelector('#voicePreview').currentTime>0.15",timeout=3000)
        page.evaluate("document.querySelector('#voicePreview').pause()")
        if screenshots:
            page.locator("#voicePreview").scroll_into_view_if_needed()
            page.screenshot(path=str(screenshots/f"voice-{w}x{h}.png"))
        page.locator("#voiceDiscard").click()
        expect(page.locator("#voicePreview")).to_be_hidden()
        assert page.locator("#voicePreview").get_attribute("src") is None
        assert page.evaluate("url=>window.fixtureRevoked.includes(url)",blob)
        page.locator("#voiceStart").click()
        expect(page.locator("#voiceStatus")).to_contain_text("Идёт запись")
        page.locator(".nav-item[data-view=work]").click()
        assert page.evaluate("window.fixtureTracks.length===2 && window.fixtureTracks.every(t=>t.readyState==='ended')")
        page.locator(".nav-item[data-view=chat]").click()
        expect(page.locator("#voicePreview")).to_be_hidden()
        expect(page.locator("#voiceStatus")).to_contain_text("Готово к записи")
        assert not errors,errors
        assert not uploads,uploads
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        print(f"{w}x{h}: local fake mic recording/decoded and played preview {result['bytes']} bytes {result['duration']:.2f}s; ended tracks, revoked URL, navigation cleanup, zero voice/chat POST")
        context.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium",type=Path,required=True)
    parser.add_argument("--screenshots",type=Path)
    args=parser.parse_args()
    if args.screenshots:args.screenshots.mkdir(parents=True,exist_ok=False)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium),headless=True,
            args=["--disable-dev-shm-usage","--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"])
        try:
            for w,h in ((390,844),(320,568),(844,390)):
                run(browser,w,h,args.screenshots)
        finally:browser.close()


if __name__=="__main__":main()
