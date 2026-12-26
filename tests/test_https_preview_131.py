"""Source-only checks; no Docker, VPS, TCP listener or real credentials."""
import asyncio
import copy
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]/"deploy"/"https-preview-131"


def module(name,filename):
    spec=importlib.util.spec_from_file_location(name,HERE/filename)
    out=importlib.util.module_from_spec(spec);spec.loader.exec_module(out);return out


launch=module("launch","K01-https-131-launch.py")
relay=module("relay","K01-https-131-relay.py")


class SourceChecks(unittest.TestCase):
    def test_explicit_approval_missing_tls_and_no_input_echo(self):
        for args in ([],["--approved-https-stage"],["--secret=SYNTHETIC-NOT-PRINTED"]):
            result=subprocess.run([sys.executable,str(HERE/"K01-https-131-launch.py"),*args],
                                  capture_output=True,timeout=5)
            self.assertEqual((result.returncode,result.stdout),(2,b""))
            self.assertNotIn(b"SYNTHETIC-NOT-PRINTED",result.stderr)
            self.assertIn(b"HTTPS_PREVIEW_REFUSED",result.stderr)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in launch.EXPECTED:
                target=root/name;target.write_bytes((HERE/name).read_bytes());target.chmod(0o600)
            with patch.object(launch,"__file__",str(root/"K01-https-131-launch.py")), \
                 patch.object(launch,"call",side_effect=AssertionError("unexpected command")):
                with self.assertRaisesRegex(launch.Refused,"TLS_EXISTING_TRUSTED_LOOPBACK_CERT_REQUIRED"):
                    launch.preflight(root)
            self.assertFalse((root/"preview.env").exists())

    def test_production_fingerprint_template_handles_absent_health(self):
        source=(HERE/"K01-https-131-launch.py").read_text()
        self.assertIn('{{$health := index .State "Health"}}{{if ne $health nil}}{{$health.Status}}{{else}}none{{end}}',source)
        self.assertNotIn('{{if .State.Health}}',source)
        self.assertIn('out("container","inspect","--format",PRODUCTION_FINGERPRINT,*names)',source)

    def test_exact_isolated_config_and_fail_closed_mutations(self):
        root=Path("/private/k01-https-preview-131-20261226")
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
        self.assertIn("{{.CPUCfsQuota}}",(HERE/"K01-https-131-launch.py").read_text())
        self.assertNotIn("{{.CpuCfsQuota}}",(HERE/"K01-https-131-launch.py").read_text())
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


if __name__=="__main__":unittest.main()
