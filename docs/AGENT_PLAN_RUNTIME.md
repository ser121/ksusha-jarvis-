# Explicit staged v5 local plan runtime (candidate)

This is a distinct, bounded local plan-specific runner, not the ordinary
AGENT worker/API, persistent service, or production deployment.
Use only verified synthetic or explicitly authorized **offline copies**.

1. Prepare an offline v4 ledger with the reviewed, paused plan using the
   existing v4 staging and exact enqueue confirmation.
2. Stage into an exclusively new private path:
   `python -m agent.queue_controls --plan-runtime --source v4-copy.db --staging v5-copy.db`.
   Earlier v0/v2/v3/v4 files are unchanged. The configured runtime AGENT,
   MEMORY, legacy, SESSION and optionally configured durable provider budget
   files (including SQLite companions) are never accepted as v5 runtime
   files; the budget is not read, opened or reset. v5 cannot be opened by the ordinary TaskStore/API/worker.
3. Inspect the exact plan identity and digest from the v4 preview:
   `python -m agent.plan_runtime --queue v5-copy.db --plan-id <uuid> --intent-sha256 <digest> inspect`.
4. Explicitly activate that reviewed plan:
   `python -m agent.plan_runtime --queue v5-copy.db --plan-id <uuid> --intent-sha256 <digest> activate --confirm-activation`.
   Activation alone performs no work. Exact reactivation is idempotent.
5. Separately and explicitly run a bounded batch:
   `python -m agent.plan_runtime --queue v5-copy.db --plan-id <uuid> --intent-sha256 <digest> run --confirm-local-run --max-ticks 8`.
   Each tick claims at most one due eligible step. No timer, infinite
   loop, service installation or automatic restart is provided.
   For memory-count steps use `--memory-copy <verified-offline-memory.db>`
   with a private standalone rollback-journal snapshot that is not any
   configured runtime database or the plan queue. The read-only count
   searches only active fixed-owner `sergio` records with all escaped
   literal terms, up to 100 matches; no private text is returned. A
   bounded query refuses oversized owner rows and exhausted work budget.
   If a memory step is next and no explicit memory source was supplied,
   the runner refuses before claiming it. It does not silently skip it.
6. Renew explicit run confirmation to continue queued eligible work
   after a process exit. Never automatically retry a running or failed
   step. Inspect shows exact running task ID and start timestamp if
   interrupted. Only after independently confirming the worker stopped,
   and after at least fifteen minutes:
   `python -m agent.plan_runtime --queue v5-copy.db --plan-id <uuid> --intent-sha256 <digest> resolve-interrupted --task-id <id> --started-at <exact-timestamp> --confirm-worker-stopped`.
   This records terminal failure; no retry or reschedule.

## Intent vs actual execution

The v5 original intent task table is a renamed **immutable paused queue
copy**. Original plan UUID, digest, validated arguments, due times,
priority, UUIDv5 step mapping and dependency graph are unchanged. Old
cached v4 writers cannot access the renamed tables; insert/update/delete
guards also freeze the intent tables. No plan is added or edited after
v5 staging. An immutable activation record binds the existing digest.
Actual execution lives in a separate durable table keyed by exactly the
same task IDs. A staged but unactivated plan has no execution rows.

The plan-specific runtime alone claims activated, queued, due tasks whose
predecessors actually succeeded, using priority, due time, then step ID
as deterministic tie-breakers. The local POSIX lock prevents competing
runners; SQLite atomically claims running before calling the existing
safe tools `clock.now` and `memory.search_count`. No model, network,
shell, arbitrary commands, provider calls, external messages, reminders,
or real production data are required or enabled. Results are validated
against the two tool schemas; raw errors and private inputs are not
printed. Clock rollback during finishing fails closed and leaves the
running claim visible. Kill or crash after claim can leave running;
restart does not retry it. Independent eligible queued steps may still
be explicitly run; dependents of running/failed steps cannot execute.

## Recovery

Memory recovery format 6 binds schema 5, original immutable task/control/
dependency counts, plan count and **separate** activation/execution
status counts, plus file hashes. Original `agent_status_counts` still
describes the paused intent copy, not actual execution; actual outcomes
appear in `agent_plan_runtime.execution_counts`. No private payload or
mapping is duplicated in the manifest. Restore re-verifies the exact
schema, original intent, activation identities, execution transitions,
predecessor success/timestamps, and results; it never replaces existing
data. Restored running claims remain running and are never retried.
A restored activated plan still requires explicit local run confirmation.
Format 1–5 remain valid for earlier schemas and cannot masquerade as v5.

Remaining: authenticated owner UI and API integration, approved real
migration/activation, permanent service design, mobile notifications,
and separate Docker/runtime release verification. No working VPS,
main, permission, purchase, or external service is changed.
