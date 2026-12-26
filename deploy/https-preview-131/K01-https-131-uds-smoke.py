"""Actual #131 trusted TLS over local Unix socket; disposable test cert only."""
import argparse
import http.client
import importlib.util
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
from unittest.mock import patch

COMMIT="d6155a6b5603b932171c1d7fa42fb2d6cf3ae088"
PASSWORD="synthetic-preview-only-password"
SESSION="synthetic-preview-only-session-secret-123456789"


def require(condition):
    if not condition:raise RuntimeError("Synthetic UDS TLS test failed")


def main():
    parser=argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--synthetic-only",action="store_true")
    parser.add_argument("--source",required=True)
    args=parser.parse_args()
    require(args.synthetic_only)
    source=Path(args.source).resolve()
    env={"PATH":os.defpath,"HOME":str(source),"LANG":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"}
    commit=subprocess.run(["git","-C",str(source),"rev-parse","HEAD"],env=env,capture_output=True,check=True)
    require(commit.stdout.decode().strip()==COMMIT)
    spec=importlib.util.spec_from_file_location("launch",Path(__file__).with_name("K01-https-131-launch.py"))
    launch=importlib.util.module_from_spec(spec);spec.loader.exec_module(launch)
    with tempfile.TemporaryDirectory(prefix="k01-uds-tls-synthetic-") as directory:
        root=Path(directory)
        def openssl(*argv):
            subprocess.run(["openssl",*argv],cwd=root,env=env,stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=10)
        # Disposable fixture CA is trusted only by the explicit test SSL
        # context. It is not installed in host/iPhone trust, sold or reused.
        openssl("req","-x509","-newkey","rsa:2048","-nodes","-keyout","ca.key","-out","ca.pem",
                "-days","1","-subj","/CN=K01 disposable test CA","-addext","basicConstraints=critical,CA:TRUE")
        openssl("req","-new","-newkey","rsa:2048","-nodes","-keyout","leaf.key","-out","leaf.csr",
                "-subj","/CN=K01 disposable leaf")
        (root/"ext.txt").write_text("subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth\nbasicConstraints=critical,CA:FALSE\n")
        openssl("x509","-req","-in","leaf.csr","-CA","ca.pem","-CAkey","ca.key","-CAcreateserial",
                "-days","1","-out","leaf.pem","-extfile","ext.txt")
        (root/"fullchain.pem").write_bytes((root/"leaf.pem").read_bytes()+(root/"ca.pem").read_bytes())
        sock=root/"app.sock"
        child_env={**env,"HOME":str(root),"TMPDIR":str(root),"MEMORY_DB_PATH":str(root/"memory.db"),
                   "MEMORY_LEGACY_JSON_PATH":str(root/"legacy.json"),"AGENT_DB_PATH":str(root/"agent.db"),
                   "SESSION_DB_PATH":str(root/"sessions.db"),"K01_LOGIN_PASSWORD":PASSWORD,
                   "APP_SESSION_SECRET":SESSION,"APP_API_TOKEN":"","AI_PROVIDER":"openai_compatible",
                   "AI_API_KEY":"","AI_BASE_URL":"","AI_MODEL":"","AI_OPENAI_ALLOW_REMOTE":"false",
                   "AI_OPENAI_ALLOW_PAYG":"false","AI_OPENAI_FORWARD_MEMORY":"false","VOICE_PROVIDER":"disabled",
                   "AGENT_PLAN_RUNTIME_MODE":"disabled","AI_REMOTE_DURABLE_BUDGET_PATH":""}
        child=subprocess.Popen([sys.executable,"-m","uvicorn","backend.main:app","--uds",str(sock),
                                "--ssl-certfile",str(root/"fullchain.pem"),"--ssl-keyfile",str(root/"leaf.key"),
                                "--no-access-log"],cwd=source,env=child_env,stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
        try:
            deadline=time.monotonic()+15
            while not sock.exists() and child.poll() is None and time.monotonic()<deadline:time.sleep(.03)
            require(sock.exists() and child.poll() is None)
            trusted=ssl.create_default_context(cafile=str(root/"ca.pem"))
            # A normal system-trust context must reject this disposable CA.
            # Wrong hostname/IP also fails even with the synthetic CA.
            for context,name in ((ssl.create_default_context(),"127.0.0.1"),(trusted,"localhost")):
                raw=socket.socket(socket.AF_UNIX);raw.settimeout(4)
                try:
                    raw.connect(str(sock))
                    try:
                        with context.wrap_socket(raw,server_hostname=name):raise RuntimeError("Unexpected trust")
                    except ssl.SSLCertVerificationError:pass
                finally:raw.close()

            requests=[]
            class UnixConnection(http.client.HTTPSConnection):
                def connect(self):
                    raw=socket.socket(socket.AF_UNIX);raw.settimeout(self.timeout)
                    try:
                        raw.connect(str(sock))
                        self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
                    except BaseException:raw.close();raise
            class UnixHandler(urllib.request.HTTPSHandler):
                def https_open(self,request):
                    requests.append((request.get_method(),request.selector))
                    return self.do_open(UnixConnection,request,context=trusted)
            real_opener=urllib.request.build_opener
            def fixture_opener(*handlers):
                return real_opener(*(UnixHandler(context=trusted) if isinstance(h,urllib.request.HTTPSHandler) else h
                                     for h in handlers))
            # The launcher's exact health/auth/logout contract now runs
            # against real candidate code through TLS over AF_UNIX only.
            with patch.object(launch,"build_opener",side_effect=fixture_opener):
                launch.tls_health();launch.tls_smoke(PASSWORD)
            require(requests.count(("POST","/auth/session"))==1)
            require(("GET","/voice/capabilities") in requests and
                    requests.index(("GET","/voice/capabilities"))<requests.index(("DELETE","/auth/session")))
            require(requests[-1]==("GET","/auth/session"))
            print("K01_131_ACTUAL_TLS_UDS_SECURE_COOKIE_AUTH_LOGOUT_VOICE_DISABLED_OK")
            print("UNTRUSTED_CA_AND_WRONG_NAME_REFUSED; NO_TCP_LISTENER; SYNTHETIC_ONLY")
        finally:
            if child.poll() is None:child.terminate()
            try:child.wait(timeout=8)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)


if __name__=="__main__":
    try:main()
    except Exception:raise SystemExit("Synthetic UDS TLS smoke refused") from None
