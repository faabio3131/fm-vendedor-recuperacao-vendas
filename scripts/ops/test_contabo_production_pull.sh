#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/contabo_production_pull.sh"
reject() { if "$@"; then echo "Unexpected acceptance: $1" >&2; exit 1; fi; }
sha="$(printf 'a%.0s' {1..40})"
bad="$(printf 'b%.0s' {1..40})"
payload="$(jq -nc --arg sha "$sha" '{total_count:4,check_runs:([["api","github-actions"],["web","github-actions"],["e2e","github-actions"],["Cloudflare Pages","cloudflare-workers-and-pages"]]|map({name:.[0],app:{slug:.[1]},head_sha:$sha,status:"completed",conclusion:"success"}))}')"
gates_ok "$sha" "$payload"
reject gates_ok "$bad" "$payload"
reject gates_ok "$sha" "$(jq '.check_runs[0].conclusion="failure"' <<< "$payload")"
reject gates_ok "$sha" "$(jq '.check_runs[0].status="in_progress"' <<< "$payload")"
reject gates_ok "$sha" "$(jq '.check_runs[0].app.slug="other"' <<< "$payload")"
reject gates_ok "$sha" "$(jq '.check_runs |= .[1:]' <<< "$payload")"
reject gates_ok "$sha" "$(jq '.total_count=101' <<< "$payload")"
promotion="$(jq -nc --arg sha "$sha" '{workflow_runs:[{head_sha:$sha,head_branch:"main",event:"workflow_dispatch",status:"completed",conclusion:"success",actor:{login:"faabio3131"},triggering_actor:{login:"faabio3131"},head_repository:{full_name:"faabio3131/fm-vendedor-recuperacao-vendas"},path:".github/workflows/production-promotion.yml"}]}')"
promotion_ok "$sha" "$promotion"
reject promotion_ok "$sha" "$(jq '.workflow_runs[0].actor.login="other"' <<< "$promotion")"
reject promotion_ok "$sha" "$(jq '.workflow_runs[0].triggering_actor.login="other"' <<< "$promotion")"
reject promotion_ok "$sha" "$(jq '.workflow_runs[0].conclusion="failure"' <<< "$promotion")"
reject promotion_ok "$bad" "$promotion"
reject promotion_ok "$sha" '{"workflow_runs":[]}'
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
git -C "$tmp" init -q
git -C "$tmp" config user.email synthetic@example.invalid
git -C "$tmp" config user.name synthetic
m=apps/api/src/fm_seller/migrations
mkdir -p "$tmp/$m"
echo 'CREATE TABLE a(id int);' > "$tmp/$m/0001_base.sql"
git -C "$tmp" add .
git -C "$tmp" commit -qm base
old="$(git -C "$tmp" rev-parse HEAD)"
echo 'ALTER TABLE a ADD COLUMN b int;' > "$tmp/$m/0002_add.sql"
git -C "$tmp" add .
git -C "$tmp" commit -qm additive
add="$(git -C "$tmp" rev-parse HEAD)"
scan_migrations "$tmp" "$old" "$add"
printf 'ALTER TABLE a\nDROP COLUMN b;\n' > "$tmp/$m/0003_drop.sql"
git -C "$tmp" add .
git -C "$tmp" commit -qm destructive
reject scan_migrations "$tmp" "$add" HEAD
git -C "$tmp" rm -q "$m/0003_drop.sql"
echo 'ALTER TABLE a ADD COLUMN c int;' >> "$tmp/$m/0001_base.sql"
git -C "$tmp" add .
git -C "$tmp" commit -qm modified
reject scan_migrations "$tmp" "$add" HEAD
# Readiness probe contract (Issue #166): require institutional JSON ready, reject SPA HTML.
[[ "$ready_url" == "https://saas.atendevendeia.com.br/v1/ready" ]]
ready_ok '{"status":"ready"}' 'application/json'
ready_ok '{"status":"ready"}' 'application/json; charset=utf-8'
reject ready_ok '<!doctype html><title>AI Sales SaaS</title>' 'text/html; charset=utf-8'
reject ready_ok '{"status":"ready"}' 'text/html; charset=utf-8'
reject ready_ok '{"status":"degraded"}' 'application/json'
reject ready_ok '{}' 'application/json'
reject ready_ok 'not-json' 'application/json'
echo 'PULL_RELEASE_CONTRACT_OK'

# Full poller sequence with a local Git origin and synthetic guard/API.
# No SSH, Docker, PostgreSQL, or actual production commands.
origin="$tmp"
git -C "$origin" branch -f main "$add"
git -C "$origin" branch -f production "$add"
repo_url="$origin"
state="$tmp/state"
mkdir "$state"
live_file="$tmp/live"
call_log="$tmp/guard-calls"
printf '%s\n' "$old" > "$live_file"
touch "$call_log"
enabled() { [[ "${TEST_ENABLED:-yes}" == yes ]]; }
id() { printf 'fm_deploy\n'; }
github() {
  case "$1" in
    commits/*)
      jq -c --arg sha "$add" --arg result "${TEST_CI:-success}" '
        .check_runs |= map(.head_sha=$sha | .conclusion=$result)
      ' <<< "$payload_fixture"
      ;;
    actions/workflows/*head_sha=*)
      if [[ "${TEST_FILTER_EMPTY:-no}" == yes ]]; then
        printf '{"workflow_runs":[]}\n'
      else
        github "actions/workflows/fallback"
      fi
      ;;
    actions/workflows/*)
      case "${TEST_APPROVAL:-yes}" in
        wrong_owner)
          jq -c --arg sha "$add" '.workflow_runs[0] |= (.head_sha=$sha | .triggering_actor.login="other")' <<< "$promotion_fixture"
          return
          ;;
        wrong_sha) printf '%s\n' "$promotion_fixture"; return ;;
        api_failure) return 2 ;;
      esac
      if [[ "${TEST_APPROVAL:-yes}" == yes ]]; then
        jq -c --arg sha "$add" '.workflow_runs[0].head_sha=$sha' <<< "$promotion_fixture"
      else
        printf '{"workflow_runs":[]}\n'
      fi
      ;;
    *) return 2 ;;
  esac
}
sudo() {
  [[ "$1" == -n && "$2" == "$guard" ]] || return 2
  case "$3" in
    inspect)
      printf 'Contabo pilot / current commit:\n%s\n' "$(cat "$live_file")"
      ;;
    stage)
      [[ "$4" == "$add" && "$(sha256sum | cut -d ' ' -f1)" == "$5" ]] || return 2
      echo stage >> "$call_log"
      ;;
    deploy)
      [[ "$4" == "$add" ]] || return 2
      echo deploy >> "$call_log"
      [[ "${TEST_FAIL_DEPLOY:-no}" != yes ]] || return 2
      printf '%s\n' "$4" > "$live_file"
      ;;
    *) return 2 ;;
  esac
}
curl() {
  local out="" url=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      -o) out="$2"; shift 2 ;;
      -w|--max-time|--proto) shift 2 ;;
      --silent|--show-error|--fail) shift ;;
      *) url="$1"; shift ;;
    esac
  done
  [[ "$url" == "https://saas.atendevendeia.com.br/v1/ready" ]] || return 22
  case "${TEST_READY_MODE:-ready}" in
    html)
      printf '<!doctype html><title>AI Sales SaaS</title>' > "$out"
      printf '200 text/html; charset=utf-8\n'
      ;;
    degraded)
      printf '{"status":"degraded"}' > "$out"
      printf '200 application/json\n'
      ;;
    http503)
      printf '{"status":"ready"}' > "$out"
      printf '503 application/json\n'
      ;;
    *)
      printf '{"status":"ready"}' > "$out"
      printf '200 application/json\n'
      ;;
  esac
}
payload_fixture="$payload"
promotion_fixture="$promotion"
# Every run is a subprocess, as in the installed oneshot service.
(TEST_ENABLED=no; run_pull)
[[ ! -s "$call_log" ]]
(TEST_APPROVAL=no; run_pull)
[[ ! -s "$call_log" ]]
for invalid in wrong_owner wrong_sha api_failure; do
  (TEST_FILTER_EMPTY=yes; TEST_APPROVAL="$invalid"; run_pull)
  [[ ! -s "$call_log" ]]
done
(TEST_CI=failure; run_pull)
[[ ! -s "$call_log" ]]
git -C "$origin" branch -f production "$old"
(run_pull)
[[ ! -s "$call_log" ]]
git -C "$origin" branch -f production "$add"
set +e
(set -e; TEST_FAIL_DEPLOY=yes; run_pull)
rc=$?
set -e
[[ "$rc" -ne 0 && -f "$state/recovery-required" && -f "$state/attempt-$add" ]]
[[ "$(cat "$call_log")" == $'stage\ndeploy' ]]
set +e
(set -e; run_pull)
rc=$?
set -e
[[ "$rc" -ne 0 && "$(cat "$call_log")" == $'stage\ndeploy' ]]
# Separate synthetic state models an independently clean installation.
state="$tmp/clean-state"
mkdir "$state"
: > "$call_log"
(TEST_FILTER_EMPTY=yes; run_pull)
[[ "$(cat "$live_file")" == "$add" && ! -e "$state/recovery-required" ]]
[[ "$(cat "$call_log")" == $'stage\ndeploy' ]]
grep -q "^verified $add " "$state/attempt-$add"
(run_pull)
[[ "$(cat "$call_log")" == $'stage\ndeploy' ]]
# Verify HTML SPA fallback on readiness probe fails closed and keeps recovery-required.
state="$tmp/html-probe-state"
mkdir "$state"
printf '%s\n' "$old" > "$live_file"
: > "$call_log"
set +e
(set -e; TEST_READY_MODE=html; run_pull)
rc=$?
set -e
[[ "$rc" -ne 0 && -f "$state/recovery-required" ]]
! grep -q "^verified $add " "$state/attempt-$add"
echo 'PULL_RELEASE_SEQUENCE_OK'
