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
cleanup() {
    d rm -f "$name" >/dev/null 2>&1 || true
    d volume rm "$volume" >/dev/null 2>&1 || true
    rm -rf -- "$scratch"
}
trap cleanup EXIT

# Export only committed build inputs; no memory database, legacy JSON, .env,
# Git credentials, project history, or test data enter the build context.
mkdir "$scratch/context"
git archive "$commit" -- Dockerfile .dockerignore requirements.lock.txt backend app memory/*.py agent/*.py voice/*.py \
    | tar -xf - -C "$scratch/context"
d build --label "org.opencontainers.image.revision=$commit" --tag "$image" "$scratch/context"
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
      old1|old2|old3) python -m scripts.attachment_release_smoke --port "$port" --legacy "${2#old}" ;;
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
    "format_version": 4,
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
               "attachments_v4_archived_bytes_recovery", "attachments_v1_v2_v3_fail_closed"],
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
