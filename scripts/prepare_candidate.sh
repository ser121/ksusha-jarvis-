#!/usr/bin/env bash
# Build and test a candidate ONLY on a disposable GitHub-hosted runner.
# No remote Docker daemon, SSH, deployment, registry push or production secrets.
set -euo pipefail

[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted \
   && "${GITHUB_REPOSITORY:-}" == ser121/ksusha-jarvis- ]] || {
    echo "Refusing: candidate build requires the repository's GitHub-hosted runner." >&2
    exit 1
}
commit="$(git rev-parse HEAD)"
[[ "$commit" =~ ^[0-9a-f]{40}$ ]]
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
    echo "Refusing: candidate checkout is not clean." >&2
    exit 1
fi

export_dir="$PWD/candidate-output"
[[ ! -e "$export_dir" ]] || { echo "Candidate output already exists." >&2; exit 1; }
scratch="$(mktemp -d)"
name="k01-ci-$(basename "$scratch" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9-')"
volume="$name-memory"
image="k01:candidate-$commit"
d() { docker --host unix:///var/run/docker.sock "$@"; }
# Parse the separately prepared source-only frozen #125 stage template in
# quiet mode with synthetic values. No container, pull, volume or server
# operation is requested by Compose config validation.
if d compose version >/dev/null 2>&1; then
    K01_STAGE_INSTANCE=ci-template-check K01_STAGE_MEMORY_LIMIT=256m \
    K01_STAGE_CPUS=0.5 K01_STAGE_PASSWORD=k01-synthetic-check-only-password \
    K01_STAGE_SESSION_SECRET=k01-synthetic-check-only-session-secret-never-production \
        d compose -f deploy/k01-stage-125.compose.yml config --quiet
    echo "K-01 offline stage Compose configuration: syntax valid; no deployment"
else
    echo "K-01 offline stage Compose configuration: not tested (Compose unavailable)"
fi
cleanup() {
    d rm -f "$name" >/dev/null 2>&1 || true
    d rm -f "$name-worker" >/dev/null 2>&1 || true
    d rm -f "$name-plan" >/dev/null 2>&1 || true
    d rm -f "$name-budget" >/dev/null 2>&1 || true
    d rm -f "$name-plan-api" >/dev/null 2>&1 || true
    d rm -f "$name-core-readiness" >/dev/null 2>&1 || true
    d rm -f "$name-plan-artifact" >/dev/null 2>&1 || true
    d rm -f "$name-chat-export" >/dev/null 2>&1 || true
    d rm -f "$name-scheduler" >/dev/null 2>&1 || true
    d rm -f "$name-chat-stage" >/dev/null 2>&1 || true
    d rm -f "$name-text-stats" >/dev/null 2>&1 || true
    d rm -f "$name-chat-reconcile" >/dev/null 2>&1 || true
    d volume rm "$volume" >/dev/null 2>&1 || true
    rm -rf -- "$scratch"
}
trap cleanup EXIT

# Export only committed build inputs; no memory database, legacy JSON, .env,
# Git credentials, project history, or test data enter the build context.
mkdir "$scratch/context"
# The exact path allowlist is checked by tests. Export only those committed paths.
mapfile -t runtime_files < scripts/runtime-files.txt
git archive "$commit" -- Dockerfile .dockerignore "${runtime_files[@]}" \
    | tar -xf - -C "$scratch/context"
python scripts/verify_runtime_image.py --expected-context "$scratch/context" > "$scratch/runtime-hashes.json"
# Deliberate harmless untracked canaries, including source-shaped files, must
# never enter any image runtime directory or HTTP static asset tree.
printf '%s\n' 'synthetic build-context canary, not private data' > "$scratch/context/app/k01-build-canary.js"
printf '%s\n' 'synthetic build-context canary, not private data' > "$scratch/context/backend/k01_build_canary.py"
printf '%s\n' 'synthetic build-context canary, not private data' > "$scratch/context/app/k01-build-canary.json"
d build --label "org.opencontainers.image.revision=$commit" --tag "$image" "$scratch/context"
d run --rm -i --network none --read-only --user 10001 --cap-drop ALL \
    --security-opt no-new-privileges --entrypoint python "$image" \
    -c "$(cat scripts/verify_runtime_image.py)" --verify-image < "$scratch/runtime-hashes.json"
d volume create "$volume" >/dev/null

start() {
    local db=/data/k01.sqlite3 agent=/data/agent.sqlite3 sessions=/data/sessions.sqlite3
    case "${1:-v1}" in
      v1) ;;
      v2) db=/data/k01-folders.sqlite3 ;;
      v3) db=/data/k01-links.sqlite3 ;;
      v4) db=/data/k01-attachments.sqlite3 ;;
      restored) db=/data/synthetic-v3-restored/memory.sqlite3
        agent=/data/synthetic-v3-restored/agent.sqlite3
        sessions=/data/synthetic-restored-sessions.sqlite3 ;;
      restored-v4) db=/data/synthetic-v4-restored/memory.sqlite3
        agent=/data/synthetic-v4-restored/agent.sqlite3
        sessions=/data/synthetic-v4-restored-sessions.sqlite3 ;;
      agent2) db=/data/k01-attachments.sqlite3; agent=/data/agent-v2.sqlite3 ;;
      agent3) db=/data/k01-attachments.sqlite3; agent=/data/agent-v3.sqlite3 ;;
      restored-agent2) db=/data/synthetic-agent2-restored/memory.sqlite3
        agent=/data/synthetic-agent2-restored/agent.sqlite3
        sessions=/data/synthetic-agent2-restored-sessions.sqlite3 ;;
      restored-agent3) db=/data/synthetic-agent3-restored/memory.sqlite3
        agent=/data/synthetic-agent3-restored/agent.sqlite3
        sessions=/data/synthetic-agent3-restored-sessions.sqlite3 ;;
      *) echo "Unexpected synthetic database mode" >&2; exit 1 ;;
    esac
    d run -d --name "$name" --publish "127.0.0.1::8000" \
      --mount "type=volume,source=$volume,target=/data" \
      -e MEMORY_DB_PATH="$db" \
      -e AGENT_DB_PATH="$agent" \
      -e SESSION_DB_PATH="$sessions" \
      -e K01_LOGIN_PASSWORD=k01-smoke-only-password \
      -e APP_SESSION_SECRET=k01-smoke-only-session-signing-secret-not-for-production \
      "$image" >/dev/null
}
smoke() {
    local address port
    address="$(d port "$name" 8000/tcp)"
    [[ "$address" =~ ^127\.0\.0\.1:([0-9]+)$ ]] || {
        echo "Unexpected container port mapping" >&2; exit 1;
    }
    port="${BASH_REMATCH[1]}"
    case "${2:-v1}" in
      v1) python scripts/release_smoke.py --port "$port" --phase "$1" ;;
      v2) python -m scripts.folder_release_smoke --port "$port" --phase "$1" ;;
      v3) python -m scripts.link_release_smoke --port "$port" --phase "$1" ;;
      v4) python -m scripts.attachment_release_smoke --port "$port" --phase "$1" ;;
      v4-memory-only) python -m scripts.attachment_release_smoke --port "$port" --phase "$1" --memory-only ;;
      old1|old2|old3) python -m scripts.attachment_release_smoke --port "$port" --legacy "${2#old}" ;;
      agent0) python -m scripts.agent_control_release_smoke --port "$port" --version 0 ;;
      agent2|agent3) python -m scripts.agent_control_release_smoke --port "$port" --version "${2#agent}" --phase "$1" ;;
      *) echo "Unexpected synthetic smoke mode" >&2; exit 1 ;;
    esac
}

# Recreate, not merely restart, to prove persistence across containers.
start
smoke before
d rm -f "$name" >/dev/null
start
smoke after
smoke after old1
# Exercise the explicit container-local bounded runner without executing
# the future synthetic reminder. No service is installed or auto-started.
runner_output="$(d exec "$name" python -m agent.worker --poll --confirm-local-worker --interval 5 --ticks 1)"
printf '%s\n' "$runner_output"
python -c 'import json,sys; rows=[json.loads(line) for line in sys.stdin]; assert rows==[{"status":"idle"},{"bounded_scheduler":{"ticks":1,"completed":0,"idle":1,"stopped":False}}]' <<< "$runner_output"

# Only synthetic staging copies inside the disposable test volume. Verify
# source database and nonempty journal bytes before and after staging.
# SQLite read-only access may create an empty WAL/SHM sidecar; no data change.
source_fingerprint() {
    d exec "$name" python -c 'from pathlib import Path; import hashlib,sys; p=Path(sys.argv[1]); assert p.is_file() and not p.is_symlink(); files=[p,Path(str(p)+"-wal"),Path(str(p)+"-journal")]; print([(x.name,hashlib.sha256(x.read_bytes()).hexdigest()) for x in files if x.exists() and (x==p or x.stat().st_size)])' "$1"
}
v1_baseline="$(source_fingerprint /data/k01.sqlite3)"
d exec "$name" python -m memory.folders --source /data/k01.sqlite3 --staging /data/k01-folders.sqlite3
d rm -f "$name" >/dev/null
start v2
smoke before v2
d rm -f "$name" >/dev/null
start v2
smoke after v2
smoke after old2
# Verify actual v2 backup and new-directory restoration inside the disposable volume.
d exec "$name" python -m memory.recovery backup --db /data/k01-folders.sqlite3 --no-legacy --agent /data/agent.sqlite3 --out /data/synthetic-v2-backup
d exec "$name" python -m memory.recovery restore --bundle /data/synthetic-v2-backup --out /data/synthetic-v2-restored
[[ "$(source_fingerprint /data/k01.sqlite3)" == "$v1_baseline" ]]
v2_baseline="$(source_fingerprint /data/k01-folders.sqlite3)"
d exec "$name" python -m memory.links --source /data/k01-folders.sqlite3 --staging /data/k01-links.sqlite3
[[ "$(source_fingerprint /data/k01-folders.sqlite3)" == "$v2_baseline" ]]
d rm -f "$name" >/dev/null

# v3 checked before and after actual container recreation, then boot
# ONLY the newly restored v3 + AGENT snapshot in another container.
start v3
v3_before="$(smoke before v3)"
printf '%s\n' "$v3_before"
digest="$(grep -xE 'K-01 v3 exact fixture digest: [0-9a-f]{64}' <<< "$v3_before")"
d rm -f "$name" >/dev/null
start v3
smoke after old3
v3_after="$(smoke after v3)"
printf '%s\n' "$v3_after"
[[ "$(grep -xE 'K-01 v3 exact fixture digest: [0-9a-f]{64}' <<< "$v3_after")" == "$digest" ]]
d exec "$name" python -m memory.recovery backup --db /data/k01-links.sqlite3 --no-legacy --agent /data/agent.sqlite3 --out /data/synthetic-v3-backup
d exec "$name" python -m memory.recovery restore --bundle /data/synthetic-v3-backup --out /data/synthetic-v3-restored
d rm -f "$name" >/dev/null
start restored
v3_restored="$(smoke restored v3)"
printf '%s\n' "$v3_restored"
[[ "$(grep -xE 'K-01 v3 exact fixture digest: [0-9a-f]{64}' <<< "$v3_restored")" == "$digest" ]]
[[ "$(source_fingerprint /data/k01.sqlite3)" == "$v1_baseline" ]]
[[ "$(source_fingerprint /data/k01-folders.sqlite3)" == "$v2_baseline" ]]
echo "K-01 v3 recreation/restored exact fixture and v1/v2 sources: OK"
d rm -f "$name" >/dev/null

# v4 explicit new staging from original v3, never automatic migration.
start v3
v3_source="$(smoke after v3)"
printf '%s\n' "$v3_source"
[[ "$(grep -xE 'K-01 v3 exact fixture digest: [0-9a-f]{64}' <<< "$v3_source")" == "$digest" ]]
v3_baseline="$(source_fingerprint /data/k01-links.sqlite3)"
d exec "$name" python -m memory.attachments --source /data/k01-links.sqlite3 --staging /data/k01-attachments.sqlite3
[[ "$(source_fingerprint /data/k01-links.sqlite3)" == "$v3_baseline" ]]
d rm -f "$name" >/dev/null
start v4
v4_before="$(smoke before v4)"
printf '%s\n' "$v4_before"
v4_digest="$(grep -xE 'K-01 v4 exact fixture digest: [0-9a-f]{64}' <<< "$v4_before")"
[[ "$(grep -xE 'K-01 v3 exact fixture digest: [0-9a-f]{64}' <<< "$v4_before")" == "$digest" ]]
d rm -f "$name" >/dev/null
start v4
v4_after="$(smoke after v4)"
printf '%s\n' "$v4_after"
[[ "$(grep -xE 'K-01 v4 exact fixture digest: [0-9a-f]{64}' <<< "$v4_after")" == "$v4_digest" ]]
d exec "$name" python -m memory.recovery backup --db /data/k01-attachments.sqlite3 --no-legacy --agent /data/agent.sqlite3 --out /data/synthetic-v4-backup
d exec "$name" python -m memory.recovery restore --bundle /data/synthetic-v4-backup --out /data/synthetic-v4-restored
d rm -f "$name" >/dev/null
start restored-v4
v4_restored="$(smoke restored v4)"
printf '%s\n' "$v4_restored"
[[ "$(grep -xE 'K-01 v4 exact fixture digest: [0-9a-f]{64}' <<< "$v4_restored")" == "$v4_digest" ]]
[[ "$(source_fingerprint /data/k01.sqlite3)" == "$v1_baseline" ]]
[[ "$(source_fingerprint /data/k01-folders.sqlite3)" == "$v2_baseline" ]]
[[ "$(source_fingerprint /data/k01-links.sqlite3)" == "$v3_baseline" ]]
echo "K-01 v4 recreation/restored exact fixture and v1/v2/v3 sources: OK"
d rm -f "$name" >/dev/null

# AGENT staging remains independent of MEMORY v4. Explicit copies only;
# no persistent service, real store or startup migration. Source v0, v2,
# and the intact MEMORY v4 remain protected by byte fingerprints.
start v4
smoke after agent0
memory_only="$(smoke after v4-memory-only)"
printf '%s
' "$memory_only"
memory_only_digest="$(grep -xE 'K-01 v4 exact memory-only fixture digest: [0-9a-f]{64}' <<< "$memory_only")"
agent0_baseline="$(source_fingerprint /data/agent.sqlite3)"
v4_baseline="$(source_fingerprint /data/k01-attachments.sqlite3)"
d exec "$name" python -m agent.queue_controls --source /data/agent.sqlite3 --staging /data/agent-v2.sqlite3
[[ "$(source_fingerprint /data/agent.sqlite3)" == "$agent0_baseline" ]]
d rm -f "$name" >/dev/null

start agent2
a2_before="$(smoke before agent2)"
printf '%s
' "$a2_before"
a2_digest="$(grep -xE 'K-01 AGENT v2 exact fixture digest: [0-9a-f]{64}' <<< "$a2_before")"
[[ "$(grep -xE 'K-01 v4 exact memory-only fixture digest: [0-9a-f]{64}' <<< "$a2_before")" == "$memory_only_digest" ]]
d rm -f "$name" >/dev/null
start agent2
a2_after="$(smoke after agent2)"
printf '%s
' "$a2_after"
[[ "$(grep -xE 'K-01 AGENT v2 exact fixture digest: [0-9a-f]{64}' <<< "$a2_after")" == "$a2_digest" ]]
d exec "$name" python -m memory.recovery backup --db /data/k01-attachments.sqlite3 --no-legacy --agent /data/agent-v2.sqlite3 --out /data/synthetic-agent2-backup
d exec "$name" python -c 'from pathlib import Path; import json,sys; m=json.loads(Path(sys.argv[1],"manifest.json").read_text()); assert m["format_version"]==3 and m["agent_schema_version"]==2 and m["agent_controls"]["paused_count"]==2 and "agent_dependencies" not in m' /data/synthetic-agent2-backup
d exec "$name" python -m memory.recovery restore --bundle /data/synthetic-agent2-backup --out /data/synthetic-agent2-restored
agent2_baseline="$(source_fingerprint /data/agent-v2.sqlite3)"
d rm -f "$name" >/dev/null
start restored-agent2
a2_restored="$(smoke restored agent2)"
printf '%s
' "$a2_restored"
[[ "$(grep -xE 'K-01 AGENT v2 exact fixture digest: [0-9a-f]{64}' <<< "$a2_restored")" == "$a2_digest" ]]
[[ "$(source_fingerprint /data/agent.sqlite3)" == "$agent0_baseline" ]]
[[ "$(source_fingerprint /data/agent-v2.sqlite3)" == "$agent2_baseline" ]]
[[ "$(source_fingerprint /data/k01-attachments.sqlite3)" == "$v4_baseline" ]]
echo "K-01 AGENT v2 recreate and independent restored v4+AGENT v2 boot: OK"
d rm -f "$name" >/dev/null

# Create staged v3 from the exact original paused v2 fixtures, not from
# the recovered copy. Seed one isolated claim to simulate worker restart;
# no tool runs, and the next boot explicitly resolves it through owner HTTP.
start agent2
d exec "$name" python -m agent.queue_controls --dependencies --source /data/agent-v2.sqlite3 --staging /data/agent-v3.sqlite3
[[ "$(source_fingerprint /data/agent-v2.sqlite3)" == "$agent2_baseline" ]]
d exec -i "$name" python - --synthetic-only /data/agent-v3.sqlite3 < scripts/agent_interrupted_fixture.py
d rm -f "$name" >/dev/null
start agent3
a3_before="$(smoke before agent3)"
printf '%s
' "$a3_before"
a3_digest="$(grep -xE 'K-01 AGENT v3 exact fixture digest: [0-9a-f]{64}' <<< "$a3_before")"
[[ "$(grep -xE 'K-01 v4 exact memory-only fixture digest: [0-9a-f]{64}' <<< "$a3_before")" == "$memory_only_digest" ]]
d rm -f "$name" >/dev/null
start agent3
a3_after="$(smoke after agent3)"
printf '%s
' "$a3_after"
[[ "$(grep -xE 'K-01 AGENT v3 exact fixture digest: [0-9a-f]{64}' <<< "$a3_after")" == "$a3_digest" ]]
d exec "$name" python -m memory.recovery backup --db /data/k01-attachments.sqlite3 --no-legacy --agent /data/agent-v3.sqlite3 --out /data/synthetic-agent3-backup
d exec "$name" python -c 'from pathlib import Path; import json,sys; m=json.loads(Path(sys.argv[1],"manifest.json").read_text()); assert m["format_version"]==4 and m["agent_schema_version"]==3 and m["agent_dependencies"]=={"edge_count":3,"dependent_tasks":2,"queued_waiting":0,"queued_blocked":1}' /data/synthetic-agent3-backup
d exec "$name" python -m memory.recovery restore --bundle /data/synthetic-agent3-backup --out /data/synthetic-agent3-restored
agent3_baseline="$(source_fingerprint /data/agent-v3.sqlite3)"
d rm -f "$name" >/dev/null
start restored-agent3
a3_restored="$(smoke restored agent3)"
printf '%s
' "$a3_restored"
[[ "$(grep -xE 'K-01 AGENT v3 exact fixture digest: [0-9a-f]{64}' <<< "$a3_restored")" == "$a3_digest" ]]
[[ "$(source_fingerprint /data/agent.sqlite3)" == "$agent0_baseline" ]]
[[ "$(source_fingerprint /data/agent-v2.sqlite3)" == "$agent2_baseline" ]]
[[ "$(source_fingerprint /data/agent-v3.sqlite3)" == "$agent3_baseline" ]]
[[ "$(source_fingerprint /data/k01-attachments.sqlite3)" == "$v4_baseline" ]]
echo "K-01 AGENT v3 recreate and restored v4+AGENT v3 boot and source fingerprints: OK"
d rm -f "$name" >/dev/null

# Test the actual shipped non-root worker in a dedicated container, without
# network, mounted storage, production environment or mutable root filesystem.
# Stream only the committed synthetic lifecycle suite, no test files in image.
d run --rm -i --name "$name-worker" --network none --read-only \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" -c '
import sys, unittest, os
if os.geteuid() != 10001:
    raise SystemExit("Expected non-root K-01 image user")
namespace = {"__name__": "synthetic_worker_smoke", "__file__": "/srv/k01/tests/test_agent_local_service.py"}
exec(compile(sys.stdin.read(), namespace["__file__"], "exec"), namespace)
suite = unittest.defaultTestLoader.loadTestsFromTestCase(namespace["WorkerLifecycleTests"])
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.wasSuccessful() or result.testsRun != 9 or result.skipped:
    raise SystemExit(1)
print("K-01 isolated container worker lifecycle 9 tests: OK")
' < tests/test_agent_local_service.py

# Fully isolated offline staged-v4 plan ledger. No application/worker may
# activate v4 yet. Test actual shipped CLIs, idempotency, backup/restore and
# unchanged original copies in a tempfs, never with the integration volume.
d run --rm -i --name "$name-plan" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/agent_plan_ledger_release_smoke.py

# Test the explicitly staged durable attempt ledger across isolated local
# subprocesses, not a provider or a real cost/financial quota.
d run --rm -i --name "$name-budget" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/core_budget_release_smoke.py

# Exercise the installed owner HTTP API with only generated, isolated copies.
# A network-none container still has its own loopback; no host port or volume.
d run --rm -i --name "$name-plan-api" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/agent_plan_runtime_api_release_smoke.py

# Explicit owner read-only CORE metadata and canonical plan artifact transport.
# Each gate uses its own nonroot, network-none, read-only isolated context.
d run --rm -i --name "$name-core-readiness" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/core_readiness_release_smoke.py
d run --rm -i --name "$name-plan-artifact" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/agent_plan_artifact_release_smoke.py

# Offline reviewed synthetic chat draft and explicitly activated finite scheduler.
# Separate nonroot/network-none/read-only tmpfs, no production data or config.
d run --rm -i --name "$name-chat-export" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/chat_export_release_smoke.py
d run --rm -i --name "$name-scheduler" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/agent_plan_scheduler_release_smoke.py

# Reviewed synthetic chat stage/backup/restore and standalone text utility.
# Separate nonroot/network-none/read-only tmpfs, no production data/config.
d run --rm -i --name "$name-chat-stage" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/chat_export_stage_release_smoke.py
d run --rm -i --name "$name-text-stats" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/text_stats_release_smoke.py

# Reviewed synthetic dedicated offline chat copies: counts/manifest only.
# Separate nonroot/network-none/read-only tmpfs, no production data/config.
d run --rm -i --name "$name-chat-reconcile" --network none --read-only --user 10001 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,mode=1777,size=64m \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m \
    --entrypoint python "$image" - --synthetic-only < scripts/chat_export_reconcile_release_smoke.py

mkdir "$export_dir"
image_id="$(d image inspect --format '{{.Id}}' "$image")"
platform="$(d image inspect --format '{{.Os}}/{{.Architecture}}' "$image")"
d save "$image" | gzip -n > "$export_dir/k01-image.tar.gz"
# Prove the exported archive can be imported into the same isolated runner.
d image rm "$image" >/dev/null
d load --input "$export_dir/k01-image.tar.gz" >/dev/null
[[ "$(d image inspect --format '{{.Id}}' "$image")" == "$image_id" ]]
python - "$export_dir" "$commit" "$image" "$image_id" "$platform" <<'PY'
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

out, commit, image, image_id, platform = sys.argv[1:]
manifest = {
    "format_version": 15,
    "source_commit": commit,
    "image": image,
    "image_id": image_id,
    "platform": platform,
    "created_at": datetime.now(timezone.utc).isoformat(),
    "checks": ["loopback_health", "static_app", "owner_login", "logout_revocation", "memory_authorization",
               "chat_fails_closed_without_provider", "memory_persistence_after_recreate", "agent_queue_persistence",
               "private_ranked_search", "owner_memory_review_and_revision_persistence", "read_only_memory_tool",
               "voice_disabled",
               "container_archive_reload", "bounded_memory_preview", "local_reminder_persistence",
               "folder_v2_staging_persistence", "folder_v2_backup_restore", "bounded_local_runner_idle",
               "links_v3_staging_persistence", "links_v3_backup_restore_boot", "staging_source_fingerprints",
               "attachments_v4_staging_persistence", "attachments_v4_backup_restore_boot",
               "attachments_v4_archived_bytes_recovery", "attachments_v1_v2_v3_fail_closed",
               "agent_v0_controls_fail_closed", "agent_v2_control_staging_persistence", "agent_v2_backup_restore_boot",
               "agent_v3_dependency_staging_persistence", "agent_v3_backup_restore_boot",
               "agent_v3_interrupted_resolution_and_blocked_gate", "agent_staging_source_fingerprints",
               "agent_local_service_isolated_container_lifecycle",
               "agent_v4_offline_plan_ledger_staging_and_restore",
               "agent_v5_staged_runtime_activation_execution_restore", "core_durable_attempt_budget_across_processes",
               "agent_v5_staged_owner_http_isolated_confirmed_run_one",
               "agent_v5_staged_owner_terminal_report_stable_no_replay",
               "core_owner_readiness_read_only_default_off_rollover",
               "agent_reviewed_plan_artifact_stdin_exact_digest_no_queue",
               "memory_chat_export_metadata_and_reviewed_private_draft_synthetic",
               "agent_v5_finite_local_scheduler_isolated_no_replay",
               "memory_chat_export_create_only_stage_backup_restore_synthetic",
               "tools_standalone_text_stats_exact_unicode_no_agent_grant",
               "memory_chat_export_reconcile_union_read_only_synthetic",
               "exact_runtime_allowlist_synthetic_canaries_excluded"],
    "deployment_authorized": False,
}
Path(out, "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
PY
(
    cd "$export_dir"
    sha256sum k01-image.tar.gz manifest.json > SHA256SUMS
    sha256sum --check SHA256SUMS
)
# Log the verified release metadata separately from the uploaded bundle.
# These same-run values are a consistency check, not an authenticity proof.
archive_sha="$(sha256sum "$export_dir/k01-image.tar.gz" | cut -d ' ' -f1)"
manifest_sha="$(sha256sum "$export_dir/manifest.json" | cut -d ' ' -f1)"
python scripts/verify_candidate.py "$export_dir" --commit "$commit" \
    --archive-sha256 "$archive_sha" --manifest-sha256 "$manifest_sha" \
    --image-id "$image_id" --platform "$platform"
echo "K-01 candidate prepared; no VPS connection or registry push."
