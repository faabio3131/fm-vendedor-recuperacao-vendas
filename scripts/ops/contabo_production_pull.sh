#!/usr/bin/env bash
# Installed root-owned; systemd invokes as the existing restricted fm_deploy identity.
# Only a certified, explicitly promoted production ref may reach the existing guard.
set -euo pipefail
umask 077
export GIT_TERMINAL_PROMPT=0
repo_url=https://github.com/faabio3131/fm-vendedor-recuperacao-vendas.git
api_url=https://api.github.com/repos/faabio3131/fm-vendedor-recuperacao-vendas
owner=faabio3131
state=/var/lib/fm-atendevendeia-pull-release
enable=/etc/fm-atendevendeia-pull-release/enabled
guard=/usr/local/sbin/fm-contabo-deploy
ready_url=https://saas.atendevendeia.com.br/v1/ready
log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*"; }
valid_sha() { [[ "$1" =~ ^[0-9a-f]{40}$ ]]; }
enabled() {
  [[ -f "$enable" && ! -L "$enable" && "$(stat -c %u "$enable")" == 0 ]] || return 1
  local mode parent
  parent="$(dirname "$enable")"
  [[ -d "$parent" && ! -L "$parent" && "$(stat -c %u "$parent")" == 0 ]] || return 1
  mode="$(stat -c %a "$parent")"
  (( (8#$mode & 0022) == 0 )) || return 1
  mode="$(stat -c %a "$enable")"
  (( (8#$mode & 0022) == 0 )) || return 1
  [[ "$(cat "$enable")" == FM-PRODUCTION-PULL-ATIVO ]]
}
github() { curl --fail --silent --show-error --max-time 25 --proto '=https' "$api_url/$1"; }
# Read a complete API response before applying predicates (no partial page acceptance).
gates_ok() {
  local sha="$1" payload="$2"
  jq -e --arg sha "$sha" '
    . as $body | (.total_count | type == "number") and .total_count <= 100 and
    .total_count == (.check_runs | length) and
    ([["api","github-actions"],["web","github-actions"],["e2e","github-actions"],
      ["Cloudflare Pages","cloudflare-workers-and-pages"]] | all(.[]; . as $g |
      ($body.check_runs | map(select(.name == $g[0] and .app.slug == $g[1] and .head_sha == $sha))) as $m |
      ($m | length) > 0 and ($m | all(.[]; .status == "completed" and .conclusion == "success"))))
  ' <<< "$payload" >/dev/null
}
promotion_ok() {
  local sha="$1" payload="$2"
  jq -e --arg sha "$sha" --arg owner "$owner" '
    (.workflow_runs | type == "array") and any(.workflow_runs[];
      .head_sha == $sha and .head_branch == "main" and .event == "workflow_dispatch" and
      .status == "completed" and .conclusion == "success" and
      .actor.login == $owner and .triggering_actor.login == $owner and
      .head_repository.full_name == "faabio3131/fm-vendedor-recuperacao-vendas" and
      (.path == ".github/workflows/production-promotion.yml" or
       .path == ".github/workflows/production-promotion.yml@refs/heads/main"))
  ' <<< "$payload" >/dev/null
}
verify_promotion() {
  local sha="$1" payload
  local workflow="actions/workflows/production-promotion.yml/runs"
  if payload="$(github "$workflow?event=workflow_dispatch&head_sha=$sha&status=success&per_page=100")" &&
     promotion_ok "$sha" "$payload"; then
    return 0
  fi
  # The server-side filters can omit an existing run. Retry the bounded
  # workflow list, but keep all of the original local approval predicates.
  payload="$(github "$workflow?per_page=100")" || return 1
  promotion_ok "$sha" "$payload"
}
resolve_refs() {
  local output
  output="$(git ls-remote --heads "$repo_url" refs/heads/main refs/heads/production)" || return 1
  main_sha="$(awk '$2=="refs/heads/main"{print $1}' <<< "$output")"
  prod_sha="$(awk '$2=="refs/heads/production"{print $1}' <<< "$output")"
  valid_sha "$main_sha" || return 1
  [[ -z "$prod_sha" ]] || valid_sha "$prod_sha"
}
scan_migrations() {
  local repository="$1" old="$2" new="$3" status path
  local migrations=apps/api/src/fm_seller/migrations
  local changes
  changes="$(git -C "$repository" diff --name-status --no-renames "$old" "$new" -- "$migrations")" || return 1
  [[ -n "$changes" ]] || return 0
  while IFS=$'\t' read -r status path; do
    [[ "$status" == A && "$path" =~ ^apps/api/src/fm_seller/migrations/[0-9]{4}_[a-zA-Z0-9_]+\.sql$ ]] || return 1
    local sql
    sql="$(git -C "$repository" show "$new:$path")" || return 1
    # Conservative multiline scan; the existing executor repeats its SQL gate.
    if printf '%s' "$sql" | tr '\n\r\t' ' ' | grep -Eiq 'DROP[[:space:]]+(TABLE|COLUMN|SCHEMA|DATABASE|CONSTRAINT|INDEX|TYPE)|TRUNCATE|DELETE[[:space:]]+FROM|ALTER[[:space:]]+COLUMN[^;]*TYPE|RENAME'; then
      return 1
    fi
  done <<< "$changes"
}
inspect_live() {
  local out
  out="$(sudo -n "$guard" inspect)" || return 1
  live_sha="$(awk '/^Contabo pilot \/ current commit:$/ {getline; print; exit}' <<< "$out")"
  valid_sha "$live_sha"
}
ready_ok() {
  local body="$1" content_type="$2"
  [[ "${content_type,,}" == application/json* ]] || return 1
  jq -e 'type == "object" and .status == "ready"' <<< "$body" >/dev/null 2>&1
}
verify_ready() {
  local tmp_body http_code content_type body
  tmp_body="$(mktemp)"
  if ! read -r http_code content_type < <(
    curl --silent --show-error --max-time 15 --proto '=https' \
      -o "$tmp_body" -w '%{http_code} %{content_type}\n' "$ready_url"
  ); then
    rm -f -- "$tmp_body"
    return 1
  fi
  body="$(cat "$tmp_body")"
  rm -f -- "$tmp_body"
  [[ "$http_code" == "200" ]] || return 1
  ready_ok "$body" "$content_type"
}
run_pull() {
  if ! enabled; then log "DISABLED"; return 0; fi
  [[ "$(id -un)" == fm_deploy ]] || { log "DENIED identity"; return 2; }
  [[ -d "$state" && ! -L "$state" ]] || return 2
  exec 8>"$state/poll.lock"
  flock -n 8 || { log "POLL_BUSY"; return 0; }
  if [[ -e "$state/recovery-required" ]]; then log "RECOVERY_REQUIRED_NO_AUTOMATIC_RELEASE"; return 2; fi
  resolve_refs || { log "REF_LOOKUP_FAILED"; return 2; }
  [[ -n "$prod_sha" ]] || { log "NO_PRODUCTION_REF"; return 0; }
  [[ "$main_sha" == "$prod_sha" ]] || { log "PRODUCTION_NOT_CURRENT_MAIN"; return 0; }
  local target="$prod_sha" previous payload digest
  archive=""
  inspect_live || { log "LIVE_SHA_UNVERIFIED"; return 2; }
  previous="$live_sha"
  [[ "$target" != "$previous" ]] || { log "ALREADY_DEPLOYED:$target"; return 0; }
  if [[ -e "$state/attempt-$target" ]]; then log "PREVIOUS_ATTEMPT_REQUIRES_RECONCILIATION:$target"; return 0; fi
  payload="$(github "commits/$target/check-runs?per_page=100")" || return 2
  gates_ok "$target" "$payload" || { log "CI_NOT_GREEN:$target"; return 0; }
  verify_promotion "$target" || { log "DIRECTOR_PROMOTION_NOT_VERIFIED:$target"; return 0; }
  local cache="$state/source.git"
  if [[ ! -d "$cache" ]]; then git init --bare "$cache" >/dev/null; fi
  git -C "$cache" fetch --no-tags "$repo_url" refs/heads/main:refs/remotes/origin/main refs/heads/production:refs/remotes/origin/production
  [[ "$(git -C "$cache" rev-parse refs/remotes/origin/main)" == "$target" &&
     "$(git -C "$cache" rev-parse refs/remotes/origin/production)" == "$target" ]] || { log "REF_MOVED"; return 0; }
  git -C "$cache" merge-base --is-ancestor "$previous" "$target" || { log "NON_FAST_FORWARD"; return 2; }
  scan_migrations "$cache" "$previous" "$target" || { log "MIGRATION_REJECTED"; return 2; }
  archive="$(mktemp "$state/.archive.XXXXXXXX")"
  trap 'rm -f -- "${archive:-}"' EXIT
  git -C "$cache" archive --format=tar "$target" | gzip -n > "$archive"
  digest="$(sha256sum "$archive" | cut -d ' ' -f 1)"
  [[ "$digest" =~ ^[0-9a-f]{64}$ ]] || return 2
  resolve_refs && [[ "$main_sha" == "$target" && "$prod_sha" == "$target" ]] || { log "REF_MOVED"; return 0; }
  enabled || { log "DISABLED_BEFORE_STAGE"; return 0; }
  inspect_live && [[ "$live_sha" == "$previous" ]] || { log "LIVE_SHA_MOVED"; return 2; }
  # Record before stage: never repeat automatically after a partial deployment.
  ( set -o noclobber; printf 'started %s %s\n' "$previous" "$digest" > "$state/attempt-$target" ) || return 2
  ( set -o noclobber; printf '%s\n' "$target" > "$state/recovery-required" ) || return 2
  sudo -n "$guard" stage "$target" "$digest" < "$archive" || { log "STAGE_FAILED:$target"; return 2; }
  resolve_refs && [[ "$main_sha" == "$target" && "$prod_sha" == "$target" ]] || { log "REF_MOVED_AFTER_STAGE"; return 2; }
  enabled || { log "DISABLED_AFTER_STAGE"; return 2; }
  inspect_live && [[ "$live_sha" == "$previous" ]] || { log "LIVE_SHA_MOVED_AFTER_STAGE"; return 2; }
  payload="$(github "commits/$target/check-runs?per_page=100")" || return 2
  gates_ok "$target" "$payload" || { log "CI_CHANGED_AFTER_STAGE"; return 2; }
  sudo -n "$guard" deploy "$target" "$digest" || { log "DEPLOY_FAILED_RECONCILE:$target"; return 2; }
  inspect_live && [[ "$live_sha" == "$target" ]] || { log "DEPLOY_SHA_UNVERIFIED:$target"; return 2; }
  verify_ready || { log "READY_PROBE_FAILED:$target"; return 2; }
  printf 'verified %s %s\n' "$target" "$digest" >> "$state/attempt-$target"
  rm -- "$state/recovery-required"
  log "PRODUCTION_PULL_OK:$target"
}
if [[ "$0" == "${BASH_SOURCE[0]}" ]]; then run_pull "$@"; fi
