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
echo 'PULL_RELEASE_CONTRACT_OK'
