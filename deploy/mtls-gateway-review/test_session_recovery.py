"""Source-only actual K-01 ASGI session rotation fixture; no real service.
Uses explicitly selected exact #133 checkout and disposable settings,
not an implementation of a production rotation operator or nginx test.
"""
import argparse
import asyncio
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

COMMIT="7c1c0ec0c1daab033c0d58c7c2d83200e4261c49"
OLD_PASSWORD="synthetic-old-preview-password-only"
NEW_PASSWORD="synthetic-new-preview-password-only"
OLD_SECRET="synthetic-old-preview-signing-secret-not-real-123"
NEW_SECRET="synthetic-new-preview-signing-secret-not-real-456"


def require(condition):
    if not condition:raise RuntimeError("Synthetic session recovery check refused")


async def fixture(main,root):
    async def send(path,expected,*,method="GET",body=None,cookie=None,api_key=None):
        data=b"" if body is None else json.dumps(body).encode()
        headers=[(b"host",b"gateway.synthetic.invalid"),(b"accept",b"application/json")]
        if body is not None:headers.extend([(b"content-type",b"application/json"),(b"content-length",str(len(data)).encode())])
        if cookie is not None:headers.append((b"cookie",f"{main.SESSION_COOKIE_NAME}={cookie}".encode()))
        if api_key is not None:headers.append((b"x-api-key",api_key.encode()))
        scope={"type":"http","asgi":{"version":"3.0","spec_version":"2.4"},"http_version":"1.1",
               "scheme":"https","method":method,"path":path,"raw_path":path.encode(),
               "query_string":b"","root_path":"","headers":headers,
               "client":("127.0.0.1",12345),"server":("127.0.0.1",18443)}
        messages=[];sent=False
        async def receive():
            nonlocal sent
            if not sent:sent=True;return {"type":"http.request","body":data,"more_body":False}
            await asyncio.Event().wait()
        async def collect(msg):messages.append(msg)
        await asyncio.wait_for(main.app(scope,receive,collect),5)
        start=next(m for m in messages if m["type"]=="http.response.start")
        require(start["status"]==expected)
        return dict(start["headers"])
    async def login(password):
        hdr=await send("/auth/session",200,method="POST",body={"password":password})
        cookie=SimpleCookie(hdr[b"set-cookie"].decode());require(len(cookie)==1)
        m=cookie[main.SESSION_COOKIE_NAME]
        require(m["secure"] and m["httponly"] and m["samesite"].lower()=="strict")
        return m.value

    require(main.APP_API_TOKEN=="")
    await send("/auth/session",401)
    await send("/memory",401,api_key="synthetic-old-legacy-token")
    stolen,spare=await login(OLD_PASSWORD),await login(OLD_PASSWORD)
    require(stolen!=spare)
    await send("/auth/session",200,cookie=stolen)
    await send("/auth/session",200,cookie=spare)
    # Ordinary logout can revoke only this token, not another phone's cookie.
    await send("/auth/session",200,method="DELETE",cookie=spare)
    await send("/auth/session",401,cookie=spare)
    await send("/auth/session",200,cookie=stolen)
    second=await login(OLD_PASSWORD)
    before=(root/"sessions.db").read_bytes()
    # Simulate the end state of an approved secret/password rotation, not
    # production restart or file/env mutation. Persistent store is retained.
    with patch.object(main,"APP_SESSION_SECRET",NEW_SECRET),patch.object(main,"K01_LOGIN_PASSWORD",NEW_PASSWORD):
        for token in (stolen,second):
            await send("/auth/session",401,cookie=token)
            await send("/memory",401,cookie=token)
        require((root/"sessions.db").read_bytes()==before)
        await send("/auth/session",401,method="POST",body={"password":OLD_PASSWORD})
        fresh=await login(NEW_PASSWORD)
        require(fresh not in (stolen,second))
        await send("/auth/session",200,cookie=fresh)
        await send("/auth/session",401,cookie=stolen)
    # No real rotation rollback is permitted: demonstrate old signing key
    # and old session allowlist can still validate a stolen token.
    await send("/auth/session",200,cookie=stolen)

def main():
    parser=argparse.ArgumentParser(allow_abbrev=False);parser.add_argument("--synthetic-only",action="store_true")
    parser.add_argument("--source",required=True);args=parser.parse_args();require(args.synthetic_only)
    source=Path(args.source).resolve()
    env={"PATH":os.defpath,"LANG":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"}
    def git(*args):
        return subprocess.run(["git","-C",str(source),*args],env=env,capture_output=True,check=True)
    require(git("rev-parse","HEAD").stdout.decode().strip()==COMMIT)
    require(not git("status","--porcelain","--untracked-files=all","--","backend","agent","memory","voice").stdout)
    with tempfile.TemporaryDirectory(prefix="k01-session-recovery-synthetic-") as directory:
        root=Path(directory)
        os.environ.clear();os.environ.update({**env,"HOME":str(root),"TMPDIR":str(root),
            "MEMORY_DB_PATH":str(root/"memory.db"),"MEMORY_LEGACY_JSON_PATH":str(root/"legacy.json"),
            "AGENT_DB_PATH":str(root/"agent.db"),"SESSION_DB_PATH":str(root/"sessions.db"),
            "K01_LOGIN_PASSWORD":OLD_PASSWORD,"APP_SESSION_SECRET":OLD_SECRET,"APP_API_TOKEN":"",
            "AI_PROVIDER":"openai_compatible","AI_API_KEY":"","AI_BASE_URL":"","AI_MODEL":"",
            "AI_OPENAI_ALLOW_REMOTE":"false","AI_OPENAI_ALLOW_PAYG":"false","AI_OPENAI_FORWARD_MEMORY":"false",
            "VOICE_PROVIDER":"disabled","AGENT_PLAN_RUNTIME_MODE":"disabled","AI_REMOTE_DURABLE_BUDGET_PATH":""})
        sys.path.insert(0,str(source))
        from backend import main as app_main
        asyncio.run(fixture(app_main,root))
    print("SYNTHETIC_133_ASGI_SESSION_ROTATION_REJECTED_OLD_COOKIES_WITHOUT_DB_DELETION")
    print("OLD_SIGNING_KEY_ROLLBACK_REVALIDATES_STOLEN_COOKIE; DO_NOT_RESTORE_OLD_KEY")
    print("NO_SOCKET_OR_DEPLOYMENT; NOT_NGINX_TEST")

if __name__=="__main__":
    try:main()
    except Exception:raise SystemExit("Synthetic session recovery check refused") from None
