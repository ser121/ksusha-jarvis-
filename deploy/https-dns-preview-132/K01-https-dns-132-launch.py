"""Source-only, separately approved bounded #132 HTTPS preview on an existing VPS."""
import argparse
from contextlib import contextmanager
import hashlib
import http.client
import ipaddress
import socket
from http.cookiejar import CookieJar
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import shutil
import signal
import ssl
import stat
import subprocess
import sys
import time
from urllib.error import HTTPError,URLError
from urllib.request import build_opener,ProxyHandler,HTTPSHandler,HTTPCookieProcessor,HTTPRedirectHandler,Request

PROJECT="k01-https-dns-preview-132-20261227"
STAGE_PROJECTS=("k01-https-dns-preview-131-20261227","k01-https-preview-131-20261226","k01-stage-131-20261226","k01-stage-131-restore-20261226","k01-stage-131-core-20261226")
IMAGE="k01:candidate-66143659eed9b3fa1e11e3f92941efc23bee8382"
IMAGE_IDS={"sha256:53398a04344ef5a3ab6d123a4a909646f9c90f31b4e12dd86ae5a53e18db582e",
           "sha256:b3088413bcb32e534f45c5ba8f19d9616e8a927960b9f36dbf43e794f911039b"}
YAML="K01-https-dns-132.compose.yml"
RELAY="K01-https-dns-132-relay.py"
EXPECTED={YAML:"30098305c084a10472a726a34fc98ced81452bf8acf1ec0739603c2e67e9df8c",
          RELAY:"4a270ad36568fdd2728a32cc3fc9ef2bdd82b7f24afef06becea6966270e84bc"}
COMMAND=["sh","-c","umask 077; chmod 700 /data && exec timeout --signal=TERM --kill-after=5s 600s uvicorn backend.main:app --uds /data/k01-preview.sock --ssl-certfile /tls/fullchain.pem --ssl-keyfile /tls/key.pem --workers 1 --limit-concurrency 16 --timeout-keep-alive 5 --no-access-log"]
PORT=18132
VOLUME=PROJECT+"_preview_data"

PATH="/usr/bin:/usr/local/bin:/bin"
# Docker CLI templates fail on absent map keys. A container without a
# healthcheck must still contribute its exact identity and running state.
PRODUCTION_FINGERPRINT = '{{.Id}}|{{.Image}}|{{.State.StartedAt}}|{{.RestartCount}}|{{.State.Running}}|{{$health := index .State "Health"}}{{if ne $health nil}}{{$health.Status}}{{else}}none{{end}}'
FALSE_FLAGS=("AI_OPENAI_ALLOW_REMOTE","AI_OPENAI_ALLOW_PAYG","AI_OPENAI_FORWARD_MEMORY",
             "AI_YANDEX_ALLOW_PAYG","AI_YANDEX_FORWARD_MEMORY","VOICE_YANDEX_ALLOW_PAYG","VOICE_YANDEX_ALLOW_STT")
EMPTY=("AI_API_KEY","AI_BASE_URL","AI_MODEL","AI_YANDEX_FOLDER_ID","AI_YANDEX_IAM_TOKEN",
       "VOICE_YANDEX_API_KEY","APP_API_TOKEN","AI_REMOTE_DURABLE_BUDGET_PATH",
       "AGENT_PLAN_RUNTIME_PATH","AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH")


class Refused(ValueError):pass


def require(condition,code):
    if not condition:raise Refused(code)


def private_dir(path,uid):
    info=path.lstat()
    require(path==path.resolve() and stat.S_ISDIR(info.st_mode) and info.st_uid==uid
            and stat.S_IMODE(info.st_mode)==0o700,"PRIVATE_DIRECTORY_REQUIRED")


def regular(path,uid,*,mode=0o600,max_bytes=128*1024):
    info=path.lstat()
    require(path==path.resolve() and stat.S_ISREG(info.st_mode) and info.st_uid==uid
            and stat.S_IMODE(info.st_mode)==mode and info.st_nlink==1 and 0<info.st_size<=max_bytes,
            "PRIVATE_FILE_REQUIRED")
    return info


def read_private(path,uid,max_bytes):
    info=regular(path,uid,max_bytes=max_bytes)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    try:
        current=os.fstat(fd);raw=os.read(fd,max_bytes+1)
        require((current.st_dev,current.st_ino)==(info.st_dev,info.st_ino) and len(raw)==info.st_size,
                "FILE_IDENTITY_CHANGED")
        return raw
    finally:os.close(fd)


def env_file(root):
    raw=read_private(root/"preview.env",os.geteuid(),2048).decode("ascii")
    pairs={}
    for line in raw.splitlines():
        key,sep,value=line.partition("=")
        require(sep and key in ("K01_HTTPS_PASSWORD","K01_HTTPS_SESSION_SECRET") and key not in pairs
                and re.fullmatch(r"[A-Za-z0-9_-]{16,128}",value),"PREVIEW_CREDENTIAL_FORMAT")
        pairs[key]=value
    require(set(pairs)=={"K01_HTTPS_PASSWORD","K01_HTTPS_SESSION_SECRET"}
            and len(pairs["K01_HTTPS_SESSION_SECRET"])>=32
            and pairs["K01_HTTPS_PASSWORD"]!=pairs["K01_HTTPS_SESSION_SECRET"],"PREVIEW_CREDENTIAL_FORMAT")
    return pairs


def safe_env():
    return {"PATH":PATH,"HOME":str(Path.home()),"LANG":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"}


def call(args,*,timeout=20,allow_fail=False,root=None,code="LOCAL_COMMAND_FAILED"):
    run=subprocess.run(args,cwd=root,env=safe_env(),stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    if run.returncode and not allow_fail:raise Refused(code)
    return run


def validated_fqdn(value):
    # Explicit, canonical ASCII DNS name only; no wildcard/URL/IP/IDNA ambiguity.
    require(isinstance(value,str) and 1<=len(value)<=253 and value.isascii(),
            "FQDN_REQUIRED")
    labels=value.split(".")
    require(len(labels)>=3 and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",label)
            and not label.startswith("xn--") for label in labels)
            and re.fullmatch(r"[a-z]{2,63}",labels[-1])
            and labels[-1] not in {"localhost","local","test","example","invalid","onion","internal","arpa"}
            and "localhost" not in labels,"FQDN_REQUIRED")
    # Reject IPv4 spellings even if a future label rule admits one.
    try:ipaddress.ip_address(value)
    except ValueError:return value
    raise Refused("FQDN_REQUIRED")


def require_exact_san(openssl,cert,fqdn):
    fqdn=validated_fqdn(fqdn)
    raw=call([openssl,"x509","-in",str(cert),"-noout","-ext","subjectAltName"],
             code="TLS_SAN_REQUIRED").stdout.decode("ascii")
    # One exact DNS SAN only, not a wildcard, CN fallback or multi-tenant cert.
    lines=raw.splitlines()
    require(len(lines)==2 and lines[0].strip() in
            {"X509v3 Subject Alternative Name:","X509v3 Subject Alternative Name: critical"}
            and lines[1].strip()=="DNS:"+fqdn,"TLS_EXACT_SAN_REQUIRED")


def preflight(root,fqdn):
    fqdn=validated_fqdn(fqdn)
    if not root.is_dir():raise Refused("PREVIEW_KIT_MISSING")
    private_dir(root,os.geteuid())
    require(Path(__file__).resolve().parent==root,"FIXED_DIRECTORY_REQUIRED")
    for name,digest in EXPECTED.items():
        raw=read_private(root/name,os.geteuid(),128*1024)
        require(hashlib.sha256(raw).hexdigest()==digest,"SOURCE_HASH_MISMATCH")
    tls=root/"tls"
    try:
        private_dir(tls,os.geteuid())
        cert=tls/"fullchain.pem";key=tls/"key.pem"
        # Files must already be approved and readable by the fixed nonroot
        # container UID. Never generate, chmod, copy or print either secret.
        regular(cert,10001);regular(key,10001)
        openssl=shutil.which("openssl",path=PATH)
        require(openssl is not None,"TLS_TOOL_UNAVAILABLE")
        call([openssl,"x509","-in",str(cert),"-noout","-checkend","900"],code="TLS_EXPIRY")
        require_exact_san(openssl,cert,fqdn)
        call([openssl,"verify","-purpose","sslserver","-verify_hostname",fqdn,
              "-untrusted",str(cert),str(cert)],code="TLS_FQDN_NOT_TRUSTED")
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cert),str(key),password=lambda:"")
    except (OSError,ValueError,ssl.SSLError,subprocess.TimeoutExpired):
        raise Refused("TLS_EXISTING_TRUSTED_FQDN_CERT_REQUIRED") from None
    return env_file(root)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


class LoopbackHTTPSConnection(http.client.HTTPSConnection):
    """No DNS/proxy; TCP loopback, but TLS verification uses the exact FQDN."""
    def connect(self):
        require(self.port==PORT and self._tunnel_host is None,"TLS_ORIGIN_REFUSED")
        validated_fqdn(self.host)
        # AF_INET socket with literal loopback, never socket.getaddrinfo(FQDN).
        require(self._context.verify_mode==ssl.CERT_REQUIRED and self._context.check_hostname,
                "TLS_TRUST_REQUIRED")
        sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM);tls=None
        try:
            sock.settimeout(self.timeout)
            sock.connect(("127.0.0.1",PORT))
            tls=self._context.wrap_socket(sock,server_hostname=self.host)
            # Platform hostname matching may accept wildcards; this preview
            # requires one dedicated exact DNS SAN in the actual peer too.
            require(tls.getpeercert().get("subjectAltName") == (("DNS",self.host),),
                    "TLS_EXACT_PEER_SAN_REQUIRED")
            self.sock=tls
        except BaseException:
            if tls is not None:tls.close()
            sock.close()
            raise


class LoopbackHTTPSHandler(HTTPSHandler):
    def __init__(self,fqdn,context):
        self.origin=f"{validated_fqdn(fqdn)}:{PORT}"
        super().__init__(context=context)

    def https_open(self,req):
        require(req.host==self.origin and req.type=="https" and
                req.get_header("Host",self.origin)==self.origin,"TLS_ORIGIN_REFUSED")
        return self.do_open(LoopbackHTTPSConnection,req,context=self._context)


def local_opener(fqdn,jar=None):
    handlers=[ProxyHandler({}),LoopbackHTTPSHandler(fqdn,ssl.create_default_context()),NoRedirect()]
    if jar is not None:handlers.append(HTTPCookieProcessor(jar))
    return build_opener(*handlers)


def tls_health(fqdn):
    opener=local_opener(fqdn)
    with opener.open(Request(f"https://{fqdn}:{PORT}/health",headers={"Accept":"application/json"}),timeout=4) as response:
        require(response.status==200,"TLS_HEALTH_FAILED")
        raw=response.read(32769);require(len(raw)<=32768,"TLS_RESPONSE_BOUND")
        health=json.loads(raw)
        require(health.get("status")=="healthy" and health.get("ai_configured") is False,"TLS_HEALTH_FAILED")


def tls_smoke(password,fqdn):
    jar=CookieJar()
    # Do not inherit proxy or custom CA environment. Main removes these
    # variables before construction; default platform trust remains.
    opener=local_opener(fqdn,jar)
    def send(path,expected,method="GET",body=None):
        data=None if body is None else json.dumps(body).encode()
        headers={"Accept":"application/json"}
        if data is not None:headers["Content-Type"]="application/json"
        request=Request(f"https://{fqdn}:{PORT}"+path,method=method,data=data,headers=headers)
        try:response=opener.open(request,timeout=4)
        except HTTPError as exc:response=exc
        with response:
            require(response.status==expected,"TLS_HEALTH_OR_AUTH_FAILED")
            raw=response.read(32769);require(len(raw)<=32768,"TLS_RESPONSE_BOUND")
            return response.headers,raw
    _,raw=send("/health",200);health=json.loads(raw)
    require(health.get("status")=="healthy" and health.get("ai_configured") is False,"TLS_HEALTH_FAILED")
    headers,_=send("/memory",401);require(headers.get("Cache-Control")=="no-store","PRIVATE_ROUTE_FAILED")
    headers,raw=send("/auth/session",200,"POST",{"password":password})
    require(json.loads(raw).get("status")=="authenticated","TLS_AUTH_FAILED")
    cookie=SimpleCookie(headers.get("Set-Cookie",""))
    require(len(cookie)==1 and len(list(jar))==1 and next(iter(jar)).secure,"SECURE_COOKIE_FAILED")
    morsel=next(iter(cookie.values()))
    require(morsel["secure"] and morsel["httponly"] and morsel["samesite"].lower()=="strict","SECURE_COOKIE_FAILED")
    send("/auth/session",200)
    _,raw=send("/voice/capabilities",200);caps=json.loads(raw)
    require(all(caps.get(flag) is False for flag in ("transcription","synthesis","speaker_verification","continuous_listening")),
            "VOICE_DISABLED_GATE")
    send("/auth/session",200,"DELETE")
    send("/auth/session",401)


def verify_container(host,mounts,config,credentials,root,cid_image):
    require(cid_image in IMAGE_IDS and config.get("User")=="10001" and config.get("Cmd")==COMMAND
            and config.get("Labels",{}).get("com.docker.compose.project")==PROJECT
            and config.get("Labels",{}).get("com.docker.compose.service")=="preview","CONTAINER_IDENTITY")
    require(host.get("NetworkMode")=="none" and not host.get("PortBindings") and not host.get("PublishAllPorts")
            and host.get("Memory")==host.get("MemorySwap")==536870912 and host.get("NanoCpus")==750000000
            and host.get("PidsLimit")==64 and host.get("ReadonlyRootfs") is True
            and host.get("Privileged") is False and host.get("RestartPolicy",{}).get("Name")=="no"
            and not host.get("CapAdd") and not host.get("Devices") and not host.get("DeviceRequests")
            and host.get("PidMode") in (None,"") and host.get("IpcMode") in (None,"","private")
            and set(x.upper().removeprefix("CAP_") for x in host.get("CapDrop",[]))=={"ALL"}
            and any("no-new-privileges" in x for x in host.get("SecurityOpt",[])),"CONTAINER_ISOLATION")
    by_dest={m.get("Destination"):m for m in mounts}
    require(len(by_dest)==len(mounts) and set(by_dest) in ({"/data","/tls/fullchain.pem","/tls/key.pem"},
                 {"/data","/tls/fullchain.pem","/tls/key.pem","/tmp"}),"CONTAINER_MOUNTS")
    data=by_dest["/data"]
    require(data.get("Type")=="volume" and data.get("Name")==VOLUME and data.get("RW") is True,"CONTAINER_VOLUME")
    for name in ("fullchain.pem","key.pem"):
        mount=by_dest["/tls/"+name]
        require(mount.get("Type")=="bind" and mount.get("Source")==str(root/"tls"/name)
                and mount.get("RW") is False,"CONTAINER_TLS_MOUNT")
    if "/tmp" in by_dest:require(by_dest["/tmp"].get("Type")=="tmpfs","CONTAINER_MOUNTS")
    entries=config.get("Env",[]);env=dict(entry.split("=",1) for entry in entries)
    require(len(entries)==len(env),"CONTAINER_ENVIRONMENT")
    require(all(env.get(k)=="" for k in EMPTY) and all(env.get(k)=="false" for k in FALSE_FLAGS)
            and env.get("AI_PROVIDER")=="openai_compatible" and env.get("VOICE_PROVIDER")=="disabled"
            and env.get("AGENT_PLAN_RUNTIME_MODE")=="disabled" and env.get("MEMORY_DB_PATH")=="/data/k01.sqlite3"
            and env.get("AGENT_DB_PATH")=="/data/agent.sqlite3" and env.get("SESSION_DB_PATH")=="/data/sessions.sqlite3"
            and env.get("MEMORY_LEGACY_JSON_PATH")=="/data/data.json"
            and env.get("K01_LOGIN_PASSWORD")==credentials["K01_HTTPS_PASSWORD"]
            and env.get("APP_SESSION_SECRET")==credentials["K01_HTTPS_SESSION_SECRET"],"CONTAINER_ENVIRONMENT")


@contextmanager
def lifecycle(stop_container,stop_relay):
    try:yield
    finally:
        try:stop_relay()
        finally:stop_container()


def run_stage(root,credentials,fqdn):
    docker=shutil.which("docker",path=PATH);require(docker is not None,"DOCKER_UNAVAILABLE")
    def d(*args,timeout=20,allow_fail=False):
        return call([docker,"--context","default",*args],root=root,timeout=timeout,
                    allow_fail=allow_fail,code="DOCKER_OPERATION_REFUSED")
    def out(*args):return d(*args).stdout.decode("utf-8").strip()
    def dc(*args,timeout=90):
        return d("compose","-p",PROJECT,"--env-file",str(root/"preview.env"),"-f",str(root/YAML),*args,timeout=timeout)
    require(out("context","inspect","default","--format","{{.Endpoints.docker.Host}}") in
            ("unix:///var/run/docker.sock","unix:///run/docker.sock"),"LOCAL_DOCKER_REQUIRED")
    require(out("info","--format","{{.OSType}}")=="linux" and os.uname().machine=="x86_64","PLATFORM_REQUIRED")
    require(out("info","--format","{{.MemoryLimit}} {{.SwapLimit}} {{.CPUCfsQuota}} {{.PidsLimit}}")==
            "true true true true","RESOURCE_LIMITS_UNAVAILABLE")
    require(out("image","inspect","--format","{{.Id}}",IMAGE) in IMAGE_IDS and
            out("image","inspect","--format","{{.Os}}/{{.Architecture}}",IMAGE)=="linux/amd64","IMAGE_ID_MISMATCH")
    docker_root=Path(out("info","--format","{{.DockerRootDir}}"))
    require(docker_root.is_absolute() and docker_root==docker_root.resolve(),"DOCKER_ROOT_REQUIRED")
    memory=Path("/proc/meminfo").read_text()
    available=re.search(r"^MemAvailable:\s+(\d+) kB$",memory,re.M)
    require(available and int(available[1])>=2560*1024,"RAM_RESERVE")
    for path in (root,docker_root):
        disk=os.statvfs(path);require(disk.f_bavail*disk.f_frsize>=8192*1024*1024,"DISK_RESERVE")
    def ids(project):return out("ps","-aq","--filter","label=com.docker.compose.project="+project).splitlines()
    def prod():
        names=["ksyusha-k01","ksyusha-backend"]
        for p in STAGE_PROJECTS:names.extend(ids(p))
        return out("container","inspect","--format",PRODUCTION_FINGERPRINT,*names)
    before=prod();require(len(before.splitlines())>=2 and all(x.endswith(("|true|healthy","|true|none")) for x in before.splitlines()[:2]),"PRODUCTION_NOT_RUNNING")
    require(not ids(PROJECT),"NEW_PROJECT_REQUIRED")
    require(d("volume","inspect",VOLUME,allow_fail=True).returncode!=0,"NEW_VOLUME_REQUIRED")
    dc("config","--quiet")
    cid=None;relay=None
    def stop_relay():
        nonlocal relay
        if relay is not None and relay.poll() is None:
            relay.terminate()
            try:relay.wait(timeout=5)
            except subprocess.TimeoutExpired:relay.kill();relay.wait(timeout=5)
    def stop_container():
        if cid is not None:
            require(out("inspect","--format","{{index .Config.Labels \"com.docker.compose.project\"}}",cid)==PROJECT,
                    "STOP_TARGET_IDENTITY")
            d("stop","--time","10",cid,timeout=20)
            require(out("inspect","--format","{{.State.Running}}",cid)=="false","STOP_NOT_VERIFIED")
        require(prod()==before,"PRODUCTION_OR_PRIOR_STAGE_CHANGED")
    with lifecycle(stop_container,stop_relay):
        dc("create","--no-build","--pull","never","preview")
        candidates=ids(PROJECT)
        require(len(candidates)==1 and re.fullmatch(r"[0-9a-f]{12,64}",candidates[0]),"CONTAINER_IDENTITY")
        cid=candidates[0]
        def inspect_format(field):return out("inspect","--format",field,cid)
        verify_container(json.loads(inspect_format("{{json .HostConfig}}")),
            json.loads(inspect_format("{{json .Mounts}}")),json.loads(inspect_format("{{json .Config}}")),
            credentials,root,inspect_format("{{.Image}}"))
        require(not out("port",cid),"PUBLISHED_PORT")
        volume=json.loads(out("volume","inspect","--format","{{json .}}",VOLUME))
        volume_dir=docker_root/"volumes"/VOLUME/"_data"
        require(volume.get("Name")==VOLUME and volume.get("Driver")=="local" and not volume.get("Options")
                and volume.get("Labels",{}).get("com.docker.compose.project")==PROJECT
                and volume.get("Mountpoint")==str(volume_dir) and volume_dir==volume_dir.resolve(),"VOLUME_IDENTITY")
        require(prod()==before,"PRODUCTION_OR_PRIOR_STAGE_CHANGED")
        dc("start","preview",timeout=30)
        deadline=time.monotonic()+30;sock=volume_dir/"k01-preview.sock"
        while time.monotonic()<deadline:
            require(inspect_format("{{.State.Running}}")=="true","PREVIEW_EXITED")
            if sock.exists():break
            time.sleep(.25)
        require(sock.exists(),"PREVIEW_SOCKET_TIMEOUT")
        relay=subprocess.Popen([sys.executable,str(root/RELAY),"--approved-private-preview",
                                "--volume-dir",str(volume_dir),"--seconds","480"],
                               cwd=root,env=safe_env(),stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        deadline=time.monotonic()+15
        while True:
            require(relay.poll() is None,"RELAY_EXITED")
            try:tls_health(fqdn);break
            except (OSError,URLError,ssl.SSLError):
                if time.monotonic()>=deadline:raise Refused("TLS_RELAY_NOT_READY") from None
                time.sleep(.25)
        # Exactly one auth/logout smoke after trusted HTTPS readiness.
        tls_smoke(credentials["K01_HTTPS_PASSWORD"],fqdn)
        print("HTTPS_PREVIEW_TLS_SECURE_COOKIE_OK; local forward 18132 -> 127.0.0.1:18132; iPhone exact FQDN DNS route and trust still must be checked without warnings.",flush=True)
        require(relay.wait(timeout=500)==0,"RELAY_EXITED")
    print("HTTPS_PREVIEW_STOPPED; PRODUCTION_AND_PRIOR_STAGE_UNCHANGED",flush=True)


class Parser(argparse.ArgumentParser):
    def error(self,message):self.exit(2,"HTTPS_PREVIEW_REFUSED: INVALID_ARGUMENTS\n")


def main():
    parser=Parser(allow_abbrev=False)
    parser.add_argument("--fqdn",required=True)
    parser.add_argument("--preflight-only",action="store_true")
    parser.add_argument("--approved-https-stage",action="store_true")
    parser.add_argument("--iphone-existing-trust-confirmed",action="store_true")
    parser.add_argument("--owner-dns-control-confirmed",action="store_true")
    parser.add_argument("--iphone-dns-loopback-confirmed",action="store_true")
    args=parser.parse_args()
    root=Path.home()/"k01-https-dns-preview-132-20261227"
    try:
        fqdn=validated_fqdn(args.fqdn)
        require((args.preflight_only and not args.approved_https_stage and not args.iphone_existing_trust_confirmed
                 and not args.owner_dns_control_confirmed and not args.iphone_dns_loopback_confirmed)
                or (not args.preflight_only and args.approved_https_stage and args.iphone_existing_trust_confirmed
                    and args.owner_dns_control_confirmed and args.iphone_dns_loopback_confirmed),
                "SEPARATE_APPROVAL_REQUIRED")
        for key in ("SSL_CERT_FILE","SSL_CERT_DIR","SSLKEYLOGFILE","PYTHONPATH","PYTHONHOME"):
            os.environ.pop(key,None)
        credentials=preflight(root,fqdn)
        if args.preflight_only:
            print("HOST_TLS_FQDN_PREFLIGHT_OK; DNS ownership and iPhone route/trust not verified; no Docker action.");return 0
        def stop(_signal,_frame):raise InterruptedError("STOP_SIGNAL")
        for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):signal.signal(sig,stop)
        run_stage(root,credentials,fqdn)
        return 0
    except Refused as error:print("HTTPS_PREVIEW_REFUSED: "+error.args[0],file=sys.stderr)
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,subprocess.SubprocessError,ssl.SSLError):
        print("HTTPS_PREVIEW_INCOMPLETE; no automatic retry; check only the named new project.",file=sys.stderr)
    return 2


if __name__=="__main__":sys.exit(main())
