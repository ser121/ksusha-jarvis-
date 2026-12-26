# Heritage — implementation roadmap (design only)

Baseline: #134 `b9b84dcd2717ac5b8ab7e385f368d62e6ca1d9b6`. Review of the existing [local dry-run contract](HERITAGE_LOCAL_DRY_RUN_CONTRACT.md) and synthetic source copies through #127; the later baseline is identified by its published changes, not a local execution of the #134 importer. No personal history/files were accessed, exported, imported or published. No implementation or execution of a new import is authorized by this specification.

## Existing integration points and limits

| Existing module | Reuse | Gap / mandatory boundary |
|---|---|---|
| `memory.chat_export_preview` | `read_export`, `index_conversations`, `current_path`, `visible_metadata`, `preview` | Bounded JSON parse and selected text validation occur even with metadata-only output. Do not equate no text output with no text processing. Current branch only; unsupported selected content refuses the batch. |
| `memory.chat_export_draft` | strict `canonical`, `review`, `prepare`, `emit_private_draft` | `review` calls `prepare` and builds plaintext in memory. Gate separately from inventory. `selection_sha256` binds source bytes and selected conversation IDs, not owner approval or individual message dispositions. |
| `memory.chat_export_stage` | `preflight`, `guard_destination`, `stage_new` | Only original exact v1 draft. Separate proof of source provenance. Max 1000 messages and 16 KiB encoded row; preview and draft may admit larger content. No redacted derivative masquerading as original. |
| `memory.chat_export_reconcile` | read-only `path_identity`, `fingerprint`, `inventory`, `row_projection` | Exact original single draft only. Empty selected conversations are lost in row reconstruction; mixed empty/nonempty batch must not claim stage/reconcile compatibility until explicit accounting exists. |
| `memory.chat_export_union`, `memory.chat_export_provenance_ledger` | Existing read-only preflight and provenance review | Keep `materialization_supported:false`; don't duplicate union/ledger or activate merge. |
| HUMANIZATION, MEMORY review | Owner-reviewed proposal and separate bounded style profile | Historical text is not an instruction, consent, fact verification, new permissions or a personality transfer. No inference or remote model calls. |

## Future gated work

1. Generic strict manifest schema only: bounded 1 MiB bytes and canonical serialization, fixed enums/fields, reject duplicate/unknown fields and invalid counts. Separate `selection_intent` binding, `selected_rows_sha256` exact private tuple (source IDs, ordinal, role, time, content digest), original draft digest and derivative lineage. A scope-receipt digest references independently checked approval, never proves it. A synthetic verifier must test owner scope, purpose, exact artifact, destination, retention, version, expiry and revocation. No actual file or account access.
2. Inventory vs text: only an explicit approved processing scope permits even metadata-only parse of a selected export. No draft preparation before separate text-review consent. Pre/post exact source fingerprints and selection binding; stale or missing inputs refuse or leave unknown. Do not infer consent from a manifest flag. Respect narrower downstream limits, refuse 0-eligible materialization, account for empty groups explicitly without changing source digest.
3. Provenance: original input and derived manifest immutable and separate. Exactly one disposition per selected message (`retain-reviewed`, `redact-reviewed`, `exclude`, `defer`). Retain requires exact content; redact requires exact separately approved derived bytes, transform/version and lineage; exclude/defer have no content. Separate original and derived sequence. Current stage does not verify redaction lineage; derivative materialization remains unsupported. Avoid silent truncation, automatic extraction and embeddings.
4. Future isolated read-only dry-run only: no files written, no socket/network, no provider, no ordinary target/live merge, enforce with external sandbox/sentinel snapshots. Fixed safe diagnostics with no private IDs or paths. Receipt reports `schema_valid`, `binding_verified`, `consent_scope_checked`, `redaction_binding_verified`, known counts/unknowns/conflicts, `source_origin_verified:false`, `materialization_supported:false`, `writes_performed:false`, `network_calls:false`, `provider_called:false`, `activation_performed:false`. Self-reported flags need independent verification.
5. Separately approved synthetic write rehearsal only after the above. Existing v1 stage creates a temporary private SQLite, verifies rows, fsyncs file, atomic link (no replace). Atomic link alone does not establish parent-directory durability. Crash before link leaves no destination but may leave a temporary file; after link and before cleanup target may have two hardlinks, which reconcile refuses; after cleanup but before receipt outcome is uncertain. Stop without automatic retry/deletion/cleanup and inspect only with explicit authorization. Independent exact input→rows→restored-new-copy equality, protected-store fingerprints, exact receipt. Redacted/subset/multi-draft and live merge remain unsupported until separate schema and review. No recovery over live data.

## Synthetic acceptance matrix

- Invalid version/shape, duplicates, nonfinite JSON, oversize/depth/node/row bounds, invalid timestamps or arithmetic. Fixed refusal without echo or write.
- Selected path cycles/missing/unsupported form; hidden/system/tool filtered; unselected/missing export parts not counted as reviewed; metadata output does not imply no plaintext parse.
- Missing/expired/revoked approval, forged approval flag, switched target, altered fields/bytes/selection/manifest. No positive binding result or automatic retry.
- Altered source IDs, changed payload, retain mismatch, original-vs-derived hash confusion, omitted disposition, duplicate/conflict, payload attached to exclude/defer; refuse and preserve original.
- Empty selection and mixed empty/nonempty, 1001 rows or encoded row exceeding 16 KiB; block stage, no truncation or arbitrary totals.
- Source changed between checks, path alias/symlink/hardlink, sidecars, timeout/kill, network/write attempt; protected sentinel unchanged. Existing reconcile/union must not become a writer.
- Future synthetic staging interruptions before/after each write and link, concurrent destination creation, fsync failure, missing receipt; no partial success, overwrite or automatic cleanup, restore only into a new synthetic copy.
- Future owner UI exact approved selection; stale approval invalidated on hide/logout/navigation, no duplicate POST and no private text in localStorage. Physical mobile only after authorized real environment test.

## Honest completeness

`account_history_total:null` and `history_coverage:null` until an independently confirmed full inventory exists. Accepted export inventory is not total account history. Unknown/unexamined data cannot be counted. For a valid selected batch, `selected_eligible_text = retain + redact + exclude + defer`; `reviewed_payload = retain + redact`; ratio is only reviewed/eligible selection where denominator >0 and exact bindings confirmed, otherwise null. Synthetic illustration: 4 eligible, 1 in each disposition: 2/4 = 50% of selected payload, not 50% of history or identity. `materialized_verified_count` and `restored_verified_count` remain null until real corresponding verification; no transfer is performed. Quality and independent CORE remain separate.

This roadmap records source-based design gaps, not completed features or test results. Real account history, files, personal records, provider and VPS remain out of scope. Future work only synthetic and with explicit gates.
