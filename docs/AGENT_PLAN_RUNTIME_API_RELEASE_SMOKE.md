# Isolated staged-v5 owner HTTP release smoke

`scripts/agent_plan_runtime_api_release_smoke.py` is a standalone smoke
for the exact staged plan runtime API, runnable from the project root
or inside the nonroot candidate image. It accepts **only**
`--synthetic-only`, no path, host, port, account or credential input:

```sh
python - --synthetic-only < scripts/agent_plan_runtime_api_release_smoke.py
```

The future Docker candidate can run this script through stdin with the
candidate's Python entrypoint and network disabled; the script binds
only an ephemeral **127.0.0.1** socket. It uses standard-library HTTP
(no proxy or redirect) and private temporary SQLite fixtures, and
starts/stops isolated child API processes with a whitelist synthetic
environment. Inherited provider credentials, live database paths,
assistant credentials, proxy settings and runtime flags are not passed.
No real data, external network call, provider, payment, persistent
worker, or working VPS is involved.

Checks include:

* Build separate v0/v2/v3/v4/v5 fixtures and verified standalone MEMORY
  snapshot; preserve original queue and source/copy fingerprints.
* Real owner login/session and unauthenticated 401; no-store on every
  private response; no private query, argument or result in response.
* Default-off mode even when a missing path is configured; no file
  created. Observe-only mode reads exact staged metadata, rejects
  incorrect digest and all mutations.
* Confirmed mode refuses unactivated runtime, wrong digest,
  unconfirmed and cross-action confirmation; activation performs no
  tool execution and exact repeat is idempotent.
* One actual clock step, then missing memory-copy refusal **before**
  claiming. Restart with explicitly configured verified offline snapshot,
  then one memory-count step; exact aggregate owner-active literal
  count independently verified in synthetic SQLite. Future dependent
  step remains queued and terminal steps are not replayed after idle
  or API restart. Original paused intent rows remain unchanged.
* Private temporary API processes terminate; resource files are removed
  with the temporary directory. Only the fixed success marker is emitted.

The smoke exercises the explicitly enabled **staged** runtime API, not
production enablement or an always-on worker. It is not yet a mandatory
candidate verifier/manifest gate until separately integrated into the
release script and verified on the exact candidate image.

Format10 дополнительно проверяет отдельный /report в том же синтетическом
HTTP lifecycle: auth, default-off, observe, точный digest, пустой отчёт до
выполнения, stable terminal metadata/IDs только для завершённых steps,
неизменность fingerprints и повторную выдачу после restart. Отдельная marker
строка подтверждает report gate; bootstrap health ограничен monotonic 20s,
коротким HTTP timeout, никакие mutations не повторяются.
