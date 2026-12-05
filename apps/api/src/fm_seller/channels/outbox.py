"""Fila de saída de texto livre (respostas do vendedor IA, de pessoas e confirmação de saída).

Mesma garantia dos passos de recuperação: no máximo uma vez. A mensagem vira `sending` antes de
falar com o canal; resultado incerto vira `failed`, nunca é reenviado. Texto livre só vale dentro
da janela de 24 h aberta pela última mensagem do cliente (Cloud API, Messenger e
Instagram). Exceção só para resposta manual humana no Evolution/WhatsApp Web
após mensagem anterior do contato, nunca bot, recuperação ou envio em massa.

Cada conversa tem um canal. O WhatsApp usa o remetente principal; Messenger e Instagram usam o
remetente do próprio canal (`social`). Sem remetente para o canal, a mensagem NÃO sai: nunca se
manda ID de rede social por um remetente de WhatsApp.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from fm_seller.channels.outbound import HANDOFF_MESSAGE
from fm_seller.channels.reply_policy import WINDOW as WINDOW
from fm_seller.channels.reply_policy import human_reply_allowed, window_open
from fm_seller.channels.social import BY_CHANNEL, identity_of
from fm_seller.db import Database
from fm_seller.provisioning import trial
from fm_seller.provisioning.lifecycle import blocks_service
from fm_seller.recovery.senders import MessageSender, SendError
from fm_seller.security.crypto import CryptoError, SecretBox

log = logging.getLogger("fm_seller.outbox")
STUCK_AFTER = timedelta(hours=1)


@dataclass
class OutboxStats:
    claimed: int = 0
    sent: int = 0
    failed: int = 0
    reaped: int = 0


def flush_outbox(
    db: Database,
    box: SecretBox,
    sender: MessageSender,
    *,
    social: Mapping[str, MessageSender] | None = None,
    now: datetime | None = None,
    limit: int = 50,
) -> OutboxStats:
    now = now or datetime.now(UTC)
    stats = OutboxStats()
    senders: dict[str, MessageSender] = {"whatsapp": sender, **dict(social or {})}
    channels = [name for name, snd in senders.items() if snd.available]
    if not channels:
        return stats
    with db.tx(system=True) as conn:
        stats.reaped = conn.execute(
            "UPDATE messages SET status = 'uncertain', error = 'resultado_incerto' "
            "WHERE direction = 'out' AND status = 'sending' AND claimed_at < %s",
            (now - STUCK_AFTER,),
        ).rowcount
        pilot_only = getattr(sender, "pilot_only", False)
        # A pilot may only claim a bot reply to its own exact contact. Other
        # queued rows remain queued; a globally available adapter is NOT granted.
        if pilot_only:
            rows = conn.execute(
                "UPDATE messages SET status = 'sending', claimed_at = %s WHERE id IN ("
                "SELECT m.id FROM messages m JOIN conversations cv ON cv.id=m.conversation_id "
                "JOIN contacts ct ON ct.id=cv.contact_id AND ct.tenant_id=cv.tenant_id "
                "WHERE m.direction='out' AND m.status='queued' AND cv.channel='whatsapp' "
                "AND m.author='bot' AND m.tenant_id=%s AND cv.tenant_id=m.tenant_id "
                "AND (cv.status='bot' OR (cv.status='human' "
                "AND cv.handoff_reason IS NOT NULL AND m.body=%s)) AND ct.phone=%s "
                "AND cv.last_inbound_at IS NOT NULL "
                "AND m.created_at >= cv.last_inbound_at AND cv.last_inbound_at >= %s "
                "ORDER BY m.created_at LIMIT %s FOR UPDATE OF m SKIP LOCKED) "
                "RETURNING id, tenant_id, conversation_id, author, body, "
                "outbound_kind, outbound_photo_id",
                (
                    now,
                    getattr(sender, "pilot_tenant_id", None),
                    HANDOFF_MESSAGE,
                    getattr(sender, "pilot_phone", ""),
                    now - timedelta(minutes=10),
                    limit,
                ),
            ).fetchall()
        else:
            rows = conn.execute(
                "UPDATE messages SET status = 'sending', claimed_at = %s WHERE id IN ("
                "SELECT m.id FROM messages m JOIN conversations cv ON cv.id = m.conversation_id "
                "WHERE m.direction = 'out' AND m.status = 'queued' AND cv.channel = ANY(%s) "
                "ORDER BY m.created_at LIMIT %s FOR UPDATE OF m SKIP LOCKED) "
                "RETURNING id, tenant_id, conversation_id, author, body, "
                "outbound_kind, outbound_photo_id",
                (now, channels, limit),
            ).fetchall()
    for row in rows:
        stats.claimed += 1
        try:
            ok = _send_one(db, box, senders, row, now)
        except Exception:
            log.exception("erro inesperado na fila de saída")
            _finish(db, row["tenant_id"], row["id"], "failed", "erro_interno", None)
            ok = False
        if ok:
            stats.sent += 1
        else:
            stats.failed += 1
    return stats


def _finish(
    db: Database,
    tenant_id: uuid.UUID,
    message_id: uuid.UUID,
    status: str,
    error: str | None,
    provider_id: str | None,
) -> None:
    with db.tx(tenant_id=tenant_id) as conn:
        changed = conn.execute(
            "UPDATE messages SET status = %s, error = %s, provider_message_id = %s "
            "WHERE tenant_id = %s AND id = %s AND status = 'sending'",
            (status, error, provider_id, tenant_id, message_id),
        ).rowcount
    if changed and status == "sent" and provider_id:
        # Never let an optional follow-up failing roll back the verified send.
        try:
            from fm_seller.recovery.checkout_link import record_confirmed_checkout_link

            with db.tx(tenant_id=tenant_id) as conn:
                record_confirmed_checkout_link(conn, tenant_id, message_id)
        except Exception:
            log.exception("falha ao registrar acompanhamento do checkout confirmado")


def _send_one(
    db: Database,
    box: SecretBox,
    senders: Mapping[str, MessageSender],
    row: dict[str, Any],
    now: datetime,
) -> bool:
    tenant_id, message_id = row["tenant_id"], row["id"]
    if getattr(senders.get("whatsapp"), "pilot_only", False):
        pilot_sender = senders["whatsapp"]
        if row["author"] != "bot" or tenant_id != getattr(pilot_sender, "pilot_tenant_id", None):
            _finish(db, tenant_id, message_id, "failed", "piloto_nao_autorizado", None)
            return False
    with db.tx(tenant_id=tenant_id) as conn:
        ctx = conn.execute(
            "SELECT cv.channel, cv.last_inbound_at, EXISTS (SELECT 1 FROM conversations pv "
            "WHERE pv.tenant_id=cv.tenant_id AND pv.contact_id=cv.contact_id "
            "AND pv.personal_contact) AS personal_contact, cv.manual_pause_until, "
            "ct.phone, cc.external_id, "
            "t.status AS tenant_status, tp.status AS plan_status FROM conversations cv "
            "JOIN contacts ct ON ct.id = cv.contact_id "
            "LEFT JOIN contact_channels cc ON cc.contact_id = ct.id AND cc.channel = cv.channel "
            "JOIN tenants t ON t.id = cv.tenant_id "
            "LEFT JOIN tenant_plans tp ON tp.tenant_id = cv.tenant_id WHERE cv.id = %s",
            (row["conversation_id"],),
        ).fetchone()
        reason: str | None = None
        config: dict[str, str] = {}
        provider = "whatsapp_cloud"
        recipient = identity = ""
        if ctx is not None:
            channel = ctx["channel"]
            if channel == "whatsapp":
                recipient = identity = ctx["phone"] or ""
            elif channel in BY_CHANNEL and ctx["external_id"]:
                provider = BY_CHANNEL[channel].provider
                recipient = ctx["external_id"]
                identity = identity_of(channel, recipient)
        if ctx is None or not recipient:
            reason = "sem_telefone" if ctx is None or ctx["channel"] == "whatsapp" else "sem_id"
        elif ctx["channel"] not in senders:
            reason = "canal_sem_adaptador"
        elif row["author"] != "human" and ctx["personal_contact"]:
            reason = "contato_pessoal"
        elif row["author"] in ("bot", "recovery") and ctx["manual_pause_until"] is not None:
            reason = "atendimento_manual"
        elif ctx["tenant_status"] != "active":
            reason = "cliente_suspenso"
        elif row["author"] != "system" and blocks_service(ctx["plan_status"]):
            reason = "assinatura_inativa"  # só a confirmação de "SAIR" ainda sai
        elif (
            row["author"] != "system"
            and conn.execute(
                "SELECT 1 FROM suppressions WHERE tenant_id = %s AND identity = %s",
                (tenant_id, identity),
            ).fetchone()
        ):
            reason = "nao_contatar"
        if reason is None:
            if ctx is not None and ctx["channel"] == "whatsapp":
                choices = conn.execute(
                    "SELECT provider, config_encrypted FROM connections "
                    "WHERE tenant_id = %s AND provider IN ('whatsapp_cloud', 'evolution') "
                    "AND status = 'connected'",
                    (tenant_id,),
                ).fetchall()
                if len(choices) != 1:
                    reason = "canal_ambiguo" if choices else "canal_nao_conectado"
                    conn_row = None
                else:
                    conn_row = choices[0]
                    provider = conn_row["provider"]
            else:
                conn_row = conn.execute(
                    "SELECT config_encrypted, status FROM connections "
                    "WHERE tenant_id = %s AND provider = %s",
                    (tenant_id, provider),
                ).fetchone()
                if conn_row is None or conn_row["status"] != "connected":
                    reason = "canal_nao_conectado"
            if reason is None and conn_row is not None:
                try:
                    config = {
                        k: str(v)
                        for k, v in box.decrypt(
                            conn_row["config_encrypted"],
                            tenant_id=str(tenant_id),
                            provider=provider,
                        ).items()
                    }
                    config["__provider"] = provider
                    if provider == "evolution" and not getattr(
                        senders.get("whatsapp"), "evolution_enabled", False
                    ):
                        reason = "canal_sem_adaptador"
                except CryptoError:
                    reason = "credencial_ilegivel"
        if reason is None and ctx is not None:
            in_window = window_open(ctx["last_inbound_at"], now)
            manual_evolution = (
                row["author"] == "human"
                and human_reply_allowed(ctx["channel"], ctx["last_inbound_at"], provider, now)
                and ctx["channel"] == "whatsapp"
                and provider == "evolution"
            )
            if not in_window and not manual_evolution:
                reason = "janela_24h_fechada"
        route = senders.get("whatsapp")
        demo_sender: Any = getattr(route, "pilot_sender", None) or getattr(route, "evolution", None)
        if (
            reason is None
            and getattr(demo_sender, "demo_enabled", False)
            and tenant_id == getattr(demo_sender, "tenant_id", None)
            and recipient == getattr(demo_sender, "phone", None)
        ):
            from fm_seller.money import format_brl

            plans = conn.execute(
                "SELECT key, price_monthly_cents, limits->>'ai_replies_per_month' AS quota "
                "FROM plans WHERE key IN "
                "('av-essencial','av-profissional','av-escala') "
                "AND active AND price_monthly_cents > 0"
            ).fetchall()
            if (
                len(plans) != 3
                or row["author"] != "bot"
                or tenant_id != demo_sender.tenant_id
                or any(not r["quota"] or int(r["quota"]) <= 0 for r in plans)
            ):
                reason = "piloto_demo_catalogo_indisponivel"
            else:
                config["__demo_prices"] = "|".join(
                    format_brl(r["price_monthly_cents"]) for r in plans
                )
                config["__demo_quotas"] = "|".join(
                    str(r["quota"]) + "|" + f"{int(r['quota']):,}".replace(",", ".") for r in plans
                )
                # Números que o próprio cliente escreveu podem ser repetidos de volta
                # ("para o seu volume de 1.500..."); nunca valem como preço ou franquia.
                recent_in = conn.execute(
                    "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'in' "
                    "ORDER BY created_at DESC LIMIT 12",
                    (row["conversation_id"],),
                ).fetchall()
                typed = {
                    n.rstrip(".")
                    for m in recent_in
                    for n in re.findall(r"(?<!\w)[0-9][0-9.]*", m["body"] or "")
                }
                grouped = {
                    f"{int(n):,}".replace(",", ".") for n in typed if n.isdigit() and len(n) <= 9
                }
                config["__demo_echo"] = "|".join(sorted(typed | grouped))
                # Links de pagamento cadastrados da própria FM (planos AtendeVendeIA).
                links = conn.execute(
                    "SELECT payment_url FROM offers WHERE tenant_id = %s AND active "
                    "AND payment_url LIKE 'https://%%'",
                    (tenant_id,),
                ).fetchall()
                config["__demo_links"] = "|".join(str(r["payment_url"]) for r in links)
    if (
        getattr(senders.get("whatsapp"), "pilot_only", False)
        and ctx is not None
        and recipient != getattr(senders["whatsapp"], "pilot_phone", "")
    ):
        reason = "piloto_nao_autorizado"
    if reason is not None or ctx is None:
        _finish(db, tenant_id, message_id, "failed", reason, None)
        return False
    # Shared cap across chatbot and recovery. Human replies and system opt-out receipts
    # never consume the trial; only automated outbound messages are metered.
    reserved = "paid"
    if row["author"] in ("bot", "recovery"):
        reserved = trial.reserve(db, tenant_id, source_kind="bot", source_id=message_id, now=now)
        if reserved not in ("paid", "reserved"):
            _finish(db, tenant_id, message_id, "failed", "trial_limit_or_expired", None)
            return False
    try:
        if row["outbound_kind"] == "offer_photo":
            if ctx["channel"] != "whatsapp" or provider != "evolution":
                raise SendError("Envio de fotos requer o WhatsApp Evolution conectado.")
            photo_id = row["outbound_photo_id"]
            if photo_id is None:
                raise SendError("Foto removida do catálogo antes do envio.")
            with db.tx(tenant_id=tenant_id) as conn:
                photo = conn.execute(
                    "SELECT ph.bytes FROM offer_photos ph JOIN offers o "
                    "ON o.id=ph.offer_id AND o.tenant_id=ph.tenant_id "
                    "WHERE ph.tenant_id=%s AND ph.id=%s AND o.active",
                    (tenant_id, photo_id),
                ).fetchone()
            if photo is None:
                raise SendError("Foto indisponível no catálogo.")
            send_image = getattr(senders["whatsapp"], "send_image", None)
            if not callable(send_image):
                raise SendError("Este canal não suporta envio de imagem.")
            provider_id = send_image(config, recipient, row["body"], bytes(photo["bytes"]))
        else:
            provider_id = senders[ctx["channel"]].send_text(config, recipient, row["body"])
    except SendError as exc:
        _finish(db, tenant_id, message_id, "failed", str(exc)[:200], None)
        if reserved == "reserved":
            trial.finalize(db, tenant_id, source_kind="bot", source_id=message_id, outcome="failed")
        return False
    except Exception as exc:
        log.exception("envio com resultado incerto; não repetir automaticamente")
        _finish(
            db, tenant_id, message_id, "uncertain", f"resultado_incerto: {type(exc).__name__}", None
        )
        if reserved == "reserved":
            trial.finalize(
                db, tenant_id, source_kind="bot", source_id=message_id, outcome="uncertain"
            )
        return False
    _finish(db, tenant_id, message_id, "sent", None, provider_id)
    if reserved == "reserved":
        trial.finalize(db, tenant_id, source_kind="bot", source_id=message_id, outcome="sent")
    return True
