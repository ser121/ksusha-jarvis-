"""Only run inside the separately approved network-none synthetic stage."""
import json, os, sys
from pathlib import Path
from http.cookies import SimpleCookie
from urllib.request import build_opener, ProxyHandler, Request, HTTPRedirectHandler
from urllib.error import HTTPError

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

opener = build_opener(ProxyHandler({}), NoRedirect())
def send(path, expected, method="GET", body=None, cookie=None):
    headers = {"Accept":"application/json"}
    if cookie:
        headers["Cookie"] = cookie
    content = None
    if body is not None:
        content = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = Request("http://127.0.0.1:8000"+path, headers=headers, data=content, method=method)
    try:
        res = opener.open(req, timeout=5)
    except HTTPError as exc:
        res = exc
    with res:
        assert res.status == expected, f"{path}: unexpected status {res.status}"
        return res.headers, res.read(1048576)

def main():
    phase = os.environ.get("K01_SMOKE_PHASE")
    assert phase in {"before","after"}
    _, b = send("/health", 200)
    h = json.loads(b)
    assert h["status"] == "healthy" and h["ai_configured"] is False
    for asset in ("index.html","styles.css","app.js"):
        _,page=send("/app/" if asset=="index.html" else "/app/"+asset,200)
        assert page==Path("app",asset).read_bytes()
    headers,_ = send("/memory", 401)
    assert headers.get("Cache-Control") == "no-store"
    send("/agent/tasks",401)
    headers, b = send("/auth/session",200,"POST",{"password":os.environ["K01_LOGIN_PASSWORD"]})
    assert json.loads(b)["status"]=="authenticated"
    c=SimpleCookie(headers["Set-Cookie"])
    assert len(c)==1
    m=next(iter(c.values()))
    assert m["secure"] and m["httponly"] and m["samesite"].lower()=="strict"
    cookie=m.key+"="+m.value
    send("/chat",503,"POST",{"message":"Synthetic offline check","history":[]},cookie)
    if phase=="before":
        _,b=send("/memory",200,"POST",{"key":"stage-131-check","value":"synthetic-only"},cookie)
        assert json.loads(b)["status"]=="saved"
    _,b=send("/memory/stage-131-check",200,cookie=cookie)
    assert json.loads(b)=={"key":"stage-131-check","value":"synthetic-only"}
    if phase=="before":
        _,b=send("/agent/tasks",200,"POST",{"tool":"clock.now","arguments":{}},cookie)
        assert json.loads(b)["status"]=="queued"
        _,b=send("/agent/tasks/run-one",200,"POST",cookie=cookie)
        assert json.loads(b)["status"]=="succeeded"
    _,b=send("/agent/tasks",200,cookie=cookie)
    assert any(t["tool"]=="clock.now" and t["status"]=="succeeded" for t in json.loads(b))
    send("/auth/session",200,"DELETE",cookie=cookie)
    send("/auth/session",401,cookie=cookie)
    print("STAGE_131_SMOKE_OK",phase)

if __name__=="__main__":
    try:
        main()
    except Exception:
        print("STAGE_131_SMOKE_FAILED; stop only the isolated stage",file=sys.stderr)
        sys.exit(1)
