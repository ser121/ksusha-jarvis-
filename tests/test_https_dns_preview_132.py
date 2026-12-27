"""Source-only checks; no Docker, VPS, TCP listener or real credentials."""
import asyncio
import io
import copy
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import ssl
import shutil
import socket
from urllib.request import Request
from unittest.mock import Mock
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]/"deploy"/"https-dns-preview-132"


def module(name,filename):
    spec=importlib.util.spec_from_file_location(name,HERE/filename)
    out=importlib.util.module_from_spec(spec);spec.loader.exec_module(out);return out


launch=module("launch","K01-https-dns-132-launch.py")
relay=module("relay","K01-https-dns-132-relay.py")


class SourceChecks(unittest.TestCase):
    def test_exact_frozen_132_image_and_source_hashes(self):
        import hashlib
        self.assertEqual(launch.IMAGE,'k01:candidate-66143659eed9b3fa1e11e3f92941efc23bee8382')
        self.assertEqual(launch.IMAGE_IDS,{'sha256:53398a04344ef5a3ab6d123a4a909646f9c90f31b4e12dd86ae5a53e18db582e','sha256:b3088413bcb32e534f45c5ba8f19d9616e8a927960b9f36dbf43e794f911039b'})
        self.assertIn('image: '+launch.IMAGE,(HERE/launch.YAML).read_text())
        for name,digest in launch.EXPECTED.items():self.assertEqual(hashlib.sha256((HERE/name).read_bytes()).hexdigest(),digest)
        self.assertNotIn('d6155a6b5603b932171c1d7fa42fb2d6cf3ae088',launch.IMAGE)

    def test_explicit_approval_missing_tls_and_no_input_echo(self):
        for args in ([],["--approved-https-stage"],["--secret=SYNTHETIC-NOT-PRINTED"]):
            result=subprocess.run([sys.executable,str(HERE/"K01-https-dns-132-launch.py"),*args],
                                  capture_output=True,timeout=5)
            self.assertEqual((result.returncode,result.stdout),(2,b""))
            self.assertNotIn(b"SYNTHETIC-NOT-PRINTED",result.stderr)
            self.assertIn(b"HTTPS_PREVIEW_REFUSED",result.stderr)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in launch.EXPECTED:
                target=root/name;target.write_bytes((HERE/name).read_bytes());target.chmod(0o600)
            with patch.object(launch,"__file__",str(root/"K01-https-dns-132-launch.py")), \
                 patch.object(launch,"call",side_effect=AssertionError("unexpected command")):
                with self.assertRaisesRegex(launch.Refused,"TLS_EXISTING_TRUSTED_FQDN_CERT_REQUIRED"):
                    launch.preflight(root,"preview.synthetic.net")
            self.assertFalse((root/"preview.env").exists())


    def test_strict_name_and_exact_san(self):
        for value in ("localhost","preview.localhost.net","https://preview.synthetic.net",
                      "127.0.0.1","::1","*.synthetic.net","preview.synthetic.net:18132",
                      "preview.synthetic.net.","preview/synthetic.net","preview..net",
                      "preview.synthetic.local","preview.synthetic.test","preview.synthetic.123",
                      "Preview.synthetic.net","preview.synthetic.é","preview.xn--foo.net",
                      "-preview.synthetic.net","preview-.synthetic.net","x"*64+".synthetic.net",
                      "preview.synthetic.net\n","preview.synthetic.net@elsewhere.net"):
            with self.assertRaises(launch.Refused):launch.validated_fqdn(value)
        name="preview.synthetic.net"
        self.assertEqual(launch.validated_fqdn(name),name)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);openssl=shutil.which("openssl")
            self.assertIsNotNone(openssl)
            for i,(sans,ok) in enumerate(((f"DNS:{name}",True),("DNS:*.synthetic.net",False),
                                          ("DNS:other.synthetic.net",False),(f"DNS:{name},DNS:other.synthetic.net",False),
                                          (f"DNS:{name},IP:127.0.0.1",False),("IP:127.0.0.1",False))):
                cert=root/f"cert{i}.pem";key=root/f"key{i}.pem"
                subprocess.run([openssl,"req","-new","-x509","-newkey","rsa:2048","-nodes","-days","1",
                    "-subj",f"/CN={name}","-addext",f"subjectAltName={sans}","-keyout",str(key),
                    "-out",str(cert)],capture_output=True,check=True,timeout=10)
                if ok:
                    launch.require_exact_san(openssl,cert,name)
                    # A correct exact SAN alone does not grant default platform trust.
                    with self.assertRaises(launch.Refused):
                        launch.call([openssl,"verify","-purpose","sslserver","-verify_hostname",name,
                                     "-untrusted",str(cert),str(cert)])
                else:
                    with self.assertRaises(launch.Refused):launch.require_exact_san(openssl,cert,name)

    def test_loopback_socket_and_hostname_strict_trust(self):
        name="preview.synthetic.net";ctx=ssl.create_default_context()
        raw=Mock();wrapped=Mock()
        wrapped.getpeercert.return_value={"subjectAltName":(("DNS",name),)}
        with patch.object(launch.socket,"socket",return_value=raw) as factory, \
             patch.object(launch.socket,"getaddrinfo",side_effect=AssertionError("DNS prohibited")), \
             patch.object(ctx,"wrap_socket",return_value=wrapped) as wrap:
            conn=launch.LoopbackHTTPSConnection(f"{name}:{launch.PORT}",context=ctx,timeout=4)
            conn.connect()
            factory.assert_called_once_with(socket.AF_INET,socket.SOCK_STREAM)
            raw.connect.assert_called_once_with(("127.0.0.1",launch.PORT))
            wrap.assert_called_once_with(raw,server_hostname=name)
            self.assertIs(conn.sock,wrapped)
        for sans in ((("DNS","*.synthetic.net"),),(("DNS",name),("DNS","other.synthetic.net")),()):
            wrapped.getpeercert.return_value={"subjectAltName":sans}
            with patch.object(launch.socket,"socket",return_value=raw), \
                 patch.object(ctx,"wrap_socket",return_value=wrapped):
                with self.assertRaisesRegex(launch.Refused,"TLS_EXACT_PEER_SAN_REQUIRED"):
                    launch.LoopbackHTTPSConnection(f"{name}:{launch.PORT}",context=ctx,timeout=4).connect()
        ctx.check_hostname=False
        with patch.object(launch.socket,"socket",return_value=raw), \
             patch.object(ctx,"wrap_socket",side_effect=AssertionError("unsafe trust")):
            with self.assertRaisesRegex(launch.Refused,"TLS_TRUST_REQUIRED"):
                launch.LoopbackHTTPSConnection(f"{name}:{launch.PORT}",context=ctx,timeout=4).connect()

    def test_http_origin_and_host_preserved_no_redirect(self):
        name="preview.synthetic.net";origin=f"{name}:{launch.PORT}"
        handler=launch.LoopbackHTTPSHandler(name,ssl.create_default_context())
        request=Request(f"https://{origin}/health")
        with patch.object(handler,"do_open",return_value=42) as send:
            self.assertEqual(handler.https_open(request),42)
            self.assertIs(send.call_args.args[0],launch.LoopbackHTTPSConnection)
            self.assertEqual(send.call_args.args[1].host,origin)
        for url,headers in ((f"https://other.synthetic.net:{launch.PORT}/health",{}),
                            (f"https://{origin}/health",{"Host":"other.synthetic.net"}),
                            (f"https://{name}:9999/health",{})):
            with self.assertRaises(launch.Refused):handler.https_open(Request(url,headers=headers))
        self.assertIsNone(launch.NoRedirect().redirect_request(None,None,None,None,None,None))

    def test_actual_urllib_request_bytes_forced_local_socket(self):
        name="preview.synthetic.net";origin=f"{name}:{launch.PORT}"
        raw=Mock();peer=Mock()
        peer.getpeercert.return_value={"subjectAltName":(("DNS",name),)}
        peer.makefile.return_value=io.BytesIO(
            b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
        ctx=ssl.create_default_context()
        with patch.object(launch.ssl,"create_default_context",return_value=ctx), \
             patch.object(launch.socket,"socket",return_value=raw), \
             patch.object(launch.socket,"getaddrinfo",side_effect=AssertionError("DNS prohibited")), \
             patch.object(ctx,"wrap_socket",return_value=peer) as wrap:
            with launch.local_opener(name).open(
                Request(f"https://{origin}/health"),timeout=4) as response:
                self.assertEqual((response.status,response.read()),(200,b"{}"))
        wire=b"".join(call.args[0] for call in peer.sendall.call_args_list)
        self.assertIn(f"Host: {origin}\r\n".encode(),wire)
        self.assertIn(b"GET /health HTTP/1.1\r\n",wire)
        raw.connect.assert_called_once_with(("127.0.0.1",launch.PORT))
        wrap.assert_called_once_with(raw,server_hostname=name)

    def test_all_owner_approvals_required_before_any_preflight(self):
        for args in (["--fqdn","preview.synthetic.net","--approved-https-stage","--iphone-existing-trust-confirmed"],
                     ["--fqdn","preview.synthetic.net","--approved-https-stage","--owner-dns-control-confirmed",
                      "--iphone-existing-trust-confirmed"],
                     ["--fqdn","preview.synthetic.net","--preflight-only","--iphone-dns-loopback-confirmed"],
                     ["--fqdn","https://SYNTHETIC-NOT-PRINTED","--preflight-only"]):
            result=subprocess.run([sys.executable,str(HERE/"K01-https-dns-132-launch.py"),*args],
                                  capture_output=True,timeout=5)
            self.assertEqual((result.returncode,result.stdout),(2,b""))
            self.assertNotIn(b"SYNTHETIC-NOT-PRINTED",result.stderr)
            self.assertNotIn(b"PREVIEW_KIT_MISSING",result.stderr)

    def test_exact_isolated_config_and_fail_closed_mutations(self):
        root=Path("/private/k01-https-dns-preview-132-20261227")
        credentials={"K01_HTTPS_PASSWORD":"SYNTHETIC-password-only","K01_HTTPS_SESSION_SECRET":"SYNTHETIC-session-secret-only-123456"}
        host={"NetworkMode":"none","PortBindings":None,"PublishAllPorts":False,"Memory":536870912,
              "MemorySwap":536870912,"NanoCpus":750000000,"PidsLimit":64,"ReadonlyRootfs":True,
              "Privileged":False,"RestartPolicy":{"Name":"no"},"CapDrop":["ALL"],"SecurityOpt":["no-new-privileges"]}
        mounts=[{"Destination":"/data","Type":"volume","Name":launch.VOLUME,"RW":True},
                *[{"Destination":"/tls/"+name,"Type":"bind","Source":str(root/"tls"/name),"RW":False}
                  for name in ("fullchain.pem","key.pem")]]
        env={**dict.fromkeys(launch.EMPTY,""),**dict.fromkeys(launch.FALSE_FLAGS,"false"),
             "AI_PROVIDER":"openai_compatible","VOICE_PROVIDER":"disabled","AGENT_PLAN_RUNTIME_MODE":"disabled",
             "MEMORY_DB_PATH":"/data/k01.sqlite3","AGENT_DB_PATH":"/data/agent.sqlite3",
             "SESSION_DB_PATH":"/data/sessions.sqlite3","MEMORY_LEGACY_JSON_PATH":"/data/data.json",
             "K01_LOGIN_PASSWORD":credentials["K01_HTTPS_PASSWORD"],"APP_SESSION_SECRET":credentials["K01_HTTPS_SESSION_SECRET"]}
        config={"User":"10001","Cmd":list(launch.COMMAND),"Labels":{"com.docker.compose.project":launch.PROJECT,
              "com.docker.compose.service":"preview"},"Env":[k+"="+v for k,v in env.items()]}
        image=next(iter(launch.IMAGE_IDS))
        self.assertIn("{{.CPUCfsQuota}}",(HERE/"K01-https-dns-132-launch.py").read_text())
        self.assertNotIn("{{.CpuCfsQuota}}",(HERE/"K01-https-dns-132-launch.py").read_text())
        launch.verify_container(host,mounts,config,credentials,root,image)
        for mutate in (lambda h,m,c:h.update(NetworkMode="bridge"),
                       lambda h,m,c:h.update(PortBindings={"8443/tcp":[{"HostIp":"0.0.0.0","HostPort":"8443"}]}),
                       lambda h,m,c:h.update(RestartPolicy={"Name":"always"}),
                       lambda h,m,c:h.update(Privileged=True),
                       lambda h,m,c:m[0].update(Name="production"),
                       lambda h,m,c:m[1].update(RW=True),
                       lambda h,m,c:m.append({"Destination":"/host","Type":"bind","Source":"/","RW":True}),
                       lambda h,m,c:c.update(User="0"),
                       lambda h,m,c:c.update(Cmd=["uvicorn"]),
                       lambda h,m,c:c["Env"].append("AI_OPENAI_ALLOW_REMOTE=true")):
            h,m,c=copy.deepcopy((host,mounts,config));mutate(h,m,c)
            with self.assertRaises(launch.Refused) as failure:
                launch.verify_container(h,m,c,credentials,root,image)
            self.assertNotIn("SYNTHETIC",str(failure.exception))

    def test_lifecycle_always_stops_relay_then_only_selected_container(self):
        stopped=[]
        with launch.lifecycle(lambda:stopped.append("exact-container"),lambda:stopped.append("relay")):
            stopped.append("ready")
        self.assertEqual(stopped,["ready","relay","exact-container"])
        stopped.clear()
        with self.assertRaisesRegex(RuntimeError,"synthetic"):
            with launch.lifecycle(lambda:stopped.append("exact-container"),lambda:stopped.append("relay")):
                raise RuntimeError("synthetic")
        self.assertEqual(stopped,["relay","exact-container"])
        # The command's independent hard deadline uses GNU timeout.
        result=subprocess.run(["timeout","--signal=TERM","--kill-after=1s","1s",sys.executable,
                               "-c","import time;time.sleep(20)"],capture_output=True,timeout=4)
        self.assertEqual(result.returncode,124)


class RelayChecks(unittest.IsolatedAsyncioTestCase):
    async def test_byte_pump_and_cap(self):
        class Writer:
            def __init__(self):self.data=[]
            def write(self,data):self.data.append(data)
            async def drain(self):pass
        reader=asyncio.StreamReader();reader.feed_data(b"synthetic TLS bytes");reader.feed_eof()
        writer=Writer()
        self.assertEqual(await relay.pump(reader,writer,limit=64),19)
        self.assertEqual(b"".join(writer.data),b"synthetic TLS bytes")
        reader=asyncio.StreamReader();reader.feed_data(b"12345");reader.feed_eof()
        with self.assertRaisesRegex(relay.Refused,"CONNECTION_BYTE_BOUND"):
            await relay.pump(reader,Writer(),limit=4)
        reader=asyncio.StreamReader()
        with self.assertRaises(asyncio.TimeoutError):
            await relay.pump(reader,Writer(),idle=.01)

    def test_generic_socket_paths_refused(self):
        for path in ("/var/run","/tmp","relative","/tmp/volumes/another-project/_data"):
            with self.assertRaises(relay.Refused):relay.validated_socket(path)




class RealLoopbackTLS(unittest.TestCase):
    def test_actual_backend_tls_fqdn_no_dns_cookie_and_logout(self):
        """Synthetic CA trusted by this test context only, no VPS or DNS."""
        import time
        from test_http_integration import env_for,PASSWORD
        from urllib.error import URLError
        repo=Path(__file__).resolve().parents[1]
        if shutil.which('openssl') is None:self.skipTest('OpenSSL unavailable')
        name='preview.synthetic.net'
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            def cmd(*args):
                subprocess.run(args,cwd=root,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=15)
            cmd('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=K01 disposable test CA','-keyout','ca.key','-out','ca.pem','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign')
            cmd('openssl','req','-new','-newkey','rsa:2048','-nodes','-subj','/CN=K01 disposable leaf','-keyout','leaf.key','-out','leaf.csr')
            (root/'ext').write_text(f'subjectAltName=DNS:{name}\nextendedKeyUsage=serverAuth\nbasicConstraints=critical,CA:FALSE\n')
            cmd('openssl','x509','-req','-in','leaf.csr','-CA','ca.pem','-CAkey','ca.key','-CAcreateserial','-days','1','-extfile','ext','-out','leaf.pem')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            store=root/'synthetic';store.mkdir()
            env=env_for(store,APP_API_TOKEN='',AI_PROVIDER='openai_compatible',AI_API_KEY='',AI_BASE_URL='',AI_MODEL='',VOICE_PROVIDER='disabled')
            child=subprocess.Popen([sys.executable,'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',str(port),'--ssl-keyfile',str(root/'leaf.key'),'--ssl-certfile',str(root/'leaf.pem'),'--no-access-log'],cwd=repo,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            trusted=ssl.create_default_context(cafile=str(root/'ca.pem'))
            default=ssl.create_default_context()
            try:
                with patch.object(launch,'PORT',port),patch.object(socket,'getaddrinfo',side_effect=AssertionError('No DNS allowed')):
                    with patch.object(launch.ssl,'create_default_context',return_value=trusted):
                        for _ in range(60):
                            self.assertIsNone(child.poll())
                            try:launch.tls_health(name);break
                            except (OSError,URLError):time.sleep(.1)
                        else:self.fail('Synthetic TLS health never ready')
                        launch.tls_smoke(PASSWORD,name) # actual cookie-jar auth, voice disabled, logout, 401
                        with self.assertRaises((URLError,ssl.SSLError)):launch.tls_health('wrong.synthetic.net')
                    # No insecure fallback: the normal platform trust rejects the test CA.
                    with patch.object(launch.ssl,'create_default_context',return_value=default):
                        with self.assertRaises((URLError,ssl.SSLError)):launch.tls_health(name)
            finally:
                if child.poll() is None:child.terminate()
                try:child.wait(timeout=10)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)

if __name__=="__main__":unittest.main()
