"""Optional real browser TLS/session test; temporary isolated NSS trust ONLY.

Never installs a system/iPhone trust root, never contacts a VPS or provider.
Requires existing Chromium, Playwright, openssl and certutil. Downloads nothing.
"""
import argparse
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright
REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO),str(REPO/'tests')]
from test_http_integration import env_for,PASSWORD


def run(chromium,root):
    nss=root/'home'/'.pki'/'nssdb';nss.mkdir(parents=True)
    def command(*args):
        subprocess.run(args,cwd=root,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=15)
    command('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=K01 disposable test CA','-keyout','ca.key','-out','ca.pem','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign')
    command('openssl','req','-new','-newkey','rsa:2048','-nodes','-subj','/CN=127.0.0.1','-keyout','leaf.key','-out','leaf.csr')
    (root/'extensions').write_text('subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth\nkeyUsage=digitalSignature,keyEncipherment\nbasicConstraints=critical,CA:FALSE\n')
    command('openssl','x509','-req','-in','leaf.csr','-CA','ca.pem','-CAkey','ca.key','-CAcreateserial','-days','1','-extfile','extensions','-out','leaf.pem')
    command('certutil','-N','-d',f'sql:{nss}','--empty-password')
    command('certutil','-A','-d',f'sql:{nss}','-n','K01 test-local CA','-t','C,,','-i',str(root/'ca.pem'))
    trusted=ssl.create_default_context(cafile=str(root/'ca.pem'))
    data=root/'synthetic';data.mkdir()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    origin=f'https://127.0.0.1:{port}'
    child=subprocess.Popen([sys.executable,'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',str(port),'--ssl-keyfile',str(root/'leaf.key'),'--ssl-certfile',str(root/'leaf.pem'),'--no-access-log'],cwd=REPO,env=env_for(data,APP_API_TOKEN='',AI_PROVIDER='openai_compatible',AI_API_KEY='',AI_BASE_URL='',AI_MODEL='',VOICE_PROVIDER='disabled'),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=trusted))
        for _ in range(60):
            if child.poll() is not None:raise RuntimeError('Test backend stopped')
            try:
                with opener.open(origin+'/health',timeout=1) as r:assert r.status==200
                break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('TLS not ready')
        # Outside the temporary extra trust, this test-only CA must be rejected.
        try:
            urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context())).open(origin+'/health',timeout=1)
        except urllib.error.URLError as e:
            assert isinstance(e.reason,ssl.SSLCertVerificationError)
        else:raise AssertionError('Unexpected trust in the disposable CA')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chromium,args=['--no-sandbox','--disable-background-networking'],env={**os.environ,'HOME':str(root/'home')})
            for w,h in [(390,844),(320,568),(844,390)]:
                c=browser.new_context(viewport={'width':w,'height':h},ignore_https_errors=False,service_workers='block',reduced_motion='reduce')
                page=c.new_page();calls=[]; errors=[]
                page.on('response',lambda r:calls.append((r.request.method,r.url,r.status)))
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
                page.goto(origin+'/app/');assert page.evaluate('window.isSecureContext')
                page.locator('#loginPassword').fill(PASSWORD);page.locator('#loginForm button').click()
                page.locator('#mainApp').wait_for(state='visible');page.wait_for_function("document.querySelector('#voiceDetail').textContent==='Серверная речь выключена'")
                assert page.locator('.status-right').inner_text()=='HTTPS'
                cookies=c.cookies();assert len(cookies)==1 and cookies[0]['secure'] and cookies[0]['httpOnly'] and cookies[0]['sameSite']=='Strict'
                assert ('GET',origin+'/voice/capabilities',200) in calls
                page.locator('.nav-item[data-view=more]').click();page.locator('#logoutButton').click()
                page.locator('#loginScreen').wait_for(state='visible');page.wait_for_function("document.querySelector('#loginError').textContent.includes('Сессия завершена')")
                assert not c.cookies();assert not errors,errors
                print(w,h,'trusted synthetic TLS, no ignored cert errors, Secure/HttpOnly/Strict, session+voice 200, logout',flush=True)
                c.close()
            browser.close()
    finally:
        if child.poll() is None:child.terminate()
        try:child.wait(timeout=10)
        except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)


if __name__=='__main__':
    parser=argparse.ArgumentParser(allow_abbrev=False);parser.add_argument('--synthetic-only',action='store_true',required=True);parser.add_argument('--chromium',required=True)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='k01-tls-synthetic-') as tmp:run(args.chromium,Path(tmp))
