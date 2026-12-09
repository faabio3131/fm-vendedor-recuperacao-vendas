"""Operações de administração: migrations, chave de cifragem e criação manual de cliente.

A criação manual serve até o recebimento de compras (Cakto/Hotmart) entrar em operação.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import psycopg

from fm_seller import privacy
from fm_seller.ai.model import AiModel, build_ai_model
from fm_seller.ai.seller import run_ai_replies
from fm_seller.channels.evolution_reconcile import reconcile_uncertain_sends
from fm_seller.channels.outbox import flush_outbox
from fm_seller.channels.social_send import build_social_senders
from fm_seller.channels.templates_gateway import TemplateGateway, build_template_gateway
from fm_seller.config import Settings, get_settings
from fm_seller.db import Database
from fm_seller.events import capture as captures
from fm_seller.events import compare as event_compare
from fm_seller.events.ingest import reprocess_failed
from fm_seller.logging_setup import setup_logging
from fm_seller.merchant.chat_worker import process_chat_charge_jobs
from fm_seller.merchant.worker import process_payment_events, reconcile_open_charges
from fm_seller.migrate import apply_migrations
from fm_seller.ops.health import check as ops_check
from fm_seller.ops.health import exit_code, pending_migrations
from fm_seller.provisioning import lifecycle
from fm_seller.provisioning.platform import reprocess_platform
from fm_seller.recovery.checkout_link import scan_confirmed_checkout_links
from fm_seller.recovery.cold import detect_cold_conversations
from fm_seller.recovery.engine import handle_event, run_due_steps
from fm_seller.recovery.senders import MessageSender, build_sender
from fm_seller.recovery.template_sync import sync_all
from fm_seller.security.crypto import SecretBox


def create_tenant(admin_url: str, name: str, email: str, plan: str, role: str = "owner") -> str:
    """Cria cliente, plano e convite para o e-mail. Usa o papel dono (admin), nunca o do app."""
    with psycopg.connect(admin_url) as conn:
        conn.execute("SELECT set_config('app.system', 'on', true)")
        tenant = conn.execute(
            "INSERT INTO tenants (name) VALUES (%s) RETURNING id", (name,)
        ).fetchone()
        assert tenant is not None
        tenant_id = tenant[0]
        conn.execute(
            "INSERT INTO tenant_plans (tenant_id, plan_key, source) VALUES (%s, %s, 'manual')",
            (tenant_id, plan),
        )
        conn.execute(
            "INSERT INTO pending_invites (tenant_id, email, role, expires_at) "
            "VALUES (%s, lower(%s), %s, %s)",
            (tenant_id, email, role, datetime.now(UTC) + timedelta(days=30)),
        )
        conn.execute(
            "INSERT INTO audit_log (tenant_id, action, target) VALUES (%s, 'tenant.created', %s)",
            (tenant_id, email),
        )
        conn.commit()
    return str(tenant_id)


def map_product(admin_url: str, provider: str, product_id: str, plan: str) -> None:
    """Liga um produto vendido na Cakto/Hotmart a um plano (dado, não código)."""
    with psycopg.connect(admin_url) as conn:
        conn.execute(
            "INSERT INTO plan_products (provider, external_product_id, plan_key) "
            "VALUES (%s, %s, %s) ON CONFLICT (provider, external_product_id) "
            "DO UPDATE SET plan_key = EXCLUDED.plan_key",
            (provider, product_id, plan),
        )
        conn.commit()


def set_grace_days(admin_url: str, plan: str, days: int) -> bool:
    """Dias em atraso antes de suspender o cliente (dado do plano). False se o plano não existe."""
    with psycopg.connect(admin_url) as conn:
        done = conn.execute(
            "UPDATE plans SET grace_days = %s WHERE key = %s", (days, plan)
        ).rowcount
        conn.commit()
    return bool(done)


def plan_status_command(settings: Settings, tenant_id: str, status: str) -> int:
    """Suspende ou reativa um cliente à mão. Não apaga nada."""
    db = Database(settings.database_admin_url)
    db.open()
    try:
        ok = lifecycle.set_plan_status(db, uuid.UUID(tenant_id), status)
    finally:
        db.close()
    print("Estado do plano:" if ok else "ERRO: cliente sem plano.", status if ok else "")
    return 0 if ok else 1


def license_command(settings: Settings, args: argparse.Namespace) -> int:
    """Billing Central: estado, reconciliação sob demanda e retorno seguro de autoridade."""
    from fm_seller.errors import AppError
    from fm_seller.licensing import authority
    from fm_seller.licensing.reconcile import cycle as license_cycle

    db = Database(settings.database_admin_url)
    db.open()
    try:
        if args.cmd == "license-status":
            with db.tx(system=True) as conn:
                rows = conn.execute(
                    "SELECT authority, state, count(*) AS n FROM commercial_links "
                    "GROUP BY authority, state ORDER BY authority, state"
                ).fetchall()
                sync = conn.execute(
                    "SELECT last_success_at, last_error, consecutive_failures "
                    "FROM license_sync_state"
                ).fetchone()
            print("Modo:", settings.fmcommand_mode)
            for r in rows:
                print(f"  {r['authority']:9} {r['state']:9} {r['n']}")
            if sync:
                print("Última reconciliação ok:", sync["last_success_at"])
                print("Falhas seguidas:", sync["consecutive_failures"])
            return 0
        if args.cmd == "license-reconcile":
            if settings.fmcommand_mode == "off":
                print("Modo off: nada a fazer.")
                return 0
            out = license_cycle(db, SecretBox(settings.secrets_keys), settings)
            print(out)
            return 0
        try:
            res = authority.release(
                db,
                settings,
                tenant_id=uuid.UUID(args.tenant),
                approved_by=args.approved_by,
                evidence=args.evidence,
            )
        except AppError as exc:
            print("ERRO:", exc.message)
            return 1
        print("Autoridade:", res)
        return 0
    finally:
        db.close()


def preflight_command(_settings: Settings | None, args: argparse.Namespace) -> int:
    """Confere o ambiente antes de subir. 0 = ok, 1 = avisos, 2 = crítico (não suba)."""
    from fm_seller.ops.preflight import run as run_preflight

    report = run_preflight(Settings, check_database=not args.no_db)
    return _print_report(report)


def smoke_command(args: argparse.Namespace) -> int:
    """Teste de fumaça de um ambiente no ar. 0 = ok, 1 = avisos, 2 = crítico."""
    from fm_seller.ops.smoke import run as run_smoke

    return _print_report(run_smoke(args.api, args.web, wait=args.wait))


def _print_report(report: Any) -> int:
    for line in report.passed:
        print("  [ok]", line)
    for f in report.findings:
        print(f"  [{'CRÍTICO' if f.level == 'critical' else 'aviso'}] {f.code}: {f.message}")
    code = exit_code(report.findings)
    print({0: "RESULTADO: OK", 1: "RESULTADO: COM AVISOS", 2: "RESULTADO: NÃO SUBA"}[code])
    return code


def capture_command(settings: Settings, args: argparse.Namespace) -> int:
    """Eventos reais capturados: listar, ver (mascarado, com a conferência), exportar fixture."""
    db = Database(settings.database_admin_url)
    db.open()
    try:
        if args.capture_cmd == "purge":
            print("Capturas expiradas apagadas:", captures.purge_expired(db))
            return 0
        if args.capture_cmd == "list":
            with db.tx(system=True) as conn:
                rows = captures.list_captures(conn, limit=args.limit, provider=args.provider)
            if not rows:
                print("Nenhum evento capturado (a captura está ligada? FM_CAPTURE_EVENTS=true).")
            for r in rows:
                print(
                    f"{r['id']}  {r['scope']:<10} {r['provider']:<8} {r['event_type']:<32} "
                    f"{r['auth_method'] or '-':<17} expira {r['expires_at']:%d/%m %H:%M}"
                )
            return 0
        with db.tx(system=True) as conn:
            found = captures.load_capture(
                conn, SecretBox(settings.secrets_keys), uuid.UUID(args.id)
            )
        if found is None:
            print("ERRO: evento não encontrado (ou já expirou).")
            return 1
        if args.capture_cmd == "show":
            print(f"Origem provada por: {found['auth_method'] or 'não registrado'}")
            print("Cabeçalhos:", json.dumps(captures.mask(found["headers"]), ensure_ascii=False))
            print("Corpo (mascarado):")
            print(json.dumps(captures.mask(found["payload"]), ensure_ascii=False, indent=2))
            print()
            print(event_compare.render(event_compare.compare(found["provider"], found["payload"])))
            return 0
        # export: fixture anonimizada para colar em apps/api/tests/fixtures/real_events/<provedor>/
        out = Path(args.out)
        if out.exists():
            print("ERRO: o arquivo já existe; escolha outro nome.")
            return 1
        fixture = {
            "provider": found["provider"],
            "event": found["event_type"],
            "origem": "captura_anonimizada",
            "auth_method": found["auth_method"],
            "payload": captures.anonymize(found["payload"]),
        }
        out.write_text(json.dumps(fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("Fixture anonimizada gravada em", out)
        return 0
    finally:
        db.close()


def _heartbeat_error(db: Database, error: str) -> None:
    """Registra o erro sem mexer em quando o último ciclo terminou bem."""
    with db.tx(system=True) as conn:
        conn.execute(
            "INSERT INTO worker_heartbeat (worker, last_cycle_at, cycles, last_error) "
            "VALUES ('recovery', 'epoch'::timestamptz, 0, %s) ON CONFLICT (worker) "
            "DO UPDATE SET last_error = EXCLUDED.last_error",
            (error,),
        )


def _heartbeat(db: Database, error: str | None) -> None:
    """Registra que o worker concluiu um ciclo com sucesso, para o alerta de worker parado."""
    with db.tx(system=True) as conn:
        conn.execute(
            "INSERT INTO worker_heartbeat (worker, last_cycle_at, cycles, last_error) "
            "VALUES ('recovery', now(), 1, %s) ON CONFLICT (worker) DO UPDATE SET "
            "last_cycle_at = now(), cycles = worker_heartbeat.cycles + 1, "
            "last_error = EXCLUDED.last_error",
            (error,),
        )


def _cycle(
    db: Database,
    box: SecretBox,
    sender: MessageSender,
    social: Mapping[str, MessageSender],
    model: AiModel,
    gateway: TemplateGateway,
    log: logging.Logger,
    settings: Settings | None = None,
) -> None:
    suspended = lifecycle.enforce_grace(db)
    captures.purge_expired(db)
    retention = privacy.purge_retention(db)
    excluded = privacy.purge_due_tenants(db)
    redone = reprocess_failed(db, box, handle_event)
    redone_platform = reprocess_platform(db, box)
    # Durable authenticated merchant events: verify via provider GET, never trust
    # webhook alone to mark paid; account credentials are tenant-bound encrypted.
    merchant_payments = process_payment_events(db, box, settings) if settings is not None else None
    merchant_reconciliation = (
        reconcile_open_charges(db, box, settings) if settings is not None else {}
    )
    evolution_confirmed = reconcile_uncertain_sends(db, settings) if settings is not None else 0
    if getattr(sender, "pilot_only", False):
        pilot_id = getattr(sender, "pilot_tenant_id", None)
        pilot_phone = getattr(sender, "pilot_phone", None)
        if (
            getattr(sender, "pilot_recovery_enabled", False)
            and isinstance(pilot_id, uuid.UUID)
            and isinstance(pilot_phone, str)
            and pilot_phone.isdecimal()
            and 10 <= len(pilot_phone) <= 15
        ):
            scope = (pilot_id, pilot_phone)
            checkout_links = scan_confirmed_checkout_links(db, pilot_scope=scope)
            cold = detect_cold_conversations(db, pilot_scope=scope)
        else:
            checkout_links = cold = 0
    else:
        protected_id = getattr(sender, "pilot_tenant_id", None)
        protected_phone = getattr(sender, "pilot_phone", None)
        exclusion = (
            (protected_id, protected_phone)
            if (
                getattr(sender, "pilot_sender", None) is not None
                and isinstance(protected_id, uuid.UUID)
                and isinstance(protected_phone, str)
            )
            else None
        )
        checkout_links = scan_confirmed_checkout_links(db, pilot_exclusion=exclusion)
        cold = detect_cold_conversations(db, pilot_exclusion=exclusion)
    stats = run_due_steps(db, box, sender)
    audios_first = _voice_step(db, box, settings, model, log)
    seller = run_ai_replies(db, model, pilot_settings=settings, box=box)
    merchant_chat = process_chat_charge_jobs(db, box, settings) if settings is not None else {}
    outbox = flush_outbox(db, box, sender, social=social)
    templates = sync_all(db, box, gateway)
    licencas = _license_step(db, box, settings, log)
    log.info(
        "ciclo",
        extra={
            "ctx": {
                "assinaturas_suspensas": suspended,
                "retencao": retention,
                "clientes_excluidos": excluded,
                "reprocessados": redone,
                "compras": redone_platform,
                "pagamentos_lojas": merchant_payments.__dict__ if merchant_payments else None,
                "conciliacao_financeira": merchant_reconciliation,
                "carrinhos_financeiros": merchant_chat,
                "conversas_frias": cold,
                "links_checkout_acompanhados": checkout_links,
                "evolution_envios_reconciliados": evolution_confirmed,
                "recuperacao": stats.__dict__,
                "vendedor": seller.__dict__,
                "saida": outbox.__dict__,
                "templates": templates.__dict__,
                "licencas": licencas,
                "audios": audios_first,
            }
        },
    )


def _voice_step(
    db: Database,
    box: SecretBox,
    settings: Settings | None,
    model: AiModel,
    log: logging.Logger,
) -> dict[str, Any]:
    """Transcreve áudios de clientes antes do vendedor IA; só ligado por FM_VOICE_TRANSCRIPTION."""
    if settings is None or not settings.voice_transcription or not hasattr(model, "transcribe"):
        return {}
    from fm_seller.channels.evolution import EvolutionClient
    from fm_seller.channels.meta_api import MetaClient
    from fm_seller.channels.voice import Transcriber, transcribe_pending

    try:
        stats = transcribe_pending(
            db,
            box,
            cast(Transcriber, model),
            MetaClient(
                base=settings.meta_graph_base,
                version=settings.meta_graph_version,
                timeout=settings.meta_timeout_seconds,
            ),
            max_bytes=settings.voice_max_bytes,
            evolution=(
                EvolutionClient(
                    base_url=settings.evolution_api_base_url,
                    api_key=settings.evolution_api_key.get_secret_value(),
                    timeout=settings.evolution_timeout_seconds,
                )
                if settings.evolution_enabled
                else None
            ),
            pilot_tenant_id=(
                uuid.UUID(settings.pilot_greeting_tenant_id)
                if settings.pilot_greeting_enabled
                else None
            ),
            pilot_phone=settings.pilot_greeting_phone if settings.pilot_greeting_enabled else "",
        )
        return dict(stats.__dict__)
    except Exception:
        log.exception("etapa de áudios falhou")
        return {"erro": "falha"}


def _license_step(
    db: Database, box: SecretBox, settings: Settings | None, log: logging.Logger
) -> dict[str, Any]:
    """Licenças do Command: só fora do modo `off`; erro aqui NUNCA derruba o ciclo do worker."""
    if settings is None or settings.fmcommand_mode == "off":
        return {}
    from fm_seller.licensing.reconcile import cycle as license_cycle

    try:
        return license_cycle(db, box, settings)
    except Exception as exc:
        log.exception("etapa de licenças falhou")
        return {"erro": type(exc).__name__}


def run_worker(interval: int, once: bool) -> None:
    """Repassa eventos que falharam e envia os passos de recuperação devidos."""
    settings = get_settings()
    setup_logging()
    log = logging.getLogger("fm_seller.worker")
    db = Database(settings.database_url)
    db.open()
    box = SecretBox(settings.secrets_keys)
    sender = build_sender(settings)
    social = build_social_senders(settings)
    model = build_ai_model(settings)
    gateway = build_template_gateway(settings)
    try:
        while True:
            try:
                _cycle(db, box, sender, social, model, gateway, log, settings)
            except Exception as exc:
                # Um ciclo com erro não derruba o worker; o erro fica no log e no batimento
                # (só o tipo: o detalhe pode ter dado de cliente). O alerta de worker parado
                # dispara se os ciclos continuarem falhando.
                log.exception("ciclo do worker falhou")
                _heartbeat_error(db, type(exc).__name__)
                if once:
                    raise
            else:
                _heartbeat(db, None)
            if once:
                return
            time.sleep(interval)
    finally:
        db.close()


def ops_check_command(settings: Settings, *, require_worker: bool) -> int:
    """Imprime os achados operacionais; agende a cada poucos minutos e alerte pelo código."""
    db = Database(settings.database_url)
    db.open()
    try:
        findings = ops_check(
            db, build_sender(settings), require_worker=require_worker, settings=settings
        )
    finally:
        db.close()
    pending = pending_migrations(settings.database_admin_url)
    for f in findings:
        print(f"[{f.level.upper()}] {f.code}: {f.message}")
    if pending:
        print("[CRITICAL] migrations_pendentes:", ", ".join(pending))
    if not findings and not pending:
        print("OK: nada a reportar.")
    return 2 if pending else exit_code(findings)


def ai_check(settings: Settings) -> int:
    """Chamada real ao modelo com um cliente de exemplo: confirma chave, modelo e formato."""
    from fm_seller.ai.check import run_check
    from fm_seller.ai.gemini import GeminiModel

    key = settings.ai_api_key.get_secret_value()
    if not key:
        print("FM_AI_API_KEY não está definida.")
        return 1
    model = GeminiModel(
        key,
        model=settings.ai_model,
        base_url=settings.ai_base_url,
        timeout=settings.ai_timeout_seconds,
        thinking_level=settings.ai_thinking_level,
    )
    print(f"modelo: {model.model}")
    report = run_check(model)
    for c in report.cases:
        if c.error is not None:
            print(f"[{c.name}] FALHOU: {c.error}")
            continue
        tokens = f"{c.tokens_in} de entrada, {c.tokens_out} de saída"
        print(f"[{c.name}] {c.ms} ms · {c.verdict} · tokens: {tokens}")
        print(f"  texto bruto: {c.raw_text!r} · offer_id={c.offer_id} · handoff={c.handoff}")
        if c.final_text:
            print(f"  texto final: {c.final_text!r}")
        if c.alert:
            print(f"  ALERTA: {c.alert}")
    print("RESULTADO:", "OK" if report.ok else "FALHOU")
    return 0 if report.ok else 1


def openai_check(settings: Settings, *, real: bool) -> int:
    """Explicit, bounded institutional smoke test, without DB or customer data."""
    from fm_seller.ai.fm_cognition import FmTurn, run_fm_cognition
    from fm_seller.ai.openai import OpenAIModel

    if not real or settings.env == "test":
        print("OpenAI: teste real exige --real fora de FM_ENV=test; nenhuma chamada efetuada.")
        return 2
    key = settings.ai_openai_api_key.get_secret_value()
    model_id = settings.ai_openai_model.strip()
    if not key.strip() or not model_id:
        print("OpenAI: configure FM_AI_OPENAI_API_KEY e FM_AI_OPENAI_MODEL.")
        return 2
    model = OpenAIModel(key, model=model_id, timeout=settings.ai_openai_timeout_seconds)
    outcome = run_fm_cognition(
        model,
        FmTurn(
            institutional_authorized=True,
            inbound_texts=("Como funciona o atendimento inicial pelo AtendeVendeIA?",),
            now_iso=datetime.now(UTC).isoformat(),
            last_inbound_id="synthetic-openai-smoke",
        ),
    )
    governed = outcome.governed
    memory = governed.updated_memory
    accepted = (
        governed.ok
        and not outcome.fallback
        and not governed.handoff
        and memory.get("products_in_focus") == ["AtendeVendeIA"]
        and "av.attendance" in memory.get("active_capabilities", ())
        and memory.get("pending_action") is None
    )
    print(
        f"OpenAI: tentativas={outcome.attempts}; "
        f"tokens_in={outcome.tokens_in}; tokens_out={outcome.tokens_out}"
    )
    print("RESULTADO:", "OK" if accepted else "FALHOU")
    if outcome.violations:
        print("Verificações:", ", ".join(outcome.violations))
    return 0 if accepted else 1


def ai_eval_command(settings: Settings, real: bool) -> int:
    """Roda as conversas de avaliação do vendedor IA. Sem `--real`: simulador, sem custo."""
    from fm_seller.ai.evaluation import evaluate
    from fm_seller.ai.gemini import GeminiModel
    from fm_seller.ai.model import SimulatedAiModel

    model: AiModel
    if real:
        key = settings.ai_api_key.get_secret_value()
        if not key:
            print("FM_AI_API_KEY não está definida; `--real` precisa da chave.")
            return 2
        model = GeminiModel(
            key,
            model=settings.ai_model,
            base_url=settings.ai_base_url,
            timeout=settings.ai_timeout_seconds,
            thinking_level=settings.ai_thinking_level,
        )
        print(f"modelo REAL: {settings.ai_model} (chamadas pagas)")
    else:
        model = SimulatedAiModel()
        print("modelo: simulador (não prova o comportamento do modelo real)")
    report = evaluate(model)
    for r in report.results:
        bad = r.critical_failures + r.warnings
        mark = "CRÍTICO" if r.critical_failures else ("aviso" if bad else "ok")
        reason = f" ({r.reason})" if r.reason else ""
        print(f"[{mark}] {r.scenario.title}: {r.outcome}{reason}")
        for c in bad:
            print(f"    - {c.name}: {c.detail}")
    total = len(report.results)
    print(f"{total} cenários · {report.critical} falhas de segurança · {report.warnings} avisos")
    print("RESULTADO:", {0: "OK", 1: "COM AVISOS", 2: "NÃO LIGUE A IA"}[report.exit_code])
    return report.exit_code


def platform_admin_command(settings: Settings, args: argparse.Namespace) -> int:
    from fm_seller import platform_admin as pa

    if args.cmd == "create-platform-admin":
        try:
            result = pa.invite_admin(settings.database_admin_url, args.email, args.days)
        except ValueError as exc:
            print("ERRO:", exc)
            return 1
        if result == "ja_existia":
            print("Essa pessoa já tem conta: virou administradora da plataforma agora.")
        else:
            print(
                f"Convite criado (vale {args.days} dias). A pessoa vira administradora no "
                "primeiro login com esse e-mail do Google."
            )
        return 0
    removed = pa.revoke_admin(settings.database_admin_url, args.email)
    print("Acesso de administrador removido." if removed else "Essa pessoa não era administradora.")
    return 0


def metrics_command(settings: Settings) -> int:
    """Números do sistema inteiro em JSON (contagens e idades, nunca conteúdo)."""
    import json

    from fm_seller import platform_admin as pa

    db = Database(settings.database_url)
    db.open()
    try:
        with db.tx(system=True) as conn:
            print(json.dumps(pa.metrics(conn), indent=2, ensure_ascii=False))
    finally:
        db.close()
    return 0


def loadtest_command(args: argparse.Namespace) -> int:
    from fm_seller.ops import loadtest

    if not loadtest.is_local(args.api) and not args.remote:
        print(
            "ERRO: o teste de carga só roda contra endereço local. Para testar um servidor de "
            "verdade, confirme com --remote (pode custar ou derrubar o que está no ar)."
        )
        return 2
    report = loadtest.run(args.api, seconds=args.seconds, concurrency=args.concurrency)
    for line in report.lines():
        print(line)
    return 1 if report.errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fm-seller")
    sub = parser.add_subparsers(dest="cmd", required=True)
    mg = sub.add_parser("migrate", help="Aplica as migrations pendentes")
    mg.add_argument("--until", help="para na migration de prefixo igual ou menor (só ensaio)")
    sub.add_parser(
        "bootstrap",
        help="Primeira subida sem terminal: papel do app, migrations, primeiro cliente",
    )
    sub.add_parser("gen-key", help="Gera uma chave de cifragem (FM_SECRETS_KEYS)")
    ct = sub.add_parser("create-tenant", help="Cria um cliente e convida o e-mail do dono")
    ct.add_argument("--name", required=True)
    ct.add_argument("--email", required=True)
    ct.add_argument("--plan", default="fase-1")
    mp = sub.add_parser("map-product", help="Liga um produto da Cakto/Hotmart a um plano")
    mp.add_argument("--provider", required=True, choices=["cakto", "hotmart", "fmcommand"])
    mp.add_argument("--product-id", required=True)
    mp.add_argument("--plan", required=True)
    ps = sub.add_parser("plan-status", help="Suspende ou reativa um cliente à mão (não apaga dado)")
    ps.add_argument("--tenant", required=True, help="id do cliente")
    ps.add_argument("--status", required=True, choices=["active", "suspended"])
    pg = sub.add_parser("plan-grace", help="Define os dias de carência em atraso de um plano")
    pg.add_argument("--plan", required=True)
    pg.add_argument("--days", required=True, type=int)
    pf = sub.add_parser(
        "preflight", help="Confere o ambiente antes de subir (0 ok, 1 avisos, 2 crítico)"
    )
    pf.add_argument("--no-db", action="store_true", help="não conecta ao banco")
    sk = sub.add_parser(
        "smoke", help="Teste de fumaça de um ambiente no ar (0 ok, 1 avisos, 2 crítico)"
    )
    sk.add_argument(
        "--api", required=True, help="endereço da API, ex.: https://fm-seller-api.onrender.com"
    )
    sk.add_argument("--web", help="endereço do painel (confere login e repasse de /v1)")
    sk.add_argument("--wait", type=float, default=90, help="segundos esperando a instância acordar")
    cp = sub.add_parser(
        "capture", help="Eventos reais de checkout capturados (exige FM_CAPTURE_EVENTS=true)"
    )
    cps = cp.add_subparsers(dest="capture_cmd", required=True)
    cl = cps.add_parser("list", help="Lista os eventos capturados")
    cl.add_argument("--provider", choices=["cakto", "hotmart"])
    cl.add_argument("--limit", type=int, default=20)
    csh = cps.add_parser("show", help="Mostra um evento (mascarado) e a conferência campo a campo")
    csh.add_argument("id")
    cex = cps.add_parser("export", help="Grava uma fixture anonimizada para os testes")
    cex.add_argument("id")
    cex.add_argument("--out", required=True)
    cps.add_parser("purge", help="Apaga as capturas que já expiraram")
    wk = sub.add_parser("worker", help="Envia passos de recuperação devidos e reprocessa falhas")
    wk.add_argument("--interval", type=int, default=30, help="segundos entre ciclos")
    wk.add_argument("--once", action="store_true", help="roda um ciclo e sai")
    cpa = sub.add_parser(
        "create-platform-admin",
        help="Dá acesso à administração da plataforma (convite para o e-mail do Google)",
    )
    cpa.add_argument("--email", required=True)
    cpa.add_argument("--days", type=int, default=7, help="validade do convite")
    rpa = sub.add_parser(
        "revoke-platform-admin", help="Tira o acesso à administração da plataforma"
    )
    rpa.add_argument("--email", required=True)
    sub.add_parser("license-status", help="Resumo das licenças do Command (somente leitura)")
    sub.add_parser("license-reconcile", help="Reconcilia agora com o Command (shadow/enforce)")
    lr = sub.add_parser(
        "license-release", help="Retorno seguro: devolve a autoridade à Cakto/Hotmart (1 cliente)"
    )
    lr.add_argument("--tenant", required=True)
    lr.add_argument("--approved-by", required=True)
    lr.add_argument("--evidence", required=True)
    sub.add_parser("metrics", help="Números do sistema inteiro em JSON (sem conteúdo de conversa)")
    lt = sub.add_parser(
        "loadtest", help="Teste de carga leve contra uma API local (números da máquina de teste)"
    )
    lt.add_argument("--api", required=True, help="endereço da API, ex.: http://localhost:8000")
    lt.add_argument("--seconds", type=float, default=10)
    lt.add_argument("--concurrency", type=int, default=10)
    lt.add_argument("--remote", action="store_true", help="aceita endereço que não é local")
    ac = sub.add_parser("ai-check", help="Testa a chave e o modelo de IA")
    ac.add_argument("--provider", choices=["gemini", "openai"], default="gemini")
    ac.add_argument("--real", action="store_true", help="autoriza o teste pago da reserva OpenAI")
    ae = sub.add_parser(
        "ai-eval",
        help="Avalia o vendedor IA com conversas sintéticas (0 ok, 1 avisos, 2 falha de segurança)",
    )
    ae.add_argument(
        "--real", action="store_true", help="usa a chave real do Gemini (chamadas pagas)"
    )
    oc = sub.add_parser(
        "ops-check",
        help="Verifica worker, filas e sincronização; sai com 0 (ok), 1 (aviso), 2 (crítico)",
    )
    oc.add_argument("--no-worker", action="store_true", help="não exige batimento do worker")
    args = parser.parse_args(argv)

    # Estes comandos não dependem de configuração válida: o preflight existe para dizer o que está
    # errado nela (sem traceback e sem eco de valores), então não carregamos Settings aqui.
    if args.cmd == "preflight":
        return preflight_command(None, args)
    if args.cmd == "smoke":
        return smoke_command(args)
    if args.cmd == "gen-key":
        print(SecretBox.generate_key_spec())
        return 0
    if args.cmd == "loadtest":
        return loadtest_command(args)

    settings = get_settings()
    if args.cmd == "migrate":
        applied = apply_migrations(settings.database_admin_url, until=args.until)
        print("Aplicadas:", ", ".join(applied) if applied else "nenhuma (já em dia)")
    elif args.cmd == "bootstrap":
        from fm_seller.bootstrap import BootstrapError, run_bootstrap

        try:
            for line in run_bootstrap(settings):
                print(line)
        except BootstrapError as exc:
            print("ERRO:", exc)
            return 1
    elif args.cmd == "create-tenant":
        tenant_id = create_tenant(settings.database_admin_url, args.name, args.email, args.plan)
        print("Cliente criado:", tenant_id)
    elif args.cmd == "map-product":
        map_product(settings.database_admin_url, args.provider, args.product_id, args.plan)
        print("Produto ligado ao plano.")
    elif args.cmd == "plan-status":
        return plan_status_command(settings, args.tenant, args.status)
    elif args.cmd == "plan-grace":
        if not 0 <= args.days <= 60 or not set_grace_days(
            settings.database_admin_url, args.plan, args.days
        ):
            print("ERRO: plano inexistente ou dias fora de 0 a 60.")
            return 1
        print("Carência definida.")
    elif args.cmd == "capture":
        return capture_command(settings, args)
    elif args.cmd == "worker":
        run_worker(args.interval, args.once)
    elif args.cmd in ("create-platform-admin", "revoke-platform-admin"):
        return platform_admin_command(settings, args)
    elif args.cmd in ("license-status", "license-reconcile", "license-release"):
        return license_command(settings, args)
    elif args.cmd == "metrics":
        return metrics_command(settings)
    elif args.cmd == "ai-check":
        if args.provider == "openai":
            return openai_check(settings, real=args.real)
        return ai_check(settings)
    elif args.cmd == "ai-eval":
        return ai_eval_command(settings, args.real)
    elif args.cmd == "ops-check":
        return ops_check_command(settings, require_worker=not args.no_worker)
    return 0


if __name__ == "__main__":
    sys.exit(main())
