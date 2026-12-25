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
