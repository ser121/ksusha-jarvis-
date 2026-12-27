# Explicit staged-plan runtime API bridge (candidate)

Default off. This bridge does not replace the ordinary AGENT queue,
start a worker, create a file, stage/migrate a database, activate a
plan at startup, or enable any remote/provider operation. It is for
an explicitly authorized, existing **offline** AGENT v5 runtime copy
created using the local staging workflow in [AGENT_PLAN_RUNTIME.md](AGENT_PLAN_RUNTIME.md).

Configuration (server operator only; not a caller-controlled request):

* `AGENT_PLAN_RUNTIME_MODE=disabled` (default): no configured paths are opened.
* `AGENT_PLAN_RUNTIME_MODE=observe`: owner can inspect verified metadata only.
* `AGENT_PLAN_RUNTIME_MODE=confirmed`: owner may additionally explicitly
  confirm activation and one local due eligible step per request.
* `AGENT_PLAN_RUNTIME_PATH`: separate existing private standalone v5 copy.
* `AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH`: optional separate existing
  private verified offline MEMORY snapshot for fixed-owner
  `memory.search_count`. No copy provided means that a next eligible
  memory-count step is refused before claim; it is not silently skipped.
  A configured but invalid copy makes the bridge unavailable.

The copies must be owner-controlled regular 0600 files, standalone
rollback-journal SQLite, each no larger than 64 MiB. Configured ordinary AGENT,
MEMORY, legacy, SESSION, optional durable-provider-budget paths and their
SQLite/worker companions, and the two copies' worker companions, cannot alias.
The optional offline memory snapshot must have no SQLite or worker companions;
the runtime may retain only its valid private lock companion (not a status file).
Reciprocally, explicit CORE budget staging reserves both nonempty configured
copy paths and companions even when this bridge is disabled; it does not
open or create either copy.
No caller-supplied path, query, tool, result, task ID, tick count or shell
command is accepted. Each request preflights exact v5 state and any
configured offline memory copy read-only. A process-local nonblocking
single-operation gate avoids overlapping expensive preflights; the
existing POSIX runtime lock protects execution across processes. This is
not a general reverse-proxy concurrency or rate limit.

All routes require the existing owner API key or valid owner session,
return `Cache-Control: no-store`, and reject query parameters. Use
`application/json` (identity encoding) for POST requests, with strict
JSON, 1 KiB wire limit and 15-second stream deadline. The plan UUID and
reviewed digest are in the body, not the access-log URL.

* `GET /agent/plan-runtime/capabilities`: configured mode, whether an
  exact verified copy is available, schema version, whether explicit
  confirmed mutation is available, optional memory count availability,
  and maximum run ticks (one when enabled; otherwise zero). This does
  not activate, enqueue, or execute.
* `POST /agent/plan-runtime/status`: exact body
  `{"plan_id":"<uuid>","intent_sha256":"<reviewed digest>"}`. Returns
  activation time and step/task IDs, statuses and start/finish times only.
* `POST /agent/plan-runtime/activate`: exact body
  `{"plan_id":"<uuid>","intent_sha256":"<reviewed digest>","confirm_activation":true}`.
  Separate exact confirmation; activation performs no tool execution.
* `POST /agent/plan-runtime/run-one`: exact body
  `{"plan_id":"<uuid>","intent_sha256":"<reviewed digest>","confirm_run_one":true}`.
  Separate confirmation each time; at most one due, dependency-ready step.
  Returns only task ID/status event and attempted count, not arguments
  or results. Zero attempted means no eligible step. Only the previously
  staged `clock.now` and `memory.search_count` tools can execute.

Disabled or invalid storage returns unavailable; observation-only
mutations are refused. Wrong exact intent, unactivated plan, missing
memory source and other safe runtime refusals return generic conflicts,
without paths, private query or tool result. Invalid body/confirmation
is rejected before opening the runtime. No automatic retry occurs;
a running claim after interruption remains visible. This bridge does
not add interrupted resolution or persistent service; use the existing
explicit local staged operator workflow for interruption decisions.

Ordinary v0/v2/v3 AGENT and offline v4 staging behavior is unchanged.
The v5 original intent stays immutable; execution rows are separate.
No real migration, API configuration on the working VPS, external
service, or deployment is approved by implementation or a successful
synthetic test.
