"""Temporary human ownership of an individual WhatsApp conversation."""

from __future__ import annotations

import time
import uuid
from datetime import datetime
from typing import Any

from fm_seller.db import Conn, Database


def discard_automation(conn: Conn, tenant_id: uuid.UUID, conv_id: uuid.UUID) -> None:
    conn.execute(
        "UPDATE conversations SET fm_commercial_context='{}'::jsonb "
        "WHERE tenant_id=%s AND id=%s AND fm_commercial_context->>'version'='fm-memory-v2'",
        (tenant_id, conv_id),
    )
    conn.execute(
        "UPDATE messages SET status='failed', error='atendimento_manual' "
        "WHERE tenant_id=%s AND conversation_id=%s AND direction='out' "
        "AND author IN ('bot','recovery') AND status='queued'",
        (tenant_id, conv_id),
    )
    conn.execute(
        "UPDATE messages SET handled=true, "
        "media_status=CASE WHEN media_status='pending' THEN 'failed' ELSE media_status END, "
        "media_id=CASE WHEN media_status='pending' THEN NULL ELSE media_id END "
        "WHERE tenant_id=%s AND conversation_id=%s AND direction='in' "
        "AND (NOT handled OR media_status='pending')",
        (tenant_id, conv_id),
    )


def pause_conversation(conn: Conn, tenant_id: uuid.UUID, conv_id: uuid.UUID) -> None:
    # Safety transfers, opt-outs and personal exclusions are never timed out.
    changed = conn.execute(
        "UPDATE conversations cv SET status='human', "
        "handoff_reason='operador_manual_temporario', "
        "manual_pause_until=now()+make_interval(mins=>COALESCE("
        "(SELECT manual_pause_minutes FROM tenant_settings WHERE tenant_id=cv.tenant_id),15)) "
        "WHERE cv.tenant_id=%s AND cv.id=%s AND cv.channel='whatsapp' "
        "AND NOT cv.personal_contact AND (cv.status='bot' OR "
        "(cv.status='human' AND cv.handoff_reason='operador_manual_temporario'))",
        (tenant_id, conv_id),
    ).rowcount
    if changed:
        discard_automation(conn, tenant_id, conv_id)


def record_device_reply(
    conn: Conn,
    tenant_id: uuid.UUID,
    phone: str,
    provider_id: str,
    data: dict[str, Any],
) -> None:
    # Unknown/web origin and outstanding sends are ambiguous; do not infer a
    # human takeover from them. The webhook is already authenticated and scoped.
    stamp = data.get("messageTimestamp")
    if (
        data.get("source") not in ("android", "ios")
        or not isinstance(stamp, int)
        or isinstance(stamp, bool)
        or not 0 <= time.time() - stamp <= 120
    ):
        return
    from fm_seller.channels.whatsapp import upsert_conversation

    _, conv_id = upsert_conversation(conn, tenant_id, phone, "")
    conn.execute(
        "SELECT id FROM conversations WHERE tenant_id=%s AND id=%s FOR UPDATE",
        (tenant_id, conv_id),
    )
    if conn.execute(
        "SELECT 1 FROM conversations cv JOIN conversations pv "
        "ON pv.contact_id=cv.contact_id AND pv.tenant_id=cv.tenant_id "
        "WHERE cv.tenant_id=%s AND cv.id=%s AND pv.personal_contact",
        (tenant_id, conv_id),
    ).fetchone():
        return
    if conn.execute(
        "SELECT 1 FROM messages WHERE tenant_id=%s AND (provider_message_id=%s OR "
        "(conversation_id=%s AND direction='out' AND status IN ('sending','uncertain')))",
        (tenant_id, provider_id, conv_id),
    ).fetchone():
        return
    inserted = conn.execute(
        "INSERT INTO messages(tenant_id,conversation_id,direction,author,body,status,"
        "provider_message_id) VALUES(%s,%s,'out','human',%s,'sent',%s) "
        "ON CONFLICT DO NOTHING RETURNING id",
        (tenant_id, conv_id, "[Resposta manual pelo WhatsApp]", provider_id),
    ).fetchone()
    if inserted is None:
        return
    pause_conversation(conn, tenant_id, conv_id)
    conn.execute(
        "UPDATE conversations SET last_message_at=now() WHERE tenant_id=%s AND id=%s",
        (tenant_id, conv_id),
    )


def resume_if_due(conn: Conn, tenant_id: uuid.UUID, conv_id: uuid.UUID) -> None:
    conn.execute(
        "UPDATE conversations cv SET status='bot', manual_pause_until=NULL, handoff_reason=NULL "
        "WHERE cv.tenant_id=%s AND cv.id=%s AND cv.status='human' "
        "AND cv.handoff_reason='operador_manual_temporario' AND NOT cv.personal_contact "
        "AND cv.manual_pause_until<=now() AND EXISTS (SELECT 1 FROM tenant_settings s "
        "WHERE s.tenant_id=cv.tenant_id AND s.ai_enabled) "
        "AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.tenant_id=cv.tenant_id "
        "AND m.conversation_id=cv.id AND m.direction='out' AND m.author='human' "
        "AND m.status IN ('queued','sending','uncertain')) "
        "AND NOT EXISTS (SELECT 1 FROM suppressions sp JOIN contacts ct ON ct.phone=sp.identity "
        "AND ct.tenant_id=sp.tenant_id WHERE sp.tenant_id=cv.tenant_id AND ct.id=cv.contact_id)",
        (tenant_id, conv_id),
    )


def resume_expired(db: Database, now: datetime, limit: int) -> None:
    with db.tx(system=True) as conn:
        rows = conn.execute(
            "SELECT cv.tenant_id,cv.id FROM conversations cv "
            "JOIN tenant_settings s ON s.tenant_id=cv.tenant_id AND s.ai_enabled "
            "WHERE cv.status='human' AND cv.handoff_reason='operador_manual_temporario' "
            "AND NOT cv.personal_contact AND cv.manual_pause_until<=%s "
            "AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.tenant_id=cv.tenant_id "
            "AND m.conversation_id=cv.id AND m.direction='out' AND m.author='human' "
            "AND m.status IN ('queued','sending','uncertain')) "
            "AND NOT EXISTS (SELECT 1 FROM suppressions sp JOIN contacts ct "
            "ON ct.phone=sp.identity AND ct.tenant_id=sp.tenant_id "
            "WHERE sp.tenant_id=cv.tenant_id AND ct.id=cv.contact_id) "
            "ORDER BY cv.manual_pause_until LIMIT %s",
            (now, limit),
        ).fetchall()
    for row in rows:
        with db.tx(tenant_id=row["tenant_id"]) as conn:
            resume_if_due(conn, row["tenant_id"], row["id"])
