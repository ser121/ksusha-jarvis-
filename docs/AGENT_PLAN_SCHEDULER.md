# Explicit finite local scheduler for staged AGENT v5

This optional operator CLI is separate from the ordinary v3 worker,
the one-shot staged plan runner and the default-off HTTP bridge.
It is not a permanent service, automatic startup mechanism, mobile
notification channel, model-driven agent, or production deployment.
It never creates a database, stages a plan, activates one, resolves an
interruption, retries a failed/running claim, or invokes a remote tool.

Only on an authorized isolated local POSIX environment, with an existing
private verified standalone v5 copy and an already explicitly activated
exact plan, run:

```sh
python -m agent.plan_scheduler --queue v5-copy.db \
  --plan-id <reviewed-uuid> --intent-sha256 <reviewed-sha256> \
  --confirm-local-scheduler --interval-seconds 15 --max-ticks 8 \
  --memory-copy <verified-offline-memory.db>
```

The memory copy is required before the first tick if the reviewed plan
contains any `memory.search_count` step, including a future step. A
clock-only plan can omit it. The memory copy must be verified, private,
standalone, distinct from the plan queue and the ordinary configured
MEMORY, AGENT, SESSION, legacy and remote CORE budget stores. Configured
HTTP staged copies are also reserved, even when the bridge is disabled;
use a separate offline copy. The scheduler retains the same queue and
memory inode across its session. As with the existing staged runner,
these files and directory must be operator-owned and not concurrently
edited, replaced, or accessed through unauthorized writers.

* Each tick invokes the existing exact-plan runner for at most one due
  eligible step, using the existing durable transactional claim, due
  times, successful predecessors and deterministic priority order.
* 5–120 seconds between ticks, 1–120 ticks, and interval multiplied by
  tick count at most 3600 seconds. A monotonic deadline limits starting
  further ticks, not the duration of already-running work.
* Each tick acquires the existing nonblocking per-queue POSIX lock. No
  separate nested/persistent lock is held between ticks. Another
  authorized runner can act between ticks, but cannot replay a committed
  claim. Active-lock contention or unsafe path/alias/identity/schema
  failure refuses the session without retry.
* SIGTERM/SIGINT stops further polling after the in-progress tick
  finishes. SIGKILL may leave a running claim; restart requires fresh
  explicit local scheduler confirmation. Only queued eligible work may
  then run. Running/failed predecessors block dependents as before.
* The final local report contains only exact plan ID, tick counts,
  succeeded/failed/idle counts and whether a stop signal was observed.
  It is an aggregate of this invocation, not a durable read receipt,
  heartbeat, OS notification or guarantee of future execution.
  Inspect the existing durable staged journal for per-step state;
  explicit interruption resolution remains a separate operation.

The only tools are the existing local `clock.now` and bounded read-only
`memory.search_count` against the verified offline snapshot. No new
provider, permissions, external calls, arbitrary commands or service
installation. Production activation, deployment and service supervision
remain separate approvals. Existing v0/v2/v3 and offline v4 runtime
semantics are unchanged.
