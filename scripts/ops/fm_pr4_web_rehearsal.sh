#!/usr/bin/env bash
# Operator-only local rehearsal: never connects the candidate to live PostgreSQL.
# Run as root on the authorized host, from the exact reviewed checkout.
set -euo pipefail
umask 077
root=/home/SaaS/atendevendeia
live_db=fm-atendevendeia-db-1
live_api=fm-atendevendeia-api-1
backup_sha="${1:?Specify the SHA of the verified local backup}"
[[ "$#" == 1 && "$backup_sha" =~ ^[0-9a-f]{40}$ ]] || exit 2
here="$(cd "$(dirname "$0")" && pwd)"
src="$(cd "$here/../../apps/api/src" && pwd)"
dump="$root/backups/standalone-$backup_sha.tar.dump"
marker="$root/backups/standalone-$backup_sha.verified"
[[ -f "$dump" && ! -L "$dump" && -f "$marker" && ! -L "$marker" ]] || {
  echo "FAIL: verified backup not found"; exit 2;
}
for f in "$dump" "$marker"; do
  mode="$(stat -c %a "$f")"
  [[ "${mode: -2}" == 00 ]] || { echo "FAIL: backup permissions"; exit 2; }
done
read -r digest < "$marker"
[[ "$digest" =~ ^[0-9a-f]{64}$ ]] || exit 2
[[ "$(sha256sum "$dump" | cut -d ' ' -f 1)" == "$digest" ]] || {
  echo "FAIL: backup checksum"; exit 2;
}
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$live_db")" == healthy ]]
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$live_api")" == healthy ]]
pg_image="$(docker inspect --format '{{.Image}}' "$live_db")"
api_image="$(docker inspect --format '{{.Image}}' "$live_api")"
# Do not overlap a governed release, or create a new lock if absent.
[[ -f "$root/.fm_pilot_deploy.lock" && ! -L "$root/.fm_pilot_deploy.lock" ]]
exec 9< "$root/.fm_pilot_deploy.lock"
flock -n 9 || { echo "FAIL: release in progress"; exit 2; }
avail="$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)"
docker_root="$(docker info --format '{{.DockerRootDir}}')"
free="$(df -PB1 "$docker_root" | awk 'NR==2 {print $4}')"
bytes="$(stat -c %s "$dump")"
# Conservative resource preflight; refuse rather than compete with other SaaS.
(( avail >= 1572864 && free >= 2147483648 + 10 * bytes )) || {
  echo "FAIL: insufficient spare resources"; exit 2;
}
scratch="$(mktemp -d /tmp/fm-pr4-web.XXXXXXXX)"
lab="fm-pr4-web-$(basename "$scratch" | cut -d. -f2)"
created=0
cleanup() {
  if [[ "$created" == 1 ]]; then
    docker rm -fv "$lab" >/dev/null 2>&1 || true
  fi
  rm -f -- "$scratch/config.json" "$scratch/after.json" "$scratch/restore.log"
  rmdir -- "$scratch" || true
}
trap cleanup EXIT
# Export ONLY the nonsecret institutional routing fields, locally, mode 0600.
capture_config() {
  docker exec "$live_api" python -c 'import json; from fm_seller.config import get_settings; s=get_settings(); print(json.dumps({"web_chat_enabled":s.web_chat_enabled,"web_chat_tenants":s.web_chat_tenants,"web_chat_origins":s.web_chat_origins,"pilot_greeting_tenant_id":s.pilot_greeting_tenant_id,"institutional_cognition_v2_enabled":getattr(s,"institutional_cognition_v2_enabled",False)},sort_keys=True))'
}
capture_config > "$scratch/config.json"
# Both images are already installed; no ports, production volume or external
# network. The temporary database's anonymous volume is deleted on cleanup.
docker run --pull=never --rm -d --name "$lab" \
  --label fm.purpose=pr4-web-rehearsal --network none \
  --memory 768m --cpus 0.5 --pids-limit 128 --log-driver none \
  -e POSTGRES_USER=fm_owner -e POSTGRES_PASSWORD=lab-owner-only \
  -e POSTGRES_DB=restore_test_fm \
  "$pg_image" -c listen_addresses=127.0.0.1 >/dev/null
created=1
ready=0
for attempt in {1..60}; do
  if docker exec "$lab" pg_isready -h 127.0.0.1 -U fm_owner -d restore_test_fm >/dev/null 2>&1; then
    ready=1; break
  fi
  sleep 2
done
[[ "$ready" == 1 ]] || { echo "FAIL: lab postgres startup"; exit 1; }
docker exec "$lab" psql -X -v ON_ERROR_STOP=1 -U fm_owner -d restore_test_fm \
  -c "CREATE ROLE fm_app LOGIN PASSWORD 'lab-app-only' NOSUPERUSER NOBYPASSRLS" >/dev/null
if ! docker exec -i -e PGOPTIONS='-c app.system=on' "$lab" \
  pg_restore -U fm_owner --exit-on-error --no-owner --enable-row-security \
  -d restore_test_fm < "$dump" > "$scratch/restore.log" 2>&1; then
  echo "FAIL: isolated pg_restore"; exit 1
fi
echo "RESTORE_ISOLATED: PASS"
# Shares ONLY the lab loopback namespace; no external connectivity.
docker run --pull=never --rm -i --network "container:$lab" --user 0:0 \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  --memory 384m --cpus 0.5 --pids-limit 64 --log-driver none \
  --tmpfs /tmp:rw,noexec,nosuid,size=32m \
  --mount "type=bind,src=$src,dst=/candidate,readonly" \
  --mount "type=bind,src=$scratch/config.json,dst=/lab-config.json,readonly" \
  -e PYTHONPATH=/candidate -e PYTHONDONTWRITEBYTECODE=1 \
  -e FM_ENV=test --entrypoint python "$api_image" - \
  < "$here/fm_pr4_web_rehearsal.py"
capture_config > "$scratch/after.json"
cmp -s "$scratch/config.json" "$scratch/after.json" || {
  echo "FAIL: production configuration drifted during rehearsal"; exit 1;
}
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$live_api")" == healthy ]]
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$live_db")" == healthy ]]
echo "PRODUCTION_MAPPING_UNCHANGED: PASS"
echo "WEB_REHEARSAL: PASS"
