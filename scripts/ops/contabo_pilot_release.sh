#!/usr/bin/env bash
# FM Tecnologia — only the EXISTING Contabo AtendeVendeIA application.
# Does not create tenants, alter NPM/Evolution, enable sends or run a public launch.
# Transport: pinned SSH from a manually approved GitHub Actions environment.
set -euo pipefail
umask 077

mode="${1:-}"
root="/home/SaaS/atendevendeia"
db="fm-atendevendeia-db-1"
db_name="fm_atendevendeia"
compose_project="fm-atendevendeia"

if [[ "$mode" == "inspect" ]]; then
  echo "Contabo pilot / current commit:"
  if [[ -f "$root/SOURCE_COMMIT" ]]; then cat "$root/SOURCE_COMMIT"; else echo "unknown"; fi
  echo "Container states:"
  docker ps --filter "name=^/fm-atendevendeia-" --format '{{.Names}} | {{.Status}}'
  echo "Latest DB migration:"
  docker exec "$db" psql -U fm_owner -d "$db_name" -Atc \
    "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1"
  echo "No changes performed."
  exit 0
fi

# Trusted SQL is embedded in the root-owned executor, not read from a staged archive.
# Keep these queries identical to scripts/ops/rls_not_system_readable.sql and rls_invariant.sql.
backup_coverage_sql() {
  cat <<'SQL'
-- Tabelas com RLS que o modo sistema (app.system=on) NÃO consegue ler por inteiro.
-- O backup lê o banco nesse modo; uma tabela listada aqui sairia vazia ou incompleta do dump,
-- sem aviso do pg_dump. O backup.sh só aceita as exceções que ele mesmo declara.
SELECT c.relname
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'public'
   AND c.relkind = 'r'
   AND c.relrowsecurity
   AND NOT EXISTS (SELECT 1 FROM pg_policies p
                    WHERE p.schemaname = 'public' AND p.tablename = c.relname
                      AND p.cmd IN ('ALL', 'SELECT') AND p.qual LIKE '%app_system()%')
 ORDER BY c.relname;
SQL
}
backup_invariant_sql() {
  cat <<'SQL'
-- Lista as tabelas com coluna tenant_id que NÃO têm RLS ativada e forçada.
-- Resultado vazio = isolamento por cliente íntegro. Usado pelo restore_check.sh e pelos testes.
SELECT c.relname
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'public'
   AND c.relkind = 'r'
   AND EXISTS (SELECT 1 FROM pg_attribute a
                WHERE a.attrelid = c.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped)
   AND NOT (c.relrowsecurity AND c.relforcerowsecurity)
 ORDER BY c.relname;
SQL
}

# Both modes share this procedure; no build, migration or service operations here.
perform_backup_restore() (
  local backup="$1" last="$2" short="${sha:0:8}"
  local testdb="fm_release_restore_${short}_$$" restore_created=0
  local gaps toc bad_rls restored_last server_version restored_version
  [[ "$testdb" =~ ^fm_release_restore_[0-9a-f]{8}_[0-9]+$ && "$testdb" != "$db_name" ]] || exit 2
  [[ ! -e "$backup" && ! -L "$backup" ]] || { echo "Existing backup requires operator reconciliation" >&2; exit 1; }
  cleanup_restore() {
    if [[ "$restore_created" == "1" ]]; then
      docker exec "$db" dropdb -U fm_owner --if-exists --force "$testdb" >/dev/null 2>&1 || true
    fi
  }
  trap cleanup_restore EXIT
  gaps="$(backup_coverage_sql | docker exec -i -e PGOPTIONS='-c app.system=on' "$db" \
    psql -X -v ON_ERROR_STOP=1 -U fm_owner -d "$db_name" -At | paste -sd, -)"
  [[ "$gaps" == "sessions" ]] || { echo "Unsafe backup RLS coverage" >&2; exit 1; }
  server_version="$(docker exec "$db" psql -X -v ON_ERROR_STOP=1 -U fm_owner -d "$db_name" -Atc 'SHOW server_version_num')"
  [[ "$server_version" =~ ^[0-9]+$ ]] || exit 1
  echo "Creating RLS-safe production backup (protected host only; session rows excluded)."
  docker exec -e PGOPTIONS='-c app.system=on' "$db" \
    pg_dump -U fm_owner -d "$db_name" --format=custom --no-owner \
      --enable-row-security --exclude-table-data=public.sessions > "$backup"
  [[ -s "$backup" ]] || { echo "Empty backup" >&2; exit 1; }
  toc="$(docker exec -i "$db" pg_restore --list < "$backup")"
  [[ "$toc" == *"TABLE public schema_migrations"* ]] || { echo "Backup missing schema_migrations" >&2; exit 1; }
  if grep -Eq '(^|[[:space:]])TABLE DATA public sessions([[:space:]]|$)' <<<"$toc"; then
    echo "Backup contains session data; refusing restoration" >&2
    exit 1
  fi
  docker exec "$db" psql -X -U fm_owner -d postgres -v ON_ERROR_STOP=1 \
    -c "CREATE DATABASE $testdb" >/dev/null
  restore_created=1
  docker exec -i -e PGOPTIONS='-c app.system=on' "$db" \
    pg_restore -U fm_owner --exit-on-error --no-owner --enable-row-security \
    --dbname "$testdb" < "$backup" >/dev/null
  local restored_sessions
  restored_sessions="$(docker exec "$db" psql -X -v ON_ERROR_STOP=1 -U fm_owner -d "$testdb" -Atc \
    'SELECT count(*) FROM public.sessions')"
  [[ "$restored_sessions" == "0" ]] || { echo "Restored sessions must be empty" >&2; exit 1; }
  bad_rls="$(backup_invariant_sql | docker exec -i "$db" psql -X -v ON_ERROR_STOP=1 -U fm_owner -d "$testdb" -At)"
  [[ -z "$bad_rls" ]] || { echo "RLS invariant failed after restore" >&2; exit 1; }
  restored_last="$(docker exec "$db" psql -X -v ON_ERROR_STOP=1 -U fm_owner -d "$testdb" -Atc \
    'SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1')"
  [[ "$restored_last" == "$last" ]] || { echo "Restore schema version mismatch" >&2; exit 1; }
  restored_version="$(docker exec "$db" psql -X -v ON_ERROR_STOP=1 -U fm_owner -d "$testdb" -Atc 'SHOW server_version_num')"
  [[ "$restored_version" == "$server_version" ]] || { echo "Restore PostgreSQL version mismatch" >&2; exit 1; }
  docker exec "$db" dropdb -U fm_owner --if-exists --force "$testdb" >/dev/null
  restore_created=0
  echo "Isolated PostgreSQL backup restore and RLS verified. PostgreSQL=$server_version migration=$last"
)

[[ "$mode" == "deploy" || "$mode" == "backup-restore" ]] || { echo "Unsupported operation" >&2; exit 2; }
sha="${FM_DEPLOY_SHA:?Missing approved SHA}"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || exit 2
if [[ "$mode" == "backup-restore" ]]; then
  [[ "${FM_DEPLOY_APPROVE_BACKUP:-}" == "YES" ]] || { echo "Backup not explicitly approved" >&2; exit 2; }
else
  digest="${FM_DEPLOY_DIGEST:?Missing pinned source digest}"
  [[ "$digest" =~ ^[0-9a-f]{64}$ ]] || exit 2
  [[ "${FM_DEPLOY_APPROVE_MIGRATIONS:-}" == "YES" ]] || {
    echo "Production migrations were not explicitly approved." >&2; exit 2;
  }
  [[ "${FM_DEPLOY_APPROVE_RELEASE:-}" == "YES" ]] || {
    echo "Production release was not explicitly approved." >&2; exit 2;
  }
fi
for bin in docker tar sha256sum flock curl timeout; do
  command -v "$bin" >/dev/null || { echo "Missing prerequisite: $bin" >&2; exit 2; }
done

# A host-side lock prevents overlapping manual and automated promotions.
install -d -m 700 "$root/releases" "$root/backups" "$root/incoming"
exec 9>"$root/.fm_pilot_deploy.lock"
flock -n 9 || { echo "Another Contabo release is already running" >&2; exit 2; }

if [[ "$mode" == "backup-restore" ]]; then
  [[ -f "$root/.env" && -d "$root/repo" ]] || { echo "Existing deployment/environment not found" >&2; exit 1; }
  [[ "$(docker ps --filter "name=^/$db$" --format '{{.Names}}')" == "$db" ]] || exit 1
  [[ "$(docker inspect --format '{{.State.Health.Status}}' "$db")" == "healthy" ]] || exit 1
  backup="$root/backups/standalone-$sha.tar.dump"
  evidence="$root/backups/standalone-$sha.verified"
  if [[ -e "$evidence" || -L "$evidence" ]]; then
    [[ -f "$evidence" && ! -L "$evidence" && -f "$backup" && ! -L "$backup" ]] || exit 1
    read -r recorded < "$evidence"
    [[ "$recorded" =~ ^[0-9a-f]{64}$ && "$(sha256sum "$backup" | cut -d ' ' -f 1)" == "$recorded" ]] || {
      echo "Existing backup evidence checksum mismatch" >&2; exit 1;
    }
    # An old checksum marker alone is not sufficient evidence of session exclusion.
    existing_toc="$(docker exec -i "$db" pg_restore --list < "$backup")"
    [[ "$existing_toc" == *"TABLE public schema_migrations"* ]] || exit 1
    if grep -Eq '(^|[[:space:]])TABLE DATA public sessions([[:space:]]|$)' <<<"$existing_toc"; then
      echo "Existing backup contains session data; create a new certified backup" >&2
      exit 1
    fi
    echo "BACKUP_RESTORE_ALREADY_VERIFIED:$sha sha256=$recorded"
    exit 0
  fi
  last="$(docker exec "$db" psql -X -v ON_ERROR_STOP=1 -U fm_owner -d "$db_name" -Atc \
    'SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1')"
  [[ "$last" =~ ^[0-9]{4}_[a-zA-Z0-9_]+\.sql$ ]] || { echo "Unexpected schema baseline" >&2; exit 1; }
  perform_backup_restore "$backup" "$last"
  checksum="$(sha256sum "$backup" | cut -d ' ' -f 1)"
  [[ "$checksum" =~ ^[0-9a-f]{64}$ ]] || exit 1
  marker="$(mktemp "$root/backups/.verified.XXXXXXXX")"
  printf '%s\n%s\n' "$checksum" "$last" > "$marker"
  mv -- "$marker" "$evidence"
  echo "BACKUP_RESTORE_OK:$sha sha256=$checksum migration=$last"
  exit 0
fi

incoming="$root/incoming/$sha.tar.gz"
release="$root/releases/$sha"
source="$release/source"
[[ -s "$incoming" ]] || { echo "Source archive not staged" >&2; exit 1; }
actual="$(sha256sum "$incoming" | cut -d ' ' -f 1)"
[[ "$actual" == "$digest" ]] || { echo "Source digest mismatch" >&2; exit 1; }
[[ ! -e "$release" ]] || { echo "This SHA already has a release directory" >&2; exit 1; }

mkdir -m 700 "$release" "$source"
tar -xzf "$incoming" --no-same-owner -C "$source"
for item in "$source/deploy/contabo/compose.yml" "$source/scripts/ops/rls_invariant.sql" \
  "$source/scripts/ops/rls_not_system_readable.sql" \
  "$source/apps/api/src/fm_seller/migrations/0017_commercial_quotas_60pct.sql"; do
  [[ -f "$item" ]] || { echo "Incomplete source archive" >&2; exit 1; }
done
printf '%s\n' "$digest" > "$release/source.sha256"

[[ -f "$root/.env" && -d "$root/repo" ]] || {
  echo "Existing deployment/environment not found; refusing fresh bootstrap" >&2; exit 1;
}
chmod_go="$(stat -c %a "$root/.env")"
[[ "${chmod_go: -2}" == "00" ]] || {
  echo "Existing .env must not be group/world-readable" >&2; exit 1;
}
docker compose --env-file "$root/.env" -f "$source/deploy/contabo/compose.yml" config --quiet
[[ "$(docker ps --filter "name=^/$db$" --format '{{.Names}}')" == "$db" ]] || {
  echo "Canonical production database container not healthy/available" >&2; exit 1;
}
[[ "$(docker inspect --format '{{.State.Health.Status}}' "$db")" == "healthy" ]] || {
  echo "Production database is not healthy" >&2; exit 1;
}

last="$(docker exec "$db" psql -U fm_owner -d "$db_name" -Atc \
  'SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1')"
migdir="$source/apps/api/src/fm_seller/migrations"
target="$(find "$migdir" -maxdepth 1 -name '[0-9][0-9][0-9][0-9]_*.sql' -printf '%f\n' | sort | tail -1)"
[[ -n "$target" ]] || { echo "No migrations in source" >&2; exit 1; }
# Baseline must be a migration known to this source (never newer / unknown).
[[ -f "$migdir/$last" ]] || { echo "Unexpected schema baseline: $last" >&2; exit 1; }
# Block destructive SQL in pending migrations: automatic deploy never drops/renames data.
pending=0
while IFS= read -r f; do
  [[ "$f" > "$last" ]] || continue
  pending=$((pending+1))
  if grep -Eiq 'DROP[[:space:]]+(TABLE|COLUMN|SCHEMA|DATABASE|CONSTRAINT|INDEX|TYPE)|TRUNCATE|DELETE[[:space:]]+FROM|ALTER[[:space:]]+COLUMN.*TYPE|RENAME' "$migdir/$f"; then
    echo "Destructive SQL in pending migration $f; manual review required" >&2; exit 1
  fi
done < <(find "$migdir" -maxdepth 1 -name '[0-9][0-9][0-9][0-9]_*.sql' -printf '%f\n' | sort)
echo "Pending migrations: $pending (target $target)"
echo "Checked DB baseline: $last"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
short="${sha:0:8}"
backup="$root/backups/pre-ci-release-$stamp-$sha.tar.dump"
perform_backup_restore "$backup" "$last"
worker_stopped=0
cleanup() {
  if [[ "$worker_stopped" == "1" ]]; then
    docker start fm-atendevendeia-worker-1 >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

# Preserve the exact old runnable images for operator-controlled recovery.
old_api="$(docker inspect --format '{{.Image}}' fm-atendevendeia-api-1)"
old_web="$(docker inspect --format '{{.Image}}' fm-atendevendeia-web-1)"
docker tag "$old_api" "fm-atendevendeia-api:rollback-$short"
docker tag "$old_web" "fm-atendevendeia-web:rollback-$short"
echo "Rollback image tags recorded: rollback-$short."

# Builds never touch the Evolution API, NPM or their databases.
docker compose --env-file "$root/.env" -f "$source/deploy/contabo/compose.yml" \
  build api web

# Pause the sender while migrating and switching app processes.
docker stop fm-atendevendeia-worker-1 >/dev/null
worker_stopped=1
docker compose --env-file "$root/.env" -f "$source/deploy/contabo/compose.yml" \
  run --rm --no-deps api python -m fm_seller.cli migrate
latest="$(docker exec "$db" psql -U fm_owner -d "$db_name" -Atc \
  'SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1')"
[[ "$latest" == "$target" ]] || {
  echo "Database did not reach the expected target migration" >&2; exit 1;
}

docker compose --env-file "$root/.env" -f "$source/deploy/contabo/compose.yml" \
  up -d --no-deps --no-build api worker web
worker_stopped=0
for attempt in {1..30}; do
  a="$(docker inspect --format '{{.State.Health.Status}}' fm-atendevendeia-api-1 || true)"
  w="$(docker inspect --format '{{.State.Health.Status}}' fm-atendevendeia-web-1 || true)"
  r="$(docker inspect --format '{{.State.Running}}' fm-atendevendeia-worker-1 || true)"
  if [[ "$a" == "healthy" && "$w" == "healthy" && "$r" == "true" ]]; then break; fi
  sleep 4
done
[[ "$a" == "healthy" && "$w" == "healthy" && "$r" == "true" ]] || {
  echo "Application health failed. Use preserved images; NEVER auto-restore DB." >&2
  exit 1
}
ready_body="$(mktemp)"
read -r ready_code ready_ct < <(
  curl --silent --show-error --max-time 15 --proto '=https' \
    -o "$ready_body" -w '%{http_code} %{content_type}\n' \
    'https://saas.atendevendeia.com.br/v1/ready'
)
ready_payload="$(cat "$ready_body")"
rm -f -- "$ready_body"
if [[ "$ready_code" != "200" || "${ready_ct,,}" != application/json* ]] || \
   ! jq -e 'type == "object" and .status == "ready"' <<< "$ready_payload" >/dev/null 2>&1; then
  echo "Institutional readiness probe failed (code=$ready_code content_type=$ready_ct)." >&2
  exit 1
fi

# Update the operator source tree only after the new processes passed health gates.
# Preserve previous code snapshot; .env and persistent DB volume remain OUTSIDE source.
legacy="$root/releases/operator-repo-before-$short-$stamp"
mv "$root/repo" "$legacy"
ln -s "$source" "$root/repo"
printf '%s\n' "$sha" > "$root/SOURCE_COMMIT"
echo "DEPLOY_OK: $sha; DB migration: $latest; rollback images retained."
echo "Evolution/NPM/payment credentials and service flags were not modified."
