# Offline rehearsal: conversation export metadata (v1)

This is a **metadata-only local dry run**, not an importer. It has not been
validated against any actual ChatGPT export. No account access, export request,
network, URL/attachment fetch, provider, or MEMORY database write is involved.
Do not send real conversation material before the owner explicitly approves a
local transfer and its privacy/retention procedure.

The explicitly selected profile `chatgpt-conversations-tree-preview-v1`
supports a narrow JSON array of conversation objects with canonical lowercase
UUID `id`, optional equal `conversation_id`, `mapping`, and `current_node`.
Inventory validates the envelope, unique IDs, node budgets and current-node
existence, returns sorted UUIDs only (no titles or text), and does not establish
message-path validity. Treat UUIDs and the metadata output as private.

```sh
python -m memory.chat_export_preview --profile chatgpt-conversations-tree-preview-v1 --inventory < synthetic-conversations.json
python -m memory.chat_export_preview --profile chatgpt-conversations-tree-preview-v1 --select 16c64d17-9e97-4ad0-8d15-f03de0d446a0 < synthetic-conversations.json
```

Selected metadata requires one or more exact UUIDs, up to 20, and refuses
unknown/duplicate selections. It follows only `current_node` parent ancestry,
requires termination at `parent:null`, checks missing nodes/cycles/node IDs,
and reverses to root-first deterministic order (not timestamp sorting). It
returns sequence, visible user/assistant role, and UTC creation date (or null).
It never emits message text, title, raw content, source file paths, URLs,
attachments, system/developer/tool messages or analysis/commentary/non-public
recipient/explicitly hidden messages. Unsupported visible non-text/multimodal
content is refused rather than silently pretending to import it. Alternate
branches and unselected conversation bodies are not validated or imported.

Limits: strict UTF-8 JSON, 8 MiB input, duplicate JSON keys/invalid constants
refused, at most 100 conversations and 10,000 total mapping nodes, 100 text
parts and 100,000 characters per visible message. Larger or different exports
need a separately reviewed format/streaming design. Any selected invalid path
refuses the whole preview with generic error and no partial output. No actual
memory is staged or deduplicated against an existing store; a future approved
import must separately define stable provenance, privacy review, attachment
handling, collision behavior, backup/rollback and explicit write confirmation.

## Explicit private text draft (separate v1 profile)

The `memory.chat_export_draft` module is a second, offline text-only experiment,
not an import or migration. Its review command revalidates the selected paths,
requires a canonical message UUID on every selected visible message and refuses
ambiguous duplicate message IDs across the selection, and returns metadata
only with SHA-256 digests of the **exact input bytes** and canonical profile +
selection. IDs are sorted by conversation and messages stay root-first, even
if timestamps are nonmonotonic; timestamps are retained as metadata. Alternate
branches, hidden messages and tool/system/developer/analysis/commentary content
are omitted. Text parts are preserved in order only in the explicitly emitted
private draft. Attachments, URLs, author names, titles and other ancillary
metadata are never fetched; literal links already present in an ordinary text
part remain text, not an instruction to fetch them.

Use only private synthetic fixtures until the owner explicitly approves actual
transfer. Review first; independently verify the expected selection digest
against the exact file and selected IDs. A reviewed digest is an integrity
binding, not proof of legal consent, identity, or confidentiality.

```sh
python -m memory.chat_export_draft --profile chatgpt-conversations-private-text-draft-v1 \
  --select 16c64d17-9e97-4ad0-8d15-f03de0d446a0 --review < synthetic-conversations.json
# Only after independent review, supply the reviewed 64-hex selection_sha256:
python -m memory.chat_export_draft --profile chatgpt-conversations-private-text-draft-v1 \
  --select 16c64d17-9e97-4ad0-8d15-f03de0d446a0 --emit-private-draft \
  --expected-digest REVIEWED_SELECTION_SHA256 --confirm-plaintext < synthetic-conversations.json
```

**The second command prints private plaintext bytes to stdout.** Do not run it
in a shared/logged terminal or redirect output to a shared destination. The
module never chooses a file destination, writes a database, reserves an attempt,
or calls any external service. No output is emitted on failed validation,
missing confirmation, mismatched digest, changed input (including unselected
bytes), or unknown selected IDs. The 8 MiB input/output cap and existing preview
limits apply. SHA-256 digests and metadata are themselves private. The draft's
source conversation/message UUIDs support later deduplication design, but no
existing database is consulted, and no collision resolution, merge, or import
is implemented. Actual ChatGPT export compatibility remains unverified.

### Isolated release smoke

`python - --synthetic-only < scripts/chat_export_release_smoke.py` runs the
actual offline CLI implementations through bounded subprocesses in a private
`/tmp` directory, with a whitelisted synthetic environment and explicit
socket/SQLite refusal. The exact receipt is only
`K-01 offline synthetic conversation preview/private text draft: OK`.
It checks inventory/selection, independently computed review digest, canonical
private text draft bytes with source IDs (not displayed in the receipt),
tamper/confirmation/selection/unsupported-content/duplicate refusal and an
unchanged sentinel file. It is designed for nonroot, network-none, read-only
candidate containers with writable `/tmp`; passing does not verify actual
history compatibility or database import, neither of which has been attempted.

## Isolated create-only staging rehearsal

`memory.chat_export_stage` accepts canonical **private draft bytes** from the
preceding explicit emit mode, and an independently reviewed SHA-256 of those
exact draft bytes (different from the selection digest). Do not use real history
until separately approved. The preflight validates exact fields, profile,
provenance UUIDs, unique ordered conversations and message sequences, public
roles, canonical UTC dates, reconstructed selection digest and canonical UTF-8
JSON. The 8 MiB draft cap, 1,000-record cap and existing MEMORY editable content
limit (16 KiB per encoded record) apply; oversized messages are refused rather
than truncated. The input/selection digest carried inside the draft is not proof
of origin; this step cannot independently verify the original export.

```sh
python -m memory.chat_export_stage --preflight --expected-draft-sha256 REVIEWED_DRAFT_SHA256 < synthetic-private-draft.json
# Only after review, explicit confirmation, and creation of a private 0700 directory:
python -m memory.chat_export_stage --stage-new /tmp/PRIVATE_DIR/new-stage.db \
  --expected-draft-sha256 REVIEWED_DRAFT_SHA256 --confirm-isolated-stage < synthetic-private-draft.json
```

Preflight creates no file. Stage creates a new, standalone v1 SQLite MEMORY
copy only at a canonical absolute path outside the repository in a same-owner
0700 directory. Existing files/symlinks, sidecars and configured ordinary
MEMORY/legacy/SESSION/AGENT/budget/staged-runtime paths/aliases are refused.
Records use the dedicated `chat_export_staged` profile (default owner profile
remains empty), `conversation_note` and `chat_export_staged_reviewed_draft`,
with stable source-ref conversation/message UUIDs and the review digests.
The copy builds in a temporary private sibling directory, verifies exact rows,
SQLite integrity and counts, and uses an atomic create-only link to publish its
0600 standalone file. A handled mid-write failure cleans only that temporary
copy; it never exposes partial target data. A process kill can leave a private
scratch directory and sudden-power-loss durability is not verified. The file
contains private plaintext; it is not encrypted by this module. No source path,
text, or database content appears in the count-only receipt. No live merge,
activation, overwrite or provider use exists. The existing schema does not
provide a source-ref unique constraint across future merges; deduplication is
validated only within the reviewed draft. An approved future integration must
verify origin and design collision resolution, backup/rollback, permissions,
retention/deletion, and explicit live admission separately.

### Isolated staging and recovery release smoke

`python - --synthetic-only < scripts/chat_export_stage_release_smoke.py`
exercises generated synthetic history through review, explicitly confirmed
private draft, independent exact draft digest, metadata preflight, create-only
staging and separately verified memory-only backup/restore. The receipt is
`K-01 offline synthetic private chat stage/backup/restore: OK`.
Subprocesses use whitelisted synthetic paths in a fixed private `/tmp`
directory, deny outbound socket connections and deny SQLite access outside
that directory or to the configured protected stores/companions. The smoke
compares exact staged provenance, text, timestamps, profile scope and review
digests in memory; the default owner profile remains empty. It verifies source
and backup fingerprints unchanged, restored manifest/database bytes, protected
path/overwrite/confirmation/digest refusal and injected mid-write failure
without partial publication. It is designed for nonroot, network-none,
read-only containers with writable `/tmp`. It neither reads actual history
nor verifies origin, live merge, activation, real recovery or provider access.

## Read-only reconciliation of two isolated staged copies

`memory.chat_export_reconcile` is a narrow **count-only preflight**, not a
merge tool. It supports two already existing separate v1 SQLite staged chat
copies in distinct regular 0600 files (single hardlink, owner-controlled 0700
parents, canonical absolute paths outside the repository), both reviewed by
SHA-256 and explicitly confirmed to be offline. It refuses configured ordinary
MEMORY/legacy/SESSION/AGENT/budget/staged-runtime stores and companions, aliases,
missing files or sidecars, and never opens ordinary configured storage.

```sh
python -m memory.chat_export_reconcile --source /tmp/PRIVATE/source.db \
  --target /tmp/PRIVATE/target.db --source-sha256 REVIEWED_SOURCE_SHA256 \
  --target-sha256 REVIEWED_TARGET_SHA256 --confirm-offline-copies
```

The supported target is deliberately another isolated `chat_export_staged`
copy, **not ordinary owner MEMORY**. Any ordinary item, unexpected profile,
missing/duplicate source UUID, invalid or ambiguous record, inconsistent
provenance, unsupported schema, noncanonical/oversized content, or failed
fingerprint causes a generic whole-operation refusal without partial counts.
Older mixed/merged copies and drafts whose selection included empty
conversations cannot reconstruct the exact draft; they are unsupported.

Each copy is opened via SQLite `mode=ro&immutable=1`, query-only, with
trusted-schema disabled, file/row/field/SQLite progress bounds and pre/post
SHA-256+inode/metadata checks. The module reconstructs the canonical private
text draft internally from its exact staged records and verifies the stored
input/selection/draft provenance binding. It compares unique source message
UUIDs, source conversation UUIDs and the exact canonical content/provenance
digest. `new` means the source message UUID is absent from the valid target
staged provenance; `identical` requires the same conversation and digest;
`conflicting` means the UUID exists with changed conversation, content **or
reviewed provenance**. The same text from a different reviewed draft may
therefore conservatively conflict. Valid output includes only aggregate
`new`, `identical`, `conflicting`, `malformed` (zero on a valid comparison),
source/target counts and false flags for origin verification, writes and live
merge. Invalid inputs return no counts, text, paths, or digests. No semantic
matching or collision resolution is attempted.

The operator must keep both private copies quiescent; immutable SQLite does
not lock out an unauthorized concurrent writer. Fingerprints detect changes
observed across the operation, not a guarantee against a malicious same-user
race. This protocol verifies internal consistency with reviewed byte digests,
not the actual ChatGPT export origin or legal consent. No real history has been
used, and no existing database is written, imported, merged, or activated.
Any future live merge would need separately approved provenance uniqueness,
conflict review, retention/privacy, backup/rollback and migration policy.

## Offline union manifest: intentionally no database materialization

The currently supported staged v1 copy reconstructs **one exact original
reviewed draft** from its dedicated-profile rows. Combining different original
drafts into that schema would invalidate the single input/selection/draft hash
binding. Inventing a new original selection digest, erasing provenance, or
silently dropping conflicting records is not safe. Even when the exact rows
are identical, another database is unnecessary. Thus `memory.chat_export_union`
is an intentionally read-only, count/hash-only union preflight; it has no output
path, file creation, database mutation, merge, or activation operation.

```sh
python -m memory.chat_export_union --left /tmp/PRIVATE/source.db \
  --right /tmp/PRIVATE/target.db --left-sha256 REVIEWED_LEFT_SHA256 \
  --right-sha256 REVIEWED_RIGHT_SHA256 --confirm-offline-union-preflight
```

Both existing files must independently satisfy the preceding strict staged
reconciliation validation and explicit byte SHA-256 review. It rejects
ordinary/mixed/unsupported copies, aliases, sidecars, malformed provenance and
all conflicts. Shared source message UUIDs are deduplicated **only** when the
source conversation UUID and exact content/provenance digest agree. It also
refuses divergent branches of a shared conversation, even with no shared
message IDs, rather than inventing message sequence relationships. Bounds are
those of the existing reconciliation (up to 1,000 records and 32 MiB per copy,
2,000 union records total). It checks both fingerprints before and after the
operation; the operator must keep the private offline copies quiescent.

The canonical in-memory union manifest binds the two reviewed copy SHA-256s
(sorted) and sorted source message/conversation UUIDs with per-record exact
content/provenance digests. Only its SHA-256 and aggregate counts are returned;
the hash is order-independent for swapping left/right. No source path, UUID,
text, provenance record or raw manifest is printed. The receipt always marks
`materialization_supported=false`, `writes_performed=false`,
`source_origin_verified=false`, `live_merge_performed=false`. For distinct
nonconflicting drafts `requires_multi_draft_schema=true`; for identical copies
no materialization is necessary. A conflict or invalid input refuses the whole
preflight without a manifest or partial result.

A future separately reviewed migration must represent original draft identities
and their immutable digest bindings independently (e.g. a provenance ledger
and explicit source-record association), define collision/branch review,
retention, authorization, backup/rollback and exact source reconstruction for
each draft. No live merge is authorized by this preflight, and it cannot verify
real export origin or consent. Only synthetic history has been tested.

### Isolated reconciliation/union release smoke

`python - --synthetic-only < scripts/chat_export_reconcile_release_smoke.py`
runs actual synthetic private draft review/emission and creates four separate
private dedicated-profile stages plus one byte-identical copy in a fixed
private `/tmp` directory. It verifies exact reconciliation counts for identical,
disjoint and conflicting reviewed provenance, independently computes the
canonical union manifest hash from the synthetic draft record bindings, checks
order invariance and identical deduplication, and refuses changed/shared
provenance, divergent conversation branches, aliases, wrong digests, missing
confirmation, ordinary configured storage and an output path.

The only receipt is `K-01 offline synthetic chat reconciliation/read-only union: OK`.
Subprocesses have a whitelisted synthetic environment, outbound socket connect
refusal and SQLite confinement to the isolated temporary paths. Comparison
connections must use an immutable read-only URI. Fingerprints of all generated
stages and the ordinary-store sentinel are unchanged after comparison; no
union materialization exists. This is designed for nonroot, network-none,
read-only candidate containers with writable `/tmp`, and uses no real export,
provider, production merge, or activation.

## Candidate metadata-only multi-draft provenance ledger

`memory.chat_export_provenance_ledger` is a separate **private metadata artifact**
prototype, not a SQLite schema or an importer. It addresses the previous union
manifest's deliberate absence of original-draft group mappings: two independently
reviewed quiescent isolated v1 stage copies can be represented as separate
original-draft groups, without creating an invalid mixed v1 copy or fabricating
one source selection digest.

```sh
python -m memory.chat_export_provenance_ledger --left /tmp/PRIVATE/source.db \
  --right /tmp/PRIVATE/target.db --left-sha256 REVIEWED_LEFT_SHA256 \
  --right-sha256 REVIEWED_RIGHT_SHA256 --confirm-offline-copies --review
# Only after independent review of artifact_sha256 and explicit private metadata approval:
python -m memory.chat_export_provenance_ledger --left /tmp/PRIVATE/source.db \
  --right /tmp/PRIVATE/target.db --left-sha256 REVIEWED_LEFT_SHA256 \
  --right-sha256 REVIEWED_RIGHT_SHA256 --confirm-offline-copies \
  --emit-private-ledger --expected-artifact-sha256 REVIEWED_ARTIFACT_SHA256 \
  --confirm-private-identifiers
```

Both copies reuse strict reconciliation validation, exact reconstruction of
each original private draft in process, immutable read-only SQLite checks,
protected-path and alias/sidecar refusal and pre/post fingerprint checks. They
must remain quiescent; no locking guarantee against another same-user process.
The artifact is bounded to 1 MiB and up to 2,000 source records. Canonical
encoding/sort order is identical under swapping the two inputs. The review
prints only counts and artifact SHA-256, never per-source identifiers. Explicit
emit requires the independently reviewed exact artifact SHA-256 and separate
confirmation of the privately identifying metadata. It prints canonical UTF-8
JSON bytes to stdout only, with no automatic file destination.

Each original draft group retains original export input SHA-256, selection
SHA-256, reviewed draft SHA-256, reviewed stage-copy SHA-256 list and exact
source message/conversation UUID mapping with canonical content/provenance
hash per record. Same-original-draft identical copies deduplicate exact rows,
while retaining both reviewed copy hash entries (including repeated equal hash).
Different original drafts retain separate groups. Shared message UUID or shared
conversation whose exact record mapping disagrees refuses; no guessed merge or
branch sequencing. Raw message text, titles, author names, attachments and
source paths are not emitted. The output's UUIDs/digests are still **private**;
do not print them in a shared/logged terminal or publish them. Internal record
hashing does not prove actual export origin or consent.

A future separately approved runtime v2 needs an immutable original-draft
ledger table keyed by each reviewed draft SHA, copy observations and explicit
record-to-draft membership, a unique source-message identity constraint and
conflict/branch/retention policy, transactional migration with verified
backup/rollback, and reconstruction/validation of each original draft
independently. The metadata artifact provides a precise contract for those
relationships, but contains no message text and is insufficient to reconstruct
or import actual history by itself. This prototype creates no database/table,
performs no migration/materialization/merge/activation, and has tested synthetic
inputs only. All such future actions require separate owner approval.
