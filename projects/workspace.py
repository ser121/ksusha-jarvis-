"""Offline create-only static project starter; never a runtime AGENT tool."""
import argparse
from contextlib import contextmanager
import hashlib
import io
from html import escape
import json
import os
from pathlib import PurePosixPath
import re
import stat
import sys
import zipfile

MAX_REQUEST_BYTES=16384
MAX_ASSET_BYTES=16384
MAX_EXPORT_BYTES=5*MAX_ASSET_BYTES+4096
PROJECT_ID=re.compile(r"[a-z][a-z0-9-]{0,47}",re.ASCII)
DIGEST=re.compile(r"[0-9a-f]{64}",re.ASCII)
ASSETS=("draft.json","index.html","styles.css","README.md")
MANIFEST="manifest.json"
FILES=frozenset((*ASSETS,MANIFEST))
PROTECTED_ENV=("MEMORY_DB_PATH","MEMORY_LEGACY_JSON_PATH","AGENT_DB_PATH","SESSION_DB_PATH",
               "AI_REMOTE_DURABLE_BUDGET_PATH","AGENT_PLAN_RUNTIME_PATH",
               "AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH")
CSS=b"""*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;
font-family:system-ui,sans-serif;background:#101827;color:#eef6ff}
main{width:min(100%,720px);padding:clamp(24px,6vw,64px);border:1px solid #39617d;
border-radius:24px;background:#152536}
p{line-height:1.6;overflow-wrap:anywhere}h1{overflow-wrap:anywhere}
.eyebrow{font-size:.875rem;letter-spacing:.1em;color:#9be2ff}
.note{font-size:.875rem;color:#c1d5e5}
"""
README=b"""# Local static starter

Open index.html locally to view the reviewed static content.
No server, scripts, external resources, tracking, customer data or checkout.
No publication or modification of an existing project is authorized.
"""


class WorkspaceRefusal(ValueError):
    """Fixed diagnostic codes; never print private path or input."""


def fail(code):
    raise WorkspaceRefusal(code)


def canonical(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")+b"\n"


def _pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:fail("invalid_json")
        result[key]=value
    return result


def _reject(_):
    fail("invalid_json")


def decode(raw):
    try:return json.loads(raw.decode("utf-8",errors="strict"),object_pairs_hook=_pairs,
                          parse_constant=_reject,parse_float=_reject)
    except (ValueError,TypeError,OverflowError,RecursionError):fail("invalid_json")


def _text(value,limit):
    if (type(value) is not str or not value.strip() or len(value)>limit
            or any(ord(ch)<32 or 127<=ord(ch)<=159 or 0xd800<=ord(ch)<=0xdfff
                   or ch in "\u2028\u2029" for ch in value)):
        fail("invalid_draft")
    return value


def validate_draft(value):
    if type(value) is not dict or set(value)!={"title","description"}:fail("invalid_draft")
    return {"title":_text(value["title"],120),"description":_text(value["description"],800)}


BUSINESS_KIND="business-v1"
BUSINESS_CSS=b"""*{box-sizing:border-box}
:root{color-scheme:light;font:16px/1.6 system-ui,sans-serif;color:#142b36;background:#f5f7f4}
body{margin:0;overflow-wrap:anywhere}
header,section,footer{max-width:64rem;margin:auto;padding:clamp(20px,5vw,56px)}
header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px}
.brand{font-weight:800;max-width:100%;margin:0}
nav{display:flex;flex-wrap:wrap;gap:8px 18px}
a{color:#145c63;text-underline-offset:.2em}
a:focus-visible{outline:3px solid #ca6200;outline-offset:3px}
.hero{background:#123d46;color:#fff;border-radius:20px;max-width:64rem}
.hero p{max-width:48rem;color:#deeff1}
h1,h2,h3{line-height:1.15;margin:0 0 .65em}
h1{font-size:clamp(2rem,7vw,4rem)}
h2{font-size:clamp(1.7rem,5vw,2.4rem)}
p{margin:.5em 0}
.eyebrow{font-size:.875rem;letter-spacing:.1em;font-weight:700}
.hero a{display:inline-block;color:#123d46;background:#f9efcc;padding:10px 20px;border-radius:8px;font-weight:650;margin-top:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));gap:16px}
article{min-width:0;background:#fff;border:1px solid #ccd9d7;border-radius:14px;padding:24px}
.contact{background:#e2eeeb;border-radius:14px}
footer{color:#345760;font-size:.875rem}
@media(max-width:68rem){.hero,.contact{margin-inline:12px}}
"""
BUSINESS_README=b"""# Reviewed local business-page draft

Open index.html locally; all assets are bundled and no external network is needed.
The contact section is an informational placeholder, not a connection, form or checkout.
No production publication, customer data, payment integration or automatic agent access.
Review all claims and replace placeholder material before any separately approved publication.
"""


def validate_business_draft(value):
    keys={"kind","title","description","services","about","contact"}
    if type(value) is not dict or set(value)!=keys or value["kind"]!=BUSINESS_KIND:
        fail("invalid_draft")
    services=value["services"]
    if type(services) is not list or not 1<=len(services)<=3:fail("invalid_draft")
    checked=[]
    for service in services:
        if type(service) is not dict or set(service)!={"name","description"}:fail("invalid_draft")
        checked.append({"name":_text(service["name"],80),"description":_text(service["description"],160)})
    return {"kind":BUSINESS_KIND,"title":_text(value["title"],100),
            "description":_text(value["description"],180),"services":checked,
            "about":_text(value["about"],180),"contact":_text(value["contact"],100)}


def validate_project_draft(value):
    if type(value) is dict and "kind" in value:return validate_business_draft(value)
    return validate_draft(value)


def business_assets(draft):
    value=validate_business_draft(draft)
    title=escape(value["title"],quote=True);description=escape(value["description"],quote=True)
    about=escape(value["about"],quote=True);contact=escape(value["contact"],quote=True)
    cards="".join(f'<article><h3>{escape(item["name"],quote=True)}</h3><p>{escape(item["description"],quote=True)}</p></article>'
                  for item in value["services"])
    page=f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<meta name="description" content="{description}">
<title>{title}</title>
<link rel="stylesheet" href="styles.css">
</head>
<body>
<header><p class="brand">{title}</p><nav aria-label="Разделы сайта"><a href="#services">Услуги</a><a href="#about">О проекте</a><a href="#contact">Контакты</a></nav></header>
<main>
<section class="hero"><p class="eyebrow">ЛОКАЛЬНЫЙ МАКЕТ</p><h1>{title}</h1><p>{description}</p><a href="#services">Посмотреть услуги</a></section>
<section id="services"><h2>Услуги</h2><div class="cards">{cards}</div></section>
<section id="about"><h2>О проекте</h2><p>{about}</p></section>
<section id="contact" class="contact"><h2>Контакты</h2><p>{contact}</p><p><strong>Контактный канал не подключён.</strong></p></section>
</main><footer>Черновик для согласования. Не опубликован.</footer></body>
</html>
""".encode("utf-8")
    outputs={"draft.json":canonical(value),"index.html":page,"styles.css":BUSINESS_CSS,"README.md":BUSINESS_README}
    if any(len(raw)>MAX_ASSET_BYTES for raw in outputs.values()):fail("asset_bound_exceeded")
    return outputs


def project_assets(value):
    return business_assets(value) if type(value) is dict and "kind" in value else starter_assets(value)


def edit_from_stdin(raw):
    if type(raw) is not bytes or len(raw)>MAX_REQUEST_BYTES:fail("invalid_edit")
    value=decode(raw)
    if type(value) is not dict or set(value)!={"field","value"} or type(value["field"]) is not str:
        fail("invalid_edit")
    return value


def apply_business_edit(draft,edit):
    updated=validate_business_draft(draft)
    if type(edit) is not dict or set(edit)!={"field","value"} or type(edit["field"]) is not str:
        fail("invalid_edit")
    field=edit["field"]
    if field in ("title","description","about","contact"):
        updated[field]=edit["value"]
    else:
        match=re.fullmatch(r"service-([1-3])-(name|description)",field,re.ASCII)
        if match is None or int(match[1])>len(updated["services"]):fail("invalid_edit")
        updated["services"][int(match[1])-1][match[2]]=edit["value"]
    updated=validate_business_draft(updated)
    if updated==draft:fail("unchanged_edit")
    return updated


def project_id(value):
    if type(value) is not str or not PROJECT_ID.fullmatch(value):fail("invalid_project_id")
    return value


def draft_from_stdin(raw):
    if type(raw) is not bytes or len(raw)>MAX_REQUEST_BYTES:fail("invalid_draft")
    return validate_project_draft(decode(raw))


def starter_assets(draft):
    value=validate_draft(draft)
    title=escape(value["title"],quote=True);description=escape(value["description"],quote=True)
    page=f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>{title}</title>
<link rel="stylesheet" href="styles.css">
</head>
<body><main>
<p class="eyebrow">ЛОКАЛЬНЫЙ ЧЕРНОВИК</p>
<h1>{title}</h1>
<p>{description}</p>
<p class="note">Статический макет. Не опубликован, без подключения услуг.</p>
</main></body>
</html>
""".encode("utf-8")
    outputs={"draft.json":canonical(value),"index.html":page,"styles.css":CSS,"README.md":README}
    if any(len(raw)>MAX_ASSET_BYTES for raw in outputs.values()):fail("asset_bound_exceeded")
    return outputs


def _parent(value,pid):
    if (type(value) is not dict or set(value)!={"project_id","manifest_sha256"}
            or project_id(value["project_id"])==pid
            or type(value["manifest_sha256"]) is not str
            or DIGEST.fullmatch(value["manifest_sha256"]) is None):
        fail("invalid_revision_parent")
    return value


def make_manifest(pid,assets,parent=None,*,business=False):
    value={"format_version":1 if parent is None else 2,"kind":"k01-local-business-site" if business else "k01-local-static-starter",
           "project_id":pid,
           "assets":[{"name":name,"size_bytes":len(assets[name]),
                      "sha256":hashlib.sha256(assets[name]).hexdigest()} for name in sorted(ASSETS)]}
    if parent is not None:value["parent"]=_parent(parent,pid)
    return value


def _identity(info):
    return info.st_dev,info.st_ino


def _private_directory(info):
    return stat.S_ISDIR(info.st_mode) and info.st_uid==os.geteuid() and stat.S_IMODE(info.st_mode)==0o700


def _private_regular(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid==os.geteuid()
            and stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1)


def _root_path(root):
    # Reject relative, dot/dotdot, repeated slash, NUL, trailing slash before
    # normalization; never let a user-supplied path introduce a symlink.
    if (os.name!="posix" or type(root) is not str or len(root)>1024 or not root.startswith("/")
            or root=="/" or any(ord(ch)<32 or ord(ch)==127 or 0xd800<=ord(ch)<=0xdfff for ch in root)
            or any(p in ("",".","..") for p in root[1:].split("/"))):
        fail("private_root_required")
    candidate=PurePosixPath(root)
    # This utility uses a dedicated operator-selected root, not the runtime
    # data directories. No configured store is opened, read or modified.
    code_root=PurePosixPath(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    forbidden=[PurePosixPath("/data"),code_root]
    for key in PROTECTED_ENV:
        path=os.environ.get(key)
        if path:
            # Checking resolved aliases is metadata only; no store is opened.
            forbidden.append(PurePosixPath(os.path.realpath(path)).parent)
    if any(candidate==p or p in candidate.parents or candidate in p.parents for p in forbidden):
        fail("protected_root")
    return candidate


@contextmanager
def _open_root(root):
    path=_root_path(root);fd=os.open("/",os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC)
    try:
        for part in path.parts[1:]:
            nextfd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=fd)
            os.close(fd);fd=nextfd
        info=os.fstat(fd)
        if not _private_directory(info):fail("private_root_required")
        yield fd,info
    finally:os.close(fd)


def _check_bound_directory(parent,name,fd,expected):
    a=os.fstat(fd);b=os.stat(name,dir_fd=parent,follow_symlinks=False)
    if not _private_directory(a) or not _private_directory(b) or _identity(a)!=_identity(expected) or _identity(b)!=_identity(expected):
        fail("directory_changed")


def _check_root(root,expected):
    with _open_root(root) as (_,info):
        if _identity(info)!=_identity(expected):fail("directory_changed")


@contextmanager
def _project(rootfd,pid):
    fd=os.open(pid,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=rootfd)
    try:
        info=os.fstat(fd)
        if not _private_directory(info):fail("private_project_required")
        _check_bound_directory(rootfd,pid,fd,info)
        yield fd,info
    finally:os.close(fd)


def _write_new(fd,name,raw):
    if name not in FILES or type(raw) is not bytes or len(raw)>MAX_ASSET_BYTES:fail("invalid_asset")
    child=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600,dir_fd=fd)
    try:
        info=os.fstat(child)
        if not _private_regular(info):fail("private_asset_required")
        offset=0
        while offset<len(raw):
            count=os.write(child,raw[offset:])
            if count<=0:fail("asset_write_failed")
            offset+=count
        os.fsync(child)
        observed=os.stat(name,dir_fd=fd,follow_symlinks=False)
        if not _private_regular(observed) or _identity(observed)!=_identity(info):fail("asset_changed")
    finally:os.close(child)


def _read(fd,name):
    if name not in FILES:fail("invalid_asset")
    child=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,dir_fd=fd)
    try:
        before=os.fstat(child)
        if not _private_regular(before) or before.st_size>MAX_ASSET_BYTES:fail("private_asset_required")
        chunks=[];remaining=MAX_ASSET_BYTES+1
        while remaining:
            chunk=os.read(child,remaining)
            if not chunk:break
            chunks.append(chunk);remaining-=len(chunk)
        raw=b"".join(chunks);after=os.fstat(child)
        observed=os.stat(name,dir_fd=fd,follow_symlinks=False)
        fingerprint=lambda s:(_identity(s),s.st_size,s.st_ctime_ns,s.st_mtime_ns,s.st_mode,s.st_nlink,s.st_uid)
        if (len(raw)>MAX_ASSET_BYTES or len(raw)!=before.st_size or fingerprint(before)!=fingerprint(after)
                or fingerprint(before)!=fingerprint(observed) or not _private_regular(observed)):
            fail("asset_changed")
        return raw
    finally:os.close(child)


def _exact_names(fd):
    seen=set()
    with os.scandir(fd) as entries:
        for entry in entries:
            if entry.name not in FILES or entry.name in seen:fail("unexpected_project_files")
            seen.add(entry.name)
            if len(seen)>len(FILES):fail("unexpected_project_files")
    if seen!=FILES:fail("incomplete_project")


def _verified_contents(fd,pid):
    _exact_names(fd)
    raw_draft=_read(fd,"draft.json")
    draft=validate_project_draft(decode(raw_draft))
    business="kind" in draft
    assets=project_assets(draft)
    raw_manifest=_read(fd,MANIFEST)
    claimed=decode(raw_manifest)
    if type(claimed) is not dict or type(claimed.get("format_version")) is not int:
        fail("manifest_mismatch")
    version=claimed["format_version"]
    if version==1:expected=make_manifest(pid,assets,business=business)
    elif version==2:
        expected=make_manifest(pid,assets,_parent(claimed.get("parent"),pid),business=business)
    else:fail("manifest_mismatch")
    # Read only exact bounded fixed regular filenames. Reconstruct the
    # generated HTML/CSS from escaped draft; even a rehashed active script
    # or unreviewed extra file cannot be presented as a verified starter.
    for name in ASSETS:
        if _read(fd,name)!=assets[name]:fail("asset_mismatch")
    if raw_manifest!=canonical(expected):fail("manifest_mismatch")
    _exact_names(fd)
    report={"status":"verified_business_site" if business else "verified_static_starter","project_id":pid,"manifest":expected,
            "manifest_sha256":hashlib.sha256(raw_manifest).hexdigest(),
            "published":False,"executed":False,"agent_execution_enabled":False}
    return report,{**assets,MANIFEST:raw_manifest}


def _verify(fd,pid):
    return _verified_contents(fd,pid)[0]


def _create_in_root(rootfd,pid,assets,manifest,*,before_manifest=None):
    # Exclusive mkdir, never overwrite, rename, delete or clean a
    # preexisting child. Manifest written last marks completion.
    os.mkdir(pid,0o700,dir_fd=rootfd)
    with _project(rootfd,pid) as (fd,info):
        for name in ASSETS:_write_new(fd,name,assets[name])
        if before_manifest is not None:before_manifest()
        _write_new(fd,MANIFEST,manifest)
        os.fsync(fd)
        result=_verify(fd,pid)
        _check_bound_directory(rootfd,pid,fd,info)
    os.fsync(rootfd)
    return result


def create_project(root,pid,draft,*,confirm=False):
    if confirm is not True:fail("explicit_create_required")
    pid=project_id(pid);draft=validate_project_draft(draft);assets=project_assets(draft)
    manifest=canonical(make_manifest(pid,assets,business="kind" in draft))
    with _open_root(root) as (rootfd,rootinfo):
        result=_create_in_root(rootfd,pid,assets,manifest)
        _check_root(root,rootinfo)
    return result


def revise_project(root,prior_id,pid,draft,*,expected_prior_digest,confirm=False):
    if confirm is not True:fail("explicit_revision_required")
    return _revise(root,prior_id,pid,draft,expected_prior_digest=expected_prior_digest)


def edit_project(root,prior_id,pid,edit,*,expected_prior_digest,confirm=False):
    if confirm is not True:fail("explicit_edit_required")
    return _revise(root,prior_id,pid,edit,expected_prior_digest=expected_prior_digest,edit=True)


def _revise(root,prior_id,pid,draft,*,expected_prior_digest,edit=False):
    prior_id=project_id(prior_id);pid=project_id(pid)
    if prior_id==pid:fail("new_project_id_required")
    if type(expected_prior_digest) is not str or DIGEST.fullmatch(expected_prior_digest) is None:
        fail("expected_prior_manifest_digest_required")
    parent={"project_id":prior_id,"manifest_sha256":expected_prior_digest}
    with _open_root(root) as (rootfd,rootinfo):
        with _project(rootfd,prior_id) as (source,source_info):
            def check_prior():
                verified,contents=_verified_contents(source,prior_id)
                _check_bound_directory(rootfd,prior_id,source,source_info)
                if verified["manifest_sha256"]!=expected_prior_digest:fail("reviewed_parent_mismatch")
                return contents
            # Verify parent before any write, and again before committing
            # the new manifest. No source path is opened for writing.
            reviewed=check_prior()
            value=apply_business_edit(decode(reviewed["draft.json"]),draft) if edit else validate_project_draft(draft)
            assets=project_assets(value)
            manifest=canonical(make_manifest(pid,assets,parent,business="kind" in value))
            result=_create_in_root(rootfd,pid,assets,manifest,before_manifest=check_prior)
            check_prior()
        _check_root(root,rootinfo)
    return result


def inspect_project(root,pid,*,expected_digest,confirm=False):
    if confirm is not True:fail("explicit_read_required")
    if type(expected_digest) is not str or DIGEST.fullmatch(expected_digest) is None:fail("expected_manifest_digest_required")
    pid=project_id(pid)
    with _open_root(root) as (rootfd,rootinfo):
        with _project(rootfd,pid) as (fd,info):
            result=_verify(fd,pid);_check_bound_directory(rootfd,pid,fd,info)
            if result["manifest_sha256"]!=expected_digest:fail("reviewed_manifest_mismatch")
        _check_root(root,rootinfo)
    return result


def _archive_bytes(contents):
    """Fixed flat deterministic ZIP: no archive input, path discovery or execution."""
    if set(contents)!=FILES or any(type(raw) is not bytes or len(raw)>MAX_ASSET_BYTES for raw in contents.values()):
        fail("invalid_export_assets")
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",compression=zipfile.ZIP_STORED,allowZip64=False) as archive:
        for name in sorted(FILES):
            entry=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            entry.create_system=3
            entry.external_attr=(stat.S_IFREG|0o600)<<16
            entry.compress_type=zipfile.ZIP_STORED
            archive.writestr(entry,contents[name])
    result=stream.getvalue()
    if len(result)>MAX_EXPORT_BYTES:fail("export_bound_exceeded")
    return result


def _write_export(fd,name,raw):
    if (type(name) is not str or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}\.zip",name,re.ASCII)
            or type(raw) is not bytes or not 1<=len(raw)<=MAX_EXPORT_BYTES):
        fail("invalid_export_file")
    # Exclusive name; no overwrite, rename, cleanup or symlink traversal.
    child=os.open(name,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600,dir_fd=fd)
    try:
        info=os.fstat(child)
        if not _private_regular(info):fail("private_export_required")
        offset=0
        while offset<len(raw):
            count=os.write(child,raw[offset:])
            if count<=0:fail("export_write_failed")
            offset+=count
        os.fsync(child)
        os.lseek(child,0,os.SEEK_SET)
        remaining=MAX_EXPORT_BYTES+1;chunks=[]
        while remaining:
            chunk=os.read(child,remaining)
            if not chunk:break
            chunks.append(chunk);remaining-=len(chunk)
        after=os.fstat(child);observed=os.stat(name,dir_fd=fd,follow_symlinks=False)
        if (b"".join(chunks)!=raw or not _private_regular(after) or not _private_regular(observed)
                or _identity(after)!=_identity(info) or _identity(observed)!=_identity(info)
                or after.st_size!=len(raw) or observed.st_size!=len(raw)
                or after.st_ctime_ns!=observed.st_ctime_ns or after.st_mtime_ns!=observed.st_mtime_ns):
            fail("export_changed")
    finally:os.close(child)
    os.fsync(fd)


def export_project(root,pid,export_root,*,expected_digest,confirm_plaintext=False):
    """Create-only private plaintext archive of exactly the already reviewed version."""
    if confirm_plaintext is not True:fail("explicit_plaintext_export_required")
    if type(expected_digest) is not str or DIGEST.fullmatch(expected_digest) is None:fail("expected_manifest_digest_required")
    pid=project_id(pid);source_path=_root_path(root);destination_path=_root_path(export_root)
    if (source_path==destination_path or source_path in destination_path.parents
            or destination_path in source_path.parents):
        fail("separate_export_root_required")
    with _open_root(root) as (rootfd,rootinfo):
        with _project(rootfd,pid) as (fd,info):
            reviewed,contents=_verified_contents(fd,pid)
            if reviewed["manifest_sha256"]!=expected_digest:fail("reviewed_manifest_mismatch")
            _check_bound_directory(rootfd,pid,fd,info)
            raw=_archive_bytes(contents);name=pid+".zip"
            with _open_root(export_root) as (outfd,outinfo):
                if _identity(outinfo) in (_identity(rootinfo),_identity(info)):
                    fail("separate_export_root_required")
                _check_root(root,rootinfo);_check_bound_directory(rootfd,pid,fd,info)
                _write_export(outfd,name,raw)
                _check_root(export_root,outinfo)
            _check_bound_directory(rootfd,pid,fd,info)
        _check_root(root,rootinfo)
    return {"status":"exported_plaintext_static_project","project_id":pid,
            "manifest_sha256":expected_digest,"archive_name":name,
            "archive_sha256":hashlib.sha256(raw).hexdigest(),"size_bytes":len(raw),
            "plaintext":True,"published":False,"transferred":False,
            "executed":False,"agent_execution_enabled":False}


class _Parser(argparse.ArgumentParser):
    def error(self,message):
        self.exit(2,"Project workspace refused: invalid_cli_arguments\n")


def main():
    parser=_Parser(prog="python -m projects.workspace",description=__doc__,allow_abbrev=False)
    parser.add_argument("action",choices=("create","inspect","revise","edit","export"))
    parser.add_argument("--root",required=True)
    parser.add_argument("--project-id",required=True)
    parser.add_argument("--confirm-create",action="store_true")
    parser.add_argument("--confirm-read",action="store_true")
    parser.add_argument("--expect-manifest-sha256")
    parser.add_argument("--prior-project-id")
    parser.add_argument("--expect-prior-manifest-sha256")
    parser.add_argument("--confirm-revise",action="store_true")
    parser.add_argument("--confirm-edit",action="store_true")
    parser.add_argument("--export-root")
    parser.add_argument("--confirm-plaintext-export",action="store_true")
    args=parser.parse_args()
    try:
        if args.action!="edit" and args.confirm_edit:fail("explicit_action_required")
        if args.action!="export" and (args.export_root is not None or args.confirm_plaintext_export):
            fail("explicit_action_required")
        if args.action=="create":
            if (not args.confirm_create or args.confirm_read or args.confirm_revise
                    or any(v is not None for v in (args.expect_manifest_sha256,args.prior_project_id,args.expect_prior_manifest_sha256))):
                fail("explicit_create_required")
            result=create_project(args.root,args.project_id,draft_from_stdin(sys.stdin.buffer.read(MAX_REQUEST_BYTES+1)),confirm=True)
        elif args.action=="inspect":
            if (not args.confirm_read or args.confirm_create or args.confirm_revise
                    or args.prior_project_id is not None or args.expect_prior_manifest_sha256 is not None):
                fail("explicit_read_required")
            result=inspect_project(args.root,args.project_id,expected_digest=args.expect_manifest_sha256,confirm=True)
        elif args.action=="revise":
            if (not args.confirm_revise or args.confirm_create or args.confirm_read
                    or args.expect_manifest_sha256 is not None):
                fail("explicit_revision_required")
            result=revise_project(args.root,args.prior_project_id,args.project_id,
                draft_from_stdin(sys.stdin.buffer.read(MAX_REQUEST_BYTES+1)),
                expected_prior_digest=args.expect_prior_manifest_sha256,confirm=True)
        elif args.action=="edit":
            if (not args.confirm_edit or args.confirm_create or args.confirm_read or args.confirm_revise
                    or args.expect_manifest_sha256 is not None):fail("explicit_edit_required")
            result=edit_project(args.root,args.prior_project_id,args.project_id,
                edit_from_stdin(sys.stdin.buffer.read(MAX_REQUEST_BYTES+1)),
                expected_prior_digest=args.expect_prior_manifest_sha256,confirm=True)
        else:
            if (not args.confirm_plaintext_export or args.confirm_create or args.confirm_read or args.confirm_revise
                    or args.prior_project_id is not None or args.expect_prior_manifest_sha256 is not None):
                fail("explicit_plaintext_export_required")
            result=export_project(args.root,args.project_id,args.export_root,
                                  expected_digest=args.expect_manifest_sha256,confirm_plaintext=True)
    except WorkspaceRefusal as error:
        parser.exit(2,"Project workspace refused: "+error.args[0]+"\n")
    except (OSError,ValueError,TypeError,OverflowError,RecursionError,RuntimeError):
        parser.exit(2,"Project workspace refused: filesystem_or_input_unavailable\n")
    sys.stdout.buffer.write(canonical(result))


if __name__=="__main__":
    main()
