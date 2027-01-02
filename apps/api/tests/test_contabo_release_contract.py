"""Safety regression tests for the separately approved Contabo release workflow.

These tests are offline and never connect to the production server.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "ops" / "contabo_pilot_release.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "contabo-pilot-release.yml"
GUARD = ROOT / "scripts" / "ops" / "contabo_release_guard.sh"


def test_release_script_is_valid_bash_and_requires_two_independent_approvals() -> None:
    syntax = subprocess.run(["/bin/bash", "-n", str(SCRIPT)], check=False, capture_output=True)  # noqa: S603
    assert syntax.returncode == 0, syntax.stderr
    guard_syntax = subprocess.run(  # noqa: S603 (fixed repository script)
        ["/bin/bash", "-n", str(GUARD)], check=False, capture_output=True
    )
    assert guard_syntax.returncode == 0, guard_syntax.stderr
    text = SCRIPT.read_text()
    assert "FM_DEPLOY_APPROVE_MIGRATIONS:-}" in text
    assert "FM_DEPLOY_APPROVE_RELEASE:-}" in text
    assert "rls_invariant.sql" in text
    assert "pg_restore -U fm_owner --exit-on-error" in text
    assert "Destructive SQL in pending migration" in text
    assert '"$latest" == "$target"' in text
    assert '0017_commercial_quotas_60pct.sql" ]]' not in text
    assert '--dbname "$testdb"' in text
    assert "SOURCE_COMMIT" in text
    guard = GUARD.read_text()
    assert "sudo -S" not in guard
    assert "docker " not in guard
    assert "stage)" in guard and "deploy)" in guard and "inspect)" in guard
    assert 'exec /bin/bash "$script" deploy' in guard
    assert "docker compose down" not in text
    assert "docker volume rm" not in text


def test_release_fails_closed_without_any_credentials_or_approval() -> None:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    res = subprocess.run(  # noqa: S603 (fixed repository script)
        ["/bin/bash", str(SCRIPT), "deploy"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=5,
    )
    assert res.returncode != 0
    assert "Missing approved SHA" in res.stderr
    assert "DEPLOY_OK" not in res.stdout


def test_workflow_requires_main_exact_sha_manual_trigger_and_private_repo_safe_transport() -> None:
    text = WORKFLOW.read_text()
    assert "workflow_dispatch:" in text
    assert "pull_request:" in text
    assert "  push:" not in text  # merges must NEVER auto-deploy to Contabo
    assert "if: github.event_name == 'workflow_dispatch'" in text
    assert "inputs.operation == 'deploy'" in text
    assert "inputs.director_approved" in text
    assert "Production requires explicit director approval" in text
    assert "Waiting for CI gates" in text
    assert "environment: contabo-pilot" in text
    assert "refs/heads/main" in text
    assert "git rev-parse HEAD" in text
    assert "CONTABO_DEPLOY_ENABLED" in text
    assert "CONTABO_SSH_KNOWN_HOSTS" in text
    assert "sudo -n /usr/local/sbin/fm-contabo-deploy inspect" in text
    assert "sudo -n /usr/local/sbin/fm-contabo-deploy stage" in text
    assert "sudo -n /usr/local/sbin/fm-contabo-deploy deploy" in text
    assert "scp " not in text
    assert "StrictHostKeyChecking=yes" in text
    assert "github.actor" not in text or "GITHUB_ACTOR" in text
    assert "github.repository" in text
    assert "git archive --format=tar HEAD" in text
    assert "api web e2e" in text
    assert "deploy --auto" not in text


def test_compose_passes_ai_thinking_level_to_existing_api_and_worker() -> None:
    compose = (ROOT / "deploy" / "contabo" / "compose.yml").read_text()
    assert "FM_AI_THINKING_LEVEL: ${FM_AI_THINKING_LEVEL:-low}" in compose
    assert "x-app-env: &app-env" in compose
    assert compose.count("environment: *app-env") >= 2
    # Director-approved general launch with an independent emergency pause.
    assert 'FM_EVOLUTION_SEND_ENABLED: "true"' in compose
    assert 'FM_WHATSAPP_LIVE: "false"' in compose
    assert "FM_EVOLUTION_OUTBOUND_PAUSED: ${FM_EVOLUTION_OUTBOUND_PAUSED:-false}" in compose


def test_contabo_compose_maps_pilot_recovery_explicitly_and_defaults_off() -> None:
    compose = (ROOT / "deploy" / "contabo" / "compose.yml").read_text()
    assert "FM_PILOT_RECOVERY_ENABLED: ${FM_PILOT_RECOVERY_ENABLED:-false}" in compose
    assert 'FM_EVOLUTION_SEND_ENABLED: "true"' in compose


def test_independent_backup_requires_approval_and_valid_sha() -> None:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    for extra in (
        {},
        {"FM_DEPLOY_SHA": "bad", "FM_DEPLOY_APPROVE_BACKUP": "YES"},
        {"FM_DEPLOY_SHA": "a" * 40, "FM_DEPLOY_APPROVE_RELEASE": "YES"},
    ):
        res = subprocess.run(  # noqa: S603
            ["/bin/bash", str(SCRIPT), "backup-restore"],
            env=env | extra,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        assert res.returncode != 0
        assert "BACKUP_RESTORE_OK" not in res.stdout


def test_independent_backup_trust_boundary_and_early_exit() -> None:
    script = SCRIPT.read_text()
    guard = GUARD.read_text()
    workflow = WORKFLOW.read_text()
    for name in ("rls_not_system_readable.sql", "rls_invariant.sql"):
        query = (ROOT / "scripts" / "ops" / name).read_text().strip()
        assert query in script
    case = guard.split("  backup-restore)", 1)[1].split("  deploy)", 1)[0]
    assert '"$#" -eq 2' in case
    assert "unset FM_DEPLOY_DIGEST FM_DEPLOY_APPROVE_MIGRATIONS FM_DEPLOY_APPROVE_RELEASE" in case
    assert 'exec /bin/bash "$script" backup-restore' in case
    independent = script.split('if [[ "$mode" == "backup-restore" ]]; then', 2)[2]
    independent = independent.split('incoming="$root/incoming/', 1)[0]
    assert 'perform_backup_restore "$backup" "$last"' in independent
    assert "BACKUP_RESTORE_ALREADY_VERIFIED" in independent
    assert "Existing backup evidence checksum mismatch" in independent
    assert "BACKUP_RESTORE_OK" in independent and "exit 0" in independent
    assert "docker compose" not in independent and "docker stop" not in independent
    assert "options: [inspect, backup-restore, deploy]" in workflow
    assert "sudo -n /usr/local/sbin/fm-contabo-deploy backup-restore" in workflow
    assert "inputs.operation == 'backup-restore'" in workflow


def test_backup_restore_executes_only_isolated_operations(tmp_path: Path) -> None:
    root = tmp_path / "deployment"
    root.mkdir()
    (root / ".env").touch(mode=0o600)
    (root / "repo").mkdir()
    script = tmp_path / "release.sh"
    script.write_text(SCRIPT.read_text().replace("/home/SaaS/atendevendeia", str(root)))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    docker = bin_dir / "docker"
    docker.write_text(
        r"""#!/bin/bash
set -eu
echo "$*" >> "$MOCK_LOG"
case "$*" in
  ps*) echo fm-atendevendeia-db-1 ;;
  inspect*) echo healthy ;;
  *pg_dump*)
    [[ "$*" == *'--exclude-table-data=public.sessions'* ]] || exit 93
    echo synthetic-dump
    ;;

  *pg_restore*--list*)
    cat >/dev/null
    echo 'TABLE public schema_migrations'
    if [[ "${MOCK_FAIL:-}" == archive_sessions ]]; then
      echo '42; 0 0 TABLE DATA public sessions fm_owner'
    fi
    ;;
  *pg_restore*--dbname*)
    [[ "$*" == *'--dbname fm_release_restore_'* ]] || exit 91
    cat >/dev/null
    [[ "${MOCK_FAIL:-}" != restore ]]
    ;;
  *'CREATE DATABASE fm_release_restore_'*) ;;
  *dropdb*fm_release_restore_*) ;;
  *'SHOW server_version_num'*) echo 160010 ;;
  *'SELECT count(*) FROM public.sessions'*)
    if [[ "${MOCK_FAIL:-}" == sessions ]]; then echo 1; else echo 0; fi
    ;;
  *'SELECT version FROM schema_migrations'*) echo 0017_example.sql ;;
  *psql*fm_release_restore_*'-At')
    cat >/dev/null
    if [[ "${MOCK_FAIL:-}" == rls ]]; then echo bad_table; fi
    ;;
  *psql*fm_atendevendeia*'-At') cat >/dev/null; echo sessions ;;
  *) echo "unexpected docker operation" >&2; exit 92 ;;
esac
"""
    )
    docker.chmod(0o700)
    sha = "a" * 40
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "FM_DEPLOY_SHA": sha,
        "FM_DEPLOY_APPROVE_BACKUP": "YES",
        "MOCK_LOG": str(log),
    }

    def run(extra: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603
            ["/bin/bash", str(script), "backup-restore"],
            env=env | extra,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )

    first = run({})
    assert first.returncode == 0, first.stderr
    assert f"BACKUP_RESTORE_OK:{sha}" in first.stdout
    dump = root / "backups" / f"standalone-{sha}.tar.dump"
    marker = root / "backups" / f"standalone-{sha}.verified"
    assert dump.is_file() and marker.is_file()
    before = log.read_text()
    assert before.count("pg_dump") == 1
    assert "--exclude-table-data=public.sessions" in before
    assert "CREATE DATABASE fm_release_restore_" in before
    assert "dropdb" in before
    assert "compose" not in before and " stop " not in before
    assert "--dbname fm_atendevendeia" not in before

    again = run({})
    assert again.returncode == 0, again.stderr
    assert "BACKUP_RESTORE_ALREADY_VERIFIED" in again.stdout
    assert log.read_text().count("pg_dump") == 1

    legacy_marker = run({"MOCK_FAIL": "archive_sessions"})
    assert legacy_marker.returncode != 0
    assert "Existing backup contains session data" in legacy_marker.stderr
    assert log.read_text().count("pg_dump") == 1

    dump.write_text("corrupted")
    corrupt = run({})
    assert corrupt.returncode != 0
    assert "checksum mismatch" in corrupt.stderr
    assert log.read_text().count("pg_dump") == 1

    for failure, alternate in (
        ("restore", "b" * 40),
        ("rls", "c" * 40),
        ("sessions", "d" * 40),
    ):
        failed = run({"MOCK_FAIL": failure, "FM_DEPLOY_SHA": alternate})
        assert failed.returncode != 0
        assert not (root / "backups" / f"standalone-{alternate}.verified").exists()
        cleanup = f"dropdb -U fm_owner --if-exists --force fm_release_restore_{alternate[:8]}"
        assert cleanup in log.read_text()
        count = log.read_text().count("pg_dump")
        assert run({"FM_DEPLOY_SHA": alternate}).returncode != 0
        assert log.read_text().count("pg_dump") == count


def test_institutional_readiness_probe_rejects_spa_fallback_and_uses_saas_domain() -> None:
    pull = ROOT / "scripts" / "ops" / "contabo_production_pull.sh"
    pull_test = ROOT / "scripts" / "ops" / "test_contabo_production_pull.sh"
    for path in (pull, pull_test):
        syntax = subprocess.run(["/bin/bash", "-n", str(path)], check=False, capture_output=True)  # noqa: S603
        assert syntax.returncode == 0, syntax.stderr
    for path in (SCRIPT, pull):
        text = path.read_text()
        assert "app.atendevendeia.com.br/v1/ready" not in text
        assert "https://saas.atendevendeia.com.br/v1/ready" in text
        assert "application/json*" in text
        assert '.status == "ready"' in text
