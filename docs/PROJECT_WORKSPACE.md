# Explicit local project workspace (source checkout, offline only)

This is the first limited project tool for K-01's future website and
project work. It is intentionally **outside** the AGENT tool registry,
API, model, deployed Docker image and background worker. It neither
creates a hosting account nor publishes, starts a server, executes code,
runs shell commands, calls a provider, opens a shop, transfers data or
changes an existing project. No runtime permission or VPS change.

## Create and inspect a static starter

In a separately authorized local POSIX environment, select an **existing
dedicated** workspace directory owned by the operator with mode 0700,
outside the K-01 source and all ordinary/runtime data directories. Use
an absolute path without symlinks or traversal. The tool will not create
the root, change its permissions or search it for files.

Prepare a reviewed private UTF-8 input of exactly two plain single-line
strings (synthetic example):

```json
{"title":"Демонстрационный проект","description":"Локальный черновик сайта"}
```

From the source checkout, explicitly create a **new** project ID:

```sh
python -m projects.workspace create \
  --root /private/project-workspace \
  --project-id demo-site --confirm-create < reviewed-draft.json
```

The operator chooses the root and draft; never redirect unapproved
personal/customer data, credentials, scripts or arbitrary project files
to this tool. It reads only bounded stdin; no path to a source file is
accepted. The example is not permission to create a real directory
or deploy anything.

The new project directory contains exactly:

- `draft.json`: canonical reviewed title and description (private text).
- `index.html`: escaped title and description, responsive local static page.
- `styles.css`: fixed local stylesheet with no external resources.
- `README.md`: local-only instructions.
- `manifest.json`: canonical project ID and four fixed asset sizes/SHA-256.

The response is metadata only (project ID, asset names/sizes/hashes and
manifest SHA-256), without input text, paths or private content. Keep
the independently reviewed SHA-256 separately. To check/open the
already-created starter's metadata:

```sh
python -m projects.workspace inspect \
  --root /private/project-workspace --project-id demo-site \
  --expect-manifest-sha256 <reviewed-sha256> --confirm-read
```

This revalidates the complete exact manifest, private regular files,
hashes and the deterministic generated assets. A different but
self-consistent draft cannot pass the original reviewed digest.
A manually rehashed HTML containing active scripts cannot pass the
fixed generated starter contract. No files are modified by inspect
(the filesystem may update read timestamps). The tool returns no HTML
payload, does not render it, start a server or open the browser.
After successful verification on a trusted local device, the operator
may manually open **index.html** as a local page; it contains no script,
form, network resource, tracking or payment. Local styles depend on the
chosen browser's file-origin policy. A digest checks exact contents,
not identity, signature or permission to publish.

## Guardrails and limits

- ID: lowercase ASCII letter followed by up to 47 lowercase letters,
  digits or hyphens; no path components, dots, traversal or absolute ID.
- Root: existing operator-owned 0700 POSIX directory; all components
  opened with directory FDs and no symlinks. Reject root overlap with
  resolved code root, `/data`, or configured memory/agent/session/budget/
  staged runtime store directories. No runtime store contents are opened.
- Request ≤16 KiB UTF-8 strict JSON, exactly title (1–120 Unicode code
  points) and description (1–800). No duplicate keys, floats/nonfinite,
  control characters, multiline commands or unpaired surrogates.
  Every asset ≤16 KiB. HTML content is escaped, generated from fixed
  templates and restrictive Content-Security-Policy.
- Exclusive create-only directory and files; files regular 0600,
  no symlink/hardlink, no traversal or unexpected file names. Manifest
  written last; each file and directory synchronized. An existing ID
  always refuses; nothing is overwritten, renamed or removed.
- Inspect reads exactly the named project and its five fixed files,
  refuses extra files, missing files, nonprivate modes, special files,
  oversized values, changed identity or wrong digest. No root-wide
  listing, external discovery, recursive traversal, arbitrary read,
  upload, download, editing or execution.
- Root/project/asset ownership and inode checks assume trusted local
  POSIX storage and no concurrently editing owner or privileged process.
  This is not a sandbox for running hostile code. An interrupted create
  may leave a private incomplete directory; it cannot pass inspection
  and is never automatically cleaned or reused. A later attempt needs
  a new ID or separate explicit owner-reviewed remediation.
- Fixed refusal codes never print input, raw filesystem exceptions or
  path arguments. The starter can contain private text despite metadata-
  only reporting; never publish or commit it without review.

The standalone tool is source-checkout-only and excluded from the
exact runtime-image allowlist. Future import, editing, versioning,
hosting, shop/checkout, customer records and agent-driven actions need
separate reviewed contracts, sandbox/permissions and explicit approval.
No live or existing user project is accessed by the synthetic tests.

## Create a reviewable new revision

To make a change, never edit or overwrite the original generated
directory through this utility. Prepare a new reviewed title and
description, choose a **different, unused** project ID and independently
retain the previous verified manifest SHA-256:

```sh
python -m projects.workspace revise \
  --root /private/project-workspace \
  --prior-project-id demo-site \
  --expect-prior-manifest-sha256 <reviewed-prior-sha256> \
  --project-id demo-site-v2 --confirm-revise < reviewed-new-draft.json
```

The previous exact project is validated read-only before creating
anything, again before writing the new manifest and again before
returning success. The new directory has the same five fixed files,
and its format-2 manifest binds the previous exact ID and SHA-256 in
`parent`. Original format-1 starters remain supported. The same
`inspect --expect-manifest-sha256` command validates the new version
using its **new** independently reviewed digest. It does not recursively
open ancestors: the parent binding records the prior source checked
during a successful revision, not ongoing proof that it is unchanged.
The next revision can use this version as its explicitly reviewed
parent. No arbitrary HTML/CSS import or in-place edits are allowed.

Missing/tampered/unreviewed parent, same ID, existing or aliased
destination, or conflicting confirmation flags are refused. Original
files are never opened for writing or deleted. In case of an interrupted
or refused create, an incomplete or unconfirmed new directory may
remain; no automatic cleanup, overwriting or publication is permitted.
Only a returned verified digest reviewed independently by the owner
identifies a successfully created version. Tests use actual separate
synthetic CLI create, revise, inspect, chain and collision/tamper
refusal, confirming old asset fingerprints remain exact.

## Export a reviewed version for an offline handoff

The separate create-only export command packages one exact reviewed
starter/revision into a **plaintext** ZIP file in a different existing
owner-owned private 0700 directory. Select the destination deliberately:
it must be outside and not nested with the source workspace, outside
ordinary runtime data or the source checkout. It is not created by
this command. Retain the exact version's independently reviewed
manifest SHA-256 from create/revise/inspect.

```sh
python -m projects.workspace export \
  --root /private/project-workspace --project-id demo-site-v2 \
  --expect-manifest-sha256 <reviewed-version-sha256> \
  --export-root /private/project-exports --confirm-plaintext-export
```

The command verifies the existing complete starter/revision and
manifest against the exact digest, reconstructs the fixed generated
content, and packages only those captured verified bytes. It writes
`demo-site-v2.zip` exclusively as a private 0600 regular file, verifies
the written bytes, and synchronizes file/destination directory.
No overwrite, traversal, extra file, private source discovery,
symlink/hardlink alias, existing output or unexpected manifest is
accepted. A second export of the same version requires another
approved private destination: the deterministic filename and bytes
are identical, so an existing archive is never overwritten.

The ZIP has exactly five flat members: `README.md`, `draft.json`,
`index.html`, `manifest.json`, `styles.css`, in sorted order, fixed
ZIP metadata and stored (not compressed) bytes. Maximum archive size
is 5 × 16 KiB + 4 KiB; the source asset limits still apply. The report
contains archive filename, size, archive SHA-256, exact version manifest
digest and explicit `plaintext:true`, `transferred:false`,
`published:false`, `executed:false`, `agent_execution_enabled:false`.
No raw title/description or filesystem path is printed. The archive is
**not encrypted** and includes the reviewed private draft; inspect
contents before any separately approved transfer. If a failed export
leaves an incomplete file, do not treat it as verified; no automatic
cleanup or replacement is performed.

On the authorized recipient device, compare the transferred archive's
SHA-256 with the independently retained value (for example
`sha256sum demo-site-v2.zip` on a suitable local computer). A checksum
is not a signature, hosting authorization or proof of who received it.
The test independently checks exact member allowlist, fixed metadata,
sizes, CRC, manifest digest and per-file hashes before extracting only
those known constant names into a synthetic directory. No general
archive importer, extraction service, browser launch, network upload,
application execution, hosting or public publication is provided.
The owner may subsequently review/open the verified local static
draft on a trusted device; delivery to a tablet or iPhone, cloud
sharing and hosting remain separate user-approved actions.

## Structured local business-page draft and precise field edit

The same offline CLI now accepts a second, bounded draft shape for a
responsive service-business page. The old two-string draft, its bytes,
manifest and export contract are unchanged. This is a fixed static
template, not an arbitrary AI-generated executable, store, live site,
or published customer project. Keep real client data out unless the
owner separately approves its use. A model's proposed text can be
manually reviewed and converted to this exact schema before creation.

Synthetic example on stdin for the existing `create --confirm-create`
action:

```json
{
  "kind": "business-v1",
  "title": "Студия Пример",
  "description": "Концепции и макеты для небольших проектов",
  "services": [
    {"name": "Консультация", "description": "Обсуждение идеи"},
    {"name": "Эскиз", "description": "Локальный черновик дизайна"}
  ],
  "about": "Демонстрационная страница",
  "contact": "Контакт будет добавлен после согласования"
}
```

Fields are plain single-line strings: title 100, description and about
180, contact 100; one to three service cards, name 80 and description
160 Unicode code points each. Strict JSON, escaping, combined request
and asset byte limits remain in force. No user-provided raw HTML, CSS,
URL destinations, files, scripts, form, real checkout, analytics or
external assets. Contact text is displayed as plaintext with an
explicit unavailable channel; no contact is contacted. The page has a
semantic navigation bar with fixed local anchors, hero, responsive
service cards, about section, contact placeholder and a draft banner.
`inspect` reconstructs and byte-verifies all five files, including the
static template and reviewed manifest. Business projects have manifest
kind `k01-local-business-site` and verified status
`verified_business_site`.

For a precise field edit, submit one reviewed explicit operation
instead of replacing the entire draft. For example, with a private
approved root and exact prior manifest digest:

```sh
printf '%s' '{"field":"service-2-description","value":"Новый проверенный текст"}' |
python -m projects.workspace edit \
  --root /private/project-workspace --prior-project-id demo-site \
  --expect-prior-manifest-sha256 <reviewed-prior-sha256> \
  --project-id demo-site-v2 --confirm-edit
```

Allowed fields: `title`, `description`, `about`, `contact`,
`service-1-name` through `service-3-name` and corresponding
`service-N-description`, where the selected service already exists.
Unknown fields, missing services, arbitrary paths, invalid values,
identical no-ops, and legacy starter field-edit attempts are refused.
All data other than the selected field is preserved; original verified
assets are not overwritten. The new project has a distinct ID and
manifest linking the exact prior digest, and the same reviewed
inspect/export steps apply. No natural-language edit execution,
automatic code modification, or new runtime tool permissions are
enabled. On a trusted device, the exported ZIP's local index.html is
the preview; actual physical Safari/iPhone rendering and customer
publication require separate verification/approval.

The browser-only WORK business-v1 ZIP handoff is an independent,
fresh format-1 static draft with the constant safe ID
`k01-business-site`, verified byte-identical to this CLI's fixed
create/export assets and archive format for that ID. It does not
create a workspace directory or link prior revisions; format-2
lineage, inspected project directories and precise field edit
commands remain separately controlled CLI operations. See
[PROJECT_DRAFT_UI.md](PROJECT_DRAFT_UI.md) for user-initiated
browser export and device limitations.
