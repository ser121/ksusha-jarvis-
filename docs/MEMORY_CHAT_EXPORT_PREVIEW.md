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
