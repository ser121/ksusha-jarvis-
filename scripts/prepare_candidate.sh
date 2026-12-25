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
    local db=/data/k01.sqlite3
    if [[ "${1:-v1}" == v2 ]]; then db=/data/k01-folders.sqlite3; fi
    d run -d --name "$name" --publish "127.0.0.1::8000" \
      --mount "type=volume,source=$volume,target=/data" \
      -e MEMORY_DB_PATH="$db" \
      -e AGENT_DB_PATH=/data/agent.sqlite3 \
      -e SESSION_DB_PATH=/data/sessions.sqlite3 \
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
    if [[ "${2:-v1}" == v2 ]]; then
        python -m scripts.folder_release_smoke --port "$port" --phase "$1"
    else
        python scripts/release_smoke.py --port "$port" --phase "$1"
    fi
}

# Recreate, not merely restart, to prove persistence across containers.
start
smoke before
d rm -f "$name" >/dev/null
start
smoke after
# Exercise the explicit container-local bounded runner without executing
# the future synthetic reminder. No service is installed or auto-started.
runner_output="$(d exec "$name" python -m agent.worker --poll --confirm-local-worker --interval 5 --ticks 1)"
printf '%s\n' "$runner_output"
python -c 'import json,sys; rows=[json.loads(line) for line in sys.stdin]; assert rows==[{"status":"idle"},{"bounded_scheduler":{"ticks":1,"completed":0,"idle":1,"stopped":False}}]' <<< "$runner_output"

# The only database migration runs inside the isolated synthetic test volume,
# from the v1 source into a distinct new v2 copy. Never touch a live VPS.
d exec "$name" python -m memory.folders --source /data/k01.sqlite3 --staging /data/k01-folders.sqlite3
d rm -f "$name" >/dev/null
start v2
smoke before v2
d rm -f "$name" >/dev/null
start v2
smoke after v2
# Verify actual v2 backup and new-directory restoration inside the disposable volume.
d exec "$name" python -m memory.recovery backup --db /data/k01-folders.sqlite3 --no-legacy --agent /data/agent.sqlite3 --out /data/synthetic-v2-backup
d exec "$name" python -m memory.recovery restore --bundle /data/synthetic-v2-backup --out /data/synthetic-v2-restored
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
    "format_version": 2,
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
               "folder_v2_staging_persistence", "folder_v2_backup_restore", "bounded_local_runner_idle"],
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
