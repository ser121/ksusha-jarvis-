# Deterministic owner-selected AGENT plan drafts

This increment validates an explicitly supplied structured plan. It does
not generate plans from natural language, run a model, open a queue or
memory store, create tasks, execute tools, schedule work, or grant new
permissions. The existing individual task API is unchanged.

## Usage

Owner-authenticated `POST /agent/plans/preview` accepts strict JSON
(`application/json`, identity encoding, max 24 KiB, 15-second stream
deadline). The local equivalent is `python -m agent.plans < plan.json`.
Both accept the same contract, for example:

```json
{
  "format_version": 1,
  "plan_id": "05afed1b-83e4-4ba2-a034-53085415b17a",
  "steps": [
    {
      "id": "clock",
      "tool": "clock.now",
      "arguments": {},
      "due_at": "2027-01-15T10:00:00+03:00",
      "priority": 1,
      "predecessor_ids": []
    },
    {
      "id": "search",
      "tool": "memory.search_count",
      "arguments": {"query": "synthetic example"},
      "due_at": "2027-01-15T07:05:00Z",
      "priority": 0,
      "predecessor_ids": ["clock"]
    }
  ]
}
```

* Format version 1, exactly one canonical owner-supplied plan UUID, one to eight steps;
  each step has unique stable 1–32-character lowercase ASCII identifier
  starting with a letter. Exactly the listed fields are accepted.
* Only `clock.now` and `memory.search_count` are allowed. The existing
  registry validates argument shape; search queries are trimmed, bounded
  to 160 characters and 640 UTF-8 bytes, and reject controls. No shell,
  model, provider, path, arbitrary URL, reminder or external command.
* Priority is a strict integer 0–2, not a string or boolean. Each step
  needs an explicit ISO 8601 date/time with timezone; it is normalized
  to UTC microseconds. No implicit current time, relative scheduler
  instruction or automatic clock lookup. Past times are valid drafts;
  due time is an earliest eligibility constraint, not a deadline.
* Predecessor ids must name distinct steps in the same plan, exclude
  self and form an acyclic directed graph. No dependencies on unrelated
  real queued task IDs and no data/result substitutions.
* The preview returns canonical steps sorted by ID, a deterministic
  topological order (lexical tie-breaker), and an earliest possible
  eligibility timestamp for each step based on its due time and its
  transitive predecessors' due times. This is a lower bound, not an
  execution order guarantee, a duration estimate or dependency success.
* SHA-256 covers canonical format version, plan UUID and all normalized
  step intent (including arguments, times, priority and dependency ids).
  Reordering steps/predecessors, equivalent timezone representations and
  trimmed equivalent queries yield the same digest. Changing intent
  changes the digest. The digest is **not** a signature, authorization
  token, stored idempotency record, or execution guarantee.

The response is `validated_draft`, with `enqueued:false` and
`plan_enqueue_supported:false`. It echoes the owner's own normalized
input for review, not any memory content; it is protected by owner
authentication and `Cache-Control: no-store`. Invalid input yields
fixed codes without echoing private input.

## Why plan enqueue remains unavailable

The staged v3 queue has no durable immutable plan identity or
intent ledger. Deriving deterministic task IDs alone cannot prove
that a reused plan UUID has the same exact intent, especially after
priority/dependency edits or a changed set of step ids. Comparing mutable
queue rows is ambiguous and can falsely accept or duplicate a plan.

A future separate explicitly approved, staged schema must bind a plan
UUID to an immutable exact intent digest and a complete task mapping in
the same SQLite transaction. It must atomically insert all eligible
tasks/dependencies or none, reject conflicts without silent retry,
enforce graph limits, and support verified backup/restore and concurrent
owner confirmations. No such schema or plan enqueue operation is
created by this increment. No worker deployment or production change is
authorized by a validated draft.
