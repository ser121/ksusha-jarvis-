#!/usr/bin/env bash
# Prepared only. Existing production containers and real backup are read-only
# reference points. Run on the VPS only after Sergey's separate approval.
set -Eeuo pipefail
umask 077
if [[ "$#" != 1 || "${1:-}" != --approved-offline-stage ]]; then
  printf '%s\n' 'PLAN_ONLY: separate approval required; no deployment.'
  exit 2
fi
D="$HOME/k01-stage-131-20261226"
P=k01-stage-131-20261226
R=k01-stage-131-restore-20261226
CORE=k01-stage-131-core-20261226
IMAGE=k01:candidate-d6155a6b5603b932171c1d7fa42fb2d6cf3ae088
INDEX=sha256:29ab77295823ef2cdf1a2616ff2b732764575fbd922dfc3aa8ea12fb54a3e986
CONFIG=sha256:20d868229c853f0e99071fd66d48a8da6f797998fd341b12462c1fbcbff4a949
ZIP=K01-candidate-131-d6155a6.zip
YAML=K01-stage-131.compose.yml
SMOKE=K01-stage-131-smoke.py
stage_owned=0
restore_owned=0
phase=preflight
dc() { docker compose -p "$P" --env-file "$D/stage.env" -f "$D/$YAML" "$@"; }
rc() { docker compose -p "$R" --env-file "$D/restore.env" -f "$D/$YAML" "$@"; }
cleanup() {
  local result=$?
  trap - EXIT
  if [[ "$stage_owned" == 1 ]]; then dc stop preview >/dev/null 2>&1 || result=1; fi
  if [[ "$restore_owned" == 1 ]]; then rc stop preview >/dev/null 2>&1 || result=1; fi
  if [[ "$result" != 0 ]]; then
    printf 'OFFLINE_STAGE131_INCOMPLETE phase=%s; production not targeted; keep all new files/volumes.\n' "$phase" >&2
  fi
  exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 129' HUP
trap 'exit 143' TERM
fail() { printf 'STOP: %s\n' "$1" >&2; exit 1; }

# Exact new home directory; no existing project, symlink or production path.
[[ -d "$D" && ! -L "$D" && "$(stat -c '%a' "$D")" == 700 ]] || fail STAGE_DIR
cd "$D"
[[ "$(pwd -P)" == "$D" ]] || fail STAGE_PATH
for f in "$ZIP" "$YAML" "$SMOKE"; do
  [[ -f "$f" && ! -L "$f" ]] || fail MISSING_OR_SYMLINK_INPUT
done
for f in candidate stage.env restore.env stage-backup.tar.gz stage-backup.sha256 OFFLINE_STAGE131_OK; do
  [[ ! -e "$f" && ! -L "$f" ]] || fail EXISTING_STAGE_FILES
done
[[ "$(uname -m)" == x86_64 ]] || fail ARCHITECTURE
[[ -z "${DOCKER_CONTEXT:-}" || "${DOCKER_CONTEXT}" == default ]] || fail NONDEFAULT_DOCKER_CONTEXT
[[ -z "${DOCKER_HOST:-}" || "${DOCKER_HOST}" == unix:///var/run/docker.sock || "${DOCKER_HOST}" == unix:///run/docker.sock ]] || fail NONLOCAL_DOCKER_HOST
[[ "$(docker context show)" == default ]] || fail NONDEFAULT_DOCKER_CONTEXT
endpoint="$(docker context inspect default --format '{{.Endpoints.docker.Host}}')"
[[ "$endpoint" == unix:///var/run/docker.sock || "$endpoint" == unix:///run/docker.sock ]] || fail NONLOCAL_DOCKER_ENDPOINT
unset K01_STAGE_PASSWORD K01_STAGE_SESSION_SECRET COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES COMPOSE_ENV_FILES COMPOSE_REMOVE_ORPHANS PYTHONOPTIMIZE PYTHONPATH PYTHONHOME
docker version --format '{{.Server.Version}}'
docker compose version --short
[[ "$(docker info --format '{{.OSType}}')" == linux ]] || fail DOCKER_OS
[[ "$(docker info --format '{{.MemoryLimit}} {{.SwapLimit}} {{.CPUCfsQuota}} {{.PidsLimit}}')" == "true true true true" ]] || fail CGROUP_LIMITS_UNAVAILABLE

prod_fingerprint() {
  docker container inspect --format '{{.Id}}|{{.Image}}|{{.State.StartedAt}}|{{.RestartCount}}|{{.State.Running}}|{{$health := index .State "Health"}}{{if ne $health nil}}{{$health.Status}}{{else}}none{{end}}' ksyusha-k01 ksyusha-backend
}
prod_before="$(prod_fingerprint)"
[[ "$(printf '%s\n' "$prod_before" | awk -F'|' 'NF==6 && $5=="true" && ($6=="healthy" || $6=="none"){n++} END{print n+0}')" == 2 ]] || fail PRODUCTION_NOT_RUNNING_HEALTHY
prod_unchanged() {
  [[ "$(prod_fingerprint)" == "$prod_before" ]] || fail PRODUCTION_IDENTITY_CHANGED
}
free_check() {
  local min="$1" avail root
  avail="$(awk '/MemAvailable:/{print int($2/1024)}' /proc/meminfo)"
  [[ "$avail" =~ ^[0-9]+$ && "$avail" -ge "$min" ]] || fail RAM_RESERVE
  root="$(docker info --format '{{.DockerRootDir}}')"
  [[ -d "$root" ]] || fail DOCKER_ROOT_DIR
  [[ "$(df -Pm "$root" | awk 'END{print $4}')" -ge 8192 ]] || fail DOCKER_DISK_RESERVE
  [[ "$(df -Pm "$D" | awk 'END{print $4}')" -ge 8192 ]] || fail STAGE_DISK_RESERVE
}
free_check 2560
for project in "$P" "$R" "$CORE"; do
  [[ -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")" ]] || fail EXISTING_STAGE_CONTAINER
  if docker volume inspect "${project}_stage_data" >/dev/null 2>&1; then fail EXISTING_STAGE_VOLUME; fi
done
if docker image inspect "$IMAGE" >/dev/null 2>&1; then fail EXISTING_CANDIDATE_TAG; fi
printf '%s\n'  '0dfd4d9776ad74cdd872fe2b88ad33278de511b76eda19283b611fede17605e3  K01-candidate-131-d6155a6.zip'  '33c2bdac7eece7517acdb905c642cd17d216e23c46b2d0edaef7962c6971588d  K01-stage-131.compose.yml'  '728819e26343cdd762264094c718620609a7e87bc8c8ae1e5ee6bb9dce23dfd1  K01-stage-131-smoke.py' | sha256sum -c -
phase=verify_archive
python3 - <<'PY'
import zipfile,pathlib,shutil,json
expected={"k01-image.tar.gz":56293331,"manifest.json":None,"SHA256SUMS":None}
with zipfile.ZipFile("K01-candidate-131-d6155a6.zip") as z:
    assert len(z.infolist())==3 and set(z.namelist())==set(expected)
    p=pathlib.Path("candidate");p.mkdir(mode=0o700,exist_ok=False)
    for name in sorted(expected):
        info=z.getinfo(name)
        assert not info.is_dir()
        assert info.file_size==expected[name] if expected[name] is not None else info.file_size<=16384
        with z.open(name) as a,(p/name).open("xb") as b:shutil.copyfileobj(a,b)
    m=json.loads((p/"manifest.json").read_text())
    assert m["source_commit"]=="d6155a6b5603b932171c1d7fa42fb2d6cf3ae088"
    assert m["format_version"]==15 and m["platform"]=="linux/amd64"
    assert m["image_id"]=="sha256:29ab77295823ef2cdf1a2616ff2b732764575fbd922dfc3aa8ea12fb54a3e986"
    assert m["deployment_authorized"] is False
PY
(
  cd candidate
  printf '%s\n'    'd4501612cba5b9386170c30e7fa2062322bcfb4a0c515d9cbd696f6414a8b617  k01-image.tar.gz'    'c75227ec1179483b6bfbca7b51ea06f7c28b0af88eeb4481bc3b84482d4b4c8c  manifest.json' | sha256sum -c -
  sha256sum -c SHA256SUMS
)
echo OFFLINE_ARTIFACT_OK
phase=prepare_new_env
python3 - <<'PY'
import secrets
for f in ("stage.env","restore.env"):
    with open(f,"x") as o:
        o.write("K01_STAGE_PASSWORD="+secrets.token_urlsafe(32)+"\n")
        o.write("K01_STAGE_SESSION_SECRET="+secrets.token_urlsafe(48)+"\n")
PY
chmod 600 stage.env restore.env
dc config --quiet
rc config --quiet
free_check 2560
prod_unchanged
phase=load_candidate
docker load --input candidate/k01-image.tar.gz
[[ "$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$IMAGE")" == linux/amd64 ]] || fail IMAGE_PLATFORM
loaded="$(docker image inspect --format '{{.Id}}' "$IMAGE")"
[[ "$loaded" == "$INDEX" || "$loaded" == "$CONFIG" ]] || fail IMAGE_ID
echo OFFLINE_IMAGE_OK
verify_isolation() {
  local project="$1" cid="$2" actual
  [[ -n "$cid" && "$cid" =~ ^[a-f0-9]+$ ]] || fail CONTAINER_ID
  actual="$(docker inspect --format '{{.Image}}' "$cid")"
  [[ "$actual" == "$INDEX" || "$actual" == "$CONFIG" ]] || fail CONTAINER_IMAGE
  [[ "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$cid")" == "$project" ]] || fail CONTAINER_PROJECT
  [[ "$(docker inspect --format '{{.Config.User}}' "$cid")" == 10001 ]] || fail CONTAINER_USER
  docker inspect --format '{{json .HostConfig}}' "$cid" | python3 -c '
import sys,json
h=json.load(sys.stdin)
assert h["NetworkMode"]=="none"
assert h["Memory"]==h["MemorySwap"]==536870912 and h["NanoCpus"]==750000000
assert h["PidsLimit"]==64 and h["ReadonlyRootfs"] is True and not h["Privileged"]
assert not h.get("PortBindings") and not h.get("PublishAllPorts")
assert set(x.upper().removeprefix("CAP_") for x in h.get("CapDrop",[]))=={"ALL"}
assert any("no-new-privileges" in x for x in h.get("SecurityOpt",[]))
assert h["RestartPolicy"]["Name"]=="no"
'
  docker inspect --format '{{json .Mounts}}' "$cid" | python3 -c '
import json,sys
m=json.load(sys.stdin)
v=[x for x in m if x["Type"]=="volume"]
assert len(v)==1 and v[0]["Name"]==sys.argv[1] and v[0]["Destination"]=="/data" and v[0]["RW"] is True
assert all(x["Type"]=="volume" or (x["Type"]=="tmpfs" and x["Destination"]=="/tmp") for x in m)
' "${project}_stage_data"
  docker inspect --format '{{json .Config.Env}}' "$cid" | python3 -c '
import json,sys
e=dict(x.split("=",1) for x in json.load(sys.stdin))
assert e["AI_PROVIDER"]=="openai_compatible" and e["VOICE_PROVIDER"]=="disabled"
assert e["AGENT_PLAN_RUNTIME_MODE"]=="disabled"
for k in ("AI_API_KEY","AI_BASE_URL","AI_MODEL","AI_YANDEX_FOLDER_ID","AI_YANDEX_IAM_TOKEN","VOICE_YANDEX_API_KEY","APP_API_TOKEN"):assert not e[k]
for k in ("AI_OPENAI_ALLOW_REMOTE","AI_OPENAI_ALLOW_PAYG","AI_OPENAI_FORWARD_MEMORY","AI_YANDEX_ALLOW_PAYG","AI_YANDEX_FORWARD_MEMORY","VOICE_YANDEX_ALLOW_PAYG","VOICE_YANDEX_ALLOW_STT"):assert e[k]=="false"
assert len(e["K01_LOGIN_PASSWORD"])>=16 and len(e["APP_SESSION_SECRET"])>=32
'
  [[ -z "$(docker port "$cid")" ]] || fail PUBLISHED_PORT
  echo "ISOLATION_OK project=$project"
}
# The created container is checked before any process starts.
phase=create_offline
dc create --no-build --pull never preview
cid="$(dc ps -a -q preview)"
verify_isolation "$P" "$cid"
stage_owned=1
phase=first_smoke
dc up -d --no-recreate --no-build --pull never --wait --wait-timeout 90 preview
cid="$(dc ps -a -q preview)"
verify_isolation "$P" "$cid"
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$cid")" == healthy ]] || fail HEALTH
free_check 2048
prod_unchanged
dc exec -T -e K01_SMOKE_PHASE=before preview python - < "$SMOKE"
dc stop preview
phase=recreate_offline
free_check 2560
dc create --force-recreate --no-build --pull never preview
cid="$(dc ps -a -q preview)"; verify_isolation "$P" "$cid"
dc up -d --no-recreate --no-build --pull never --wait --wait-timeout 90 preview
cid="$(dc ps -a -q preview)"; verify_isolation "$P" "$cid"
free_check 2048
dc exec -T -e K01_SMOKE_PHASE=after preview python - < "$SMOKE"
dc stop preview
prod_unchanged
phase=synthetic_backup
V="${P}_stage_data"
[[ "$(docker volume inspect --format '{{index .Labels "com.docker.compose.project"}}' "$V")" == "$P" ]] || fail STAGE_VOLUME_LABEL
[[ -z "$(docker ps -q --filter "volume=$V")" ]] || fail STAGE_VOLUME_BUSY
free_check 2560
docker run --rm --pull never --network none --read-only --user 10001 --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m --memory-swap 256m --cpus 0.5 --mount "type=volume,src=$V,dst=/data,readonly" "$IMAGE" tar -C /data --exclude='./sessions.sqlite3*' -czf - . > stage-backup.tar.gz
gzip -t stage-backup.tar.gz
sha256sum stage-backup.tar.gz > stage-backup.sha256
sha256sum -c stage-backup.sha256
python3 - <<'PY'
import tarfile,pathlib
with tarfile.open("stage-backup.tar.gz","r:gz") as t:
    for m in t:
        p=pathlib.PurePosixPath(m.name)
        assert not p.is_absolute() and ".." not in p.parts
        assert m.isfile() or m.isdir()
        assert not p.name.startswith("sessions.sqlite3")
PY
echo SYNTHETIC_STAGE_BACKUP_OK
phase=restore_copy
prod_unchanged
free_check 2560
rc create --no-build --pull never preview
cid="$(rc ps -a -q preview)"; verify_isolation "$R" "$cid"
restore_owned=1
RV="${R}_stage_data"
[[ "$(docker volume inspect --format '{{index .Labels "com.docker.compose.project"}}' "$RV")" == "$R" ]] || fail RESTORE_VOLUME_LABEL
[[ -z "$(docker ps -q --filter "volume=$RV")" ]] || fail RESTORE_VOLUME_BUSY
sha256sum -c stage-backup.sha256
docker run --rm --pull never -i --network none --read-only --user 10001 --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m --memory-swap 256m --cpus 0.5 --mount "type=volume,src=$RV,dst=/data" "$IMAGE" sh -ec 'test -w /data; test -z "$(ls -A /data)"; tar --no-same-owner -C /data -xzf -' < stage-backup.tar.gz
rc up -d --no-recreate --no-build --pull never --wait --wait-timeout 90 preview
cid="$(rc ps -a -q preview)"; verify_isolation "$R" "$cid"
free_check 2048
rc exec -T -e K01_SMOKE_PHASE=after preview python - < "$SMOKE"
rc stop preview
echo SYNTHETIC_STAGE_RESTORE_OK
phase=final
prod_unchanged
[[ -z "$(docker ps -q --filter "label=com.docker.compose.project=$P")" && -z "$(docker ps -q --filter "label=com.docker.compose.project=$R")" ]] || fail STAGE_NOT_STOPPED
free_check 2560
echo PRODUCTION_CONTAINERS_UNCHANGED
printf '%s\n' 'Offline synthetic test and restore stage passed; both new containers stopped.' > OFFLINE_STAGE131_OK
echo OFFLINE_STAGE131_OK_STOPPED
stage_owned=0
restore_owned=0
