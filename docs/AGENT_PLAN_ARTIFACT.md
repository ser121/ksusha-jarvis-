# Reviewed plan artifact: PWA → offline operator

The existing authenticated PWA draft preview validates explicit owner
steps and independently recomputes the SHA-256 of the canonical
normalized plan. After a successful preview, the owner can explicitly
press **Скачать проверенный черновик**. This creates a local browser
download only; it sends no new request, stores nothing automatically,
and does not enqueue, stage or execute a plan. Editing or closing the
draft invalidates the previously verified download control.

The file contains the reviewed plan, including entered memory query
text if present. Keep it private; do not share it or upload it to
unapproved services. The SHA-256 is an integrity check, **not** a
signature, ownership proof or authorization. Independently retain the
reviewed digest shown in the PWA; do not obtain the expected digest
solely from the same untrusted file.

## Format and exact offline verification

An artifact is bounded canonical ASCII JSON (sorted keys, compact
separators, escaped Unicode, exactly one final LF), at most 24 KiB +
512 bytes. Exactly four fields are allowed:

* `artifact_version`: integer 1
* `kind`: `k01-plan-draft`
* `intent_sha256`: canonical lowercase SHA-256 of normalized draft
* `draft`: the existing canonical format-1 plan, 1–8 allowed read-only
  steps, exact step identities, normalized UTC due times, priorities and
  in-plan DAG.

The offline tool reads **only bounded stdin bytes**, writes only
stdout/stderr, and accepts no filesystem path argument or automatic
storage lookup. It rejects duplicate keys, nonfinite values, malformed
Unicode, noncanonical bytes, unsupported fields, changed intent/digest,
or a mismatch with the independently supplied reviewed digest.

On the authorized offline operator environment:

```sh
python -m agent.plan_artifact verify --expect-digest <reviewed-sha256> < k01-plan-<uuid>.json
```

This returns fixed safe metadata (verified plan ID, digest, step count,
`enqueued:false`, `execution_enabled:false`), not query contents. To
obtain the private canonical draft bytes for the **separate existing**
explicit offline staging workflow:

```sh
python -m agent.plan_artifact unpack --expect-digest <reviewed-sha256> < k01-plan-<uuid>.json
```

Unpack prints the canonical draft, which can include private query text.
Redirect or pipe it only in a private authorized local environment.
The artifact tool does not write an output file, discover a queue,
stage anything, grant permissions, or invoke the plan ledger. A separate
explicit staging confirmation with the same exact reviewed digest is
still required; see [AGENT_PLAN_LEDGER.md](AGENT_PLAN_LEDGER.md).
The PWA does not expose that operation over HTTP.

For a reviewed local draft without PWA, the equivalent pure byte export
is `python -m agent.plan_artifact export --expect-digest <reviewed-sha256> < plan.json`.
Both browser and local export use the same canonical envelope. No
provider, external tools, automatic activation, working VPS or purchase
is involved.


## Synthetic release smoke

From the repository root, run
`python scripts/agent_plan_artifact_release_smoke.py`. The standalone
smoke can also be supplied as a read-only script to an isolated
candidate image whose working directory contains the application modules.
It invokes the actual CLI subprocesses with a whitelist-only environment
and stdin fixtures containing Cyrillic and emoji; compares the output to
independent fixed canonical hashes; checks exact metadata, tamper and
bounds refusal; and checks nonexistent and existing synthetic store paths
remain unchanged. This test neither runs a worker nor contacts a provider.
A passing result is not proof of actual staging, physical iPhone operation,
or production readiness.

Invalid or missing CLI arguments return the fixed code
`invalid_cli_arguments` without echoing caller-supplied values, paths or
private text. Ambiguous abbreviated options are refused. This does not
remove private draft contents from intentional export/unpack stdout or from
a caller's own shell history; handle them privately.

For format11 isolated smoke, pipe committed script into image Python with
`--synthetic-only`; it uses a private temporary directory explicitly under
`/tmp`, a fixed synthetic plan/digest and whitelisted child environment.
Invalid CLI arguments produce a fixed local refusal without echoing paths,
private values or unsupported flag text. No queue is created or opened.
