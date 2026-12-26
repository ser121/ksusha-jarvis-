"""Optional actual Chromium session regression, isolated synthetic loopback only.
Requires an existing Chromium/Playwright installation. No downloads or VPS.
"""
import argparse
import sys
import pathlib
import tempfile
import json
from playwright.sync_api import sync_playwright
repo=pathlib.Path(__file__).resolve().parents[1]
sys.path[:0]=[str(repo),str(repo/'tests')]
from test_http_integration import local_api,env_for,PASSWORD,request
parser=argparse.ArgumentParser(allow_abbrev=False)
parser.add_argument('--synthetic-only', action='store_true', required=True)
parser.add_argument('--chromium', required=True)
args=parser.parse_args()
setup="import urllib.request\ndef no_open(self,*args,**kwargs): raise AssertionError('Unexpected provider network')\nurllib.request.OpenerDirector.open=no_open"
with tempfile.TemporaryDirectory() as td,local_api(env_for(pathlib.Path(td),APP_API_TOKEN=''),setup_code=setup) as port,sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=args.chromium,args=['--no-sandbox','--disable-background-networking'])
    url=f'http://127.0.0.1:{port}'
    for width,height in [(390,844),(320,568),(844,390)]:
        for mode in ('native','cookie-refused','network-loss'):
            ctx=browser.new_context(viewport={'width':width,'height':height},service_workers='block',reduced_motion='reduce')
            p=ctx.new_page();rows=[];responses=[];errors=[];posted=[False]
            p.on('request',lambda r:rows.append((r.method,r.url)))
            p.on('response',lambda r:responses.append((r.request.method,r.url,r.status)))
            p.on('pageerror',lambda e:errors.append(str(e)))
            def intercept(route):
                r=route.request
                if not r.url.startswith(url+'/'):raise AssertionError('Non-loopback browser request')
                if r.url==url+'/auth/session':
                    if r.method=='POST':
                        posted[0]=True
                        if mode=='cookie-refused':
                            # Real backend issues the cookie; emulate a browser refusing
                            # to store it by dropping only the Set-Cookie response header.
                            code,headers,data=request(port,'/auth/session',method='POST',auth=False,body={'password':PASSWORD})
                            assert code==200 and 'Secure' in headers['Set-Cookie'] and 'HttpOnly' in headers['Set-Cookie'] and 'SameSite=strict' in headers['Set-Cookie']
                            route.fulfill(status=code,headers={'Content-Type':'application/json','Cache-Control':'no-store'},body=json.dumps(data));return
                    if r.method=='GET' and posted[0] and mode=='network-loss':
                        route.abort('connectionreset');return
                route.continue_()
            p.route('**/*',intercept)
            p.goto(url+'/app/');p.wait_for_function("document.querySelector('#loginScreen').hidden===false && document.querySelector('#loginForm button').disabled===false")
            # Wait for the initial auth GET to finish, not only initial static HTML.
            p.wait_for_function("document.querySelector('#loginScreen').hidden===false");p.wait_for_timeout(600);assert ('GET',url+'/auth/session',401) in responses,(responses,errors,p.locator('#loginError').inner_text())
            p.locator('#loginPassword').fill(PASSWORD);p.locator('#loginForm button').click()
            if mode=='native':
                p.locator('#mainApp').wait_for(state='visible');p.wait_for_function("document.querySelector('#voiceDetail').textContent==='Серверная речь выключена'")
                assert p.locator('.status-right').inner_text()=='LOCAL'
                cookie=ctx.cookies();assert len(cookie)==1 and cookie[0]['secure'] and cookie[0]['httpOnly'] and cookie[0]['sameSite']=='Strict'
                assert p.evaluate('document.cookie')==''
                assert [(m,c) for m,u,c in responses if u==url+'/auth/session']==[('GET',401),('POST',200),('GET',200)]
                assert ('GET',url+'/voice/capabilities',200) in responses
                p.evaluate("window.dispatchEvent(new Event('offline'))");assert p.locator('.status-right').inner_text()=='CHECK'
                p.evaluate("window.dispatchEvent(new Event('online'))");p.wait_for_function("document.querySelector('.status-right').textContent==='LOCAL'")
                assert len([r for r in rows if r==('POST',url+'/auth/session')])==1
                p.locator('.nav-item[data-view=more]').click();p.locator('#logoutButton').click();p.locator('#loginScreen').wait_for(state='visible');p.wait_for_function("document.querySelector('#loginForm button').disabled===false");assert not ctx.cookies()
            else:
                expected='Secure-cookie' if mode=='cookie-refused' else 'Нет подтверждения связи'
                p.wait_for_function('(x)=>document.querySelector("#loginError").textContent.includes(x)',arg=expected)
                assert p.locator('#mainApp').is_hidden() and p.locator('#loginPassword').input_value()==''
                assert len([r for r in rows if r==('POST',url+'/auth/session')])==1
                assert not any(u==url+'/voice/capabilities' for _,u in rows)
            assert not errors,errors
            print(f'{width}x{height} {mode}: PASS',flush=True)
            ctx.close()
    browser.close()
