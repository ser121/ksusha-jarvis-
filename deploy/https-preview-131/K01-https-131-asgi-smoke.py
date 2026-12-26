"""Actual #131 ASGI auth + offline certificate verification, no listening socket."""
import argparse
import asyncio
from email.message import Message
from http.cookiejar import CookieJar
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
from urllib.request import Request

COMMIT="d6155a6b5603b932171c1d7fa42fb2d6cf3ae088"
PASSWORD="synthetic-preview-only-password"
SESSION="synthetic-preview-only-session-secret-123456789"


def require(condition):
    if not condition:raise RuntimeError("Synthetic ASGI check failed")


def cert_check(root):
    def openssl(*args,expected=True):
        result=subprocess.run(["openssl",*args],cwd=root,stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
        require((result.returncode==0)==expected)
    openssl("req","-x509","-newkey","rsa:2048","-nodes","-keyout","ca.key","-out","ca.pem",
            "-days","1","-subj","/CN=K01 disposable test CA","-addext","basicConstraints=critical,CA:TRUE")
    openssl("req","-new","-newkey","rsa:2048","-nodes","-keyout","leaf.key","-out","leaf.csr",
            "-subj","/CN=K01 disposable leaf")
    (root/"ext.txt").write_text("subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth\nbasicConstraints=critical,CA:FALSE\n")
    openssl("x509","-req","-in","leaf.csr","-CA","ca.pem","-CAkey","ca.key","-CAcreateserial",
            "-days","1","-out","leaf.pem","-extfile","ext.txt")
    openssl("verify","-CAfile","ca.pem","-purpose","sslserver","-verify_ip","127.0.0.1","leaf.pem")
    openssl("verify","-CAfile","ca.pem","-purpose","sslserver","-verify_hostname","localhost","leaf.pem",expected=False)
    openssl("verify","-purpose","sslserver","-verify_ip","127.0.0.1","leaf.pem",expected=False)
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(root/"leaf.pem"),str(root/"leaf.key"),password=lambda:"")


async def auth_check(app):
    jar=CookieJar();base="127.0.0.1:18132"
    async def send(path,expected,method="GET",body=None,scheme="https"):
        target=Request(scheme+"://"+base+path)
        jar.add_cookie_header(target)
        cookie=target.get_header("Cookie")
        headers=[(b"host",base.encode()),(b"accept",b"application/json")]
        raw=b"" if body is None else json.dumps(body).encode()
        if raw:headers.extend([(b"content-type",b"application/json"),(b"content-length",str(len(raw)).encode())])
        if cookie:headers.append((b"cookie",cookie.encode()))
        scope={"type":"http","asgi":{"version":"3.0","spec_version":"2.4"},"http_version":"1.1",
               "scheme":scheme,"method":method,"path":path,"raw_path":path.encode(),"query_string":b"",
               "root_path":"","headers":headers,"client":("127.0.0.1",12345),"server":("127.0.0.1",18132)}
        messages=[];sent=False
        async def receive():
            nonlocal sent
            if not sent:sent=True;return {"type":"http.request","body":raw,"more_body":False}
            await asyncio.Event().wait()
        async def collect(message):messages.append(message)
        await asyncio.wait_for(app(scope,receive,collect),5)
        start=next(m for m in messages if m["type"]=="http.response.start")
        require(start["status"]==expected)
        result=Message()
        for key,value in start["headers"]:result.add_header(key.decode(),value.decode())
        class Response:
            def info(self):return result
        jar.extract_cookies(Response(),target)
        payload=b"".join(m.get("body",b"") for m in messages if m["type"]=="http.response.body")
        return result,payload,cookie
    _,raw,_=await send("/health",200);health=json.loads(raw)
    require(health.get("status")=="healthy" and health.get("ai_configured") is False)
    headers,_,_=await send("/memory",401);require(headers.get("Cache-Control")=="no-store")
    headers,raw,_=await send("/auth/session",200,"POST",{"password":PASSWORD})
    require(json.loads(raw).get("status")=="authenticated")
    cookie=SimpleCookie(headers.get("Set-Cookie",""));require(len(cookie)==1)
    morsel=next(iter(cookie.values()))
    require(morsel["secure"] and morsel["httponly"] and morsel["samesite"].lower()=="strict")
    require(len(list(jar))==1 and next(iter(jar)).secure)
    _,_,sent=await send("/auth/session",200);require(sent is not None)
    # This standards-based Python cookie client does not send Secure over
    # HTTP; it is not evidence that Safari behaves identically on loopback.
    _,_,sent=await send("/auth/session",401,scheme="http");require(sent is None)
    _,raw,_=await send("/voice/capabilities",200);caps=json.loads(raw)
    require(all(caps.get(flag) is False for flag in ("transcription","synthesis","speaker_verification","continuous_listening")))
    await send("/auth/session",200,"DELETE");await send("/auth/session",401)


def main():
    parser=argparse.ArgumentParser(allow_abbrev=False);parser.add_argument("--synthetic-only",action="store_true")
    parser.add_argument("--source",required=True);args=parser.parse_args();require(args.synthetic_only)
    source=Path(args.source).resolve()
    env={"PATH":os.defpath,"HOME":str(source),"LANG":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"}
    commit=subprocess.run(["git","-C",str(source),"rev-parse","HEAD"],env=env,capture_output=True,check=True)
    require(commit.stdout.decode().strip()==COMMIT)
    with tempfile.TemporaryDirectory(prefix="k01-asgi-synthetic-") as directory:
        root=Path(directory)
        os.environ.clear();os.environ.update({**env,"HOME":str(root),"TMPDIR":str(root),
            "MEMORY_DB_PATH":str(root/"memory.db"),"MEMORY_LEGACY_JSON_PATH":str(root/"legacy.json"),
            "AGENT_DB_PATH":str(root/"agent.db"),"SESSION_DB_PATH":str(root/"sessions.db"),
            "K01_LOGIN_PASSWORD":PASSWORD,"APP_SESSION_SECRET":SESSION,"APP_API_TOKEN":"",
            "AI_PROVIDER":"openai_compatible","AI_API_KEY":"","AI_BASE_URL":"","AI_MODEL":"",
            "AI_OPENAI_ALLOW_REMOTE":"false","AI_OPENAI_ALLOW_PAYG":"false","AI_OPENAI_FORWARD_MEMORY":"false",
            "VOICE_PROVIDER":"disabled","AGENT_PLAN_RUNTIME_MODE":"disabled","AI_REMOTE_DURABLE_BUDGET_PATH":""})
        cert_check(root)
        sys.path.insert(0,str(source))
        from backend.main import app
        asyncio.run(auth_check(app))
    print("K01_131_ACTUAL_ASGI_SECURE_COOKIE_AUTH_LOGOUT_VOICE_DISABLED_OK")
    print("OFFLINE_CERT_CHAIN_SAN_CHECK_OK; WRONG_NAME_AND_UNTRUSTED_CA_REFUSED; NO_LISTENER; SYNTHETIC_ONLY")


if __name__=="__main__":
    try:main()
    except Exception:raise SystemExit("Synthetic ASGI check refused") from None
