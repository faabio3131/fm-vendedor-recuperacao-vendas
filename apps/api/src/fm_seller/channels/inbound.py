"""Registro de mensagem recebida, comum a todos os canais.

Cada canal resolve quem escreveu (contato e conversa) e passa a identidade usada no bloqueio de
contato: telefone só com dígitos no WhatsApp, `canal:id` nos canais de rede social.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from fm_seller.channels.manual_attendance import resume_if_due
from fm_seller.channels.outbound import enqueue_text
from fm_seller.db import Conn
from fm_seller.recovery.cases import stop_cold_cases
from fm_seller.recovery.optout import is_opt_out, normalize, suppress_identity

OPT_OUT_REPLY = (
    "Tudo certo: você não vai mais receber mensagens nossas. Se mudar de ideia, é só nos escrever."
)


def apply_opt_out(conn: Conn, tenant_id: uuid.UUID, conv_id: uuid.UUID, identity: str) -> None:
    suppress_identity(conn, tenant_id, identity, "opt_out")
    conn.execute(
        "UPDATE conversations SET status = 'closed', manual_pause_until=NULL, "
        "fm_commercial_context=CASE WHEN fm_commercial_context->>'version'='fm-memory-v2' "
        "THEN '{}'::jsonb ELSE fm_commercial_context END, last_inbound_at = now(), "
        "last_message_at = now() WHERE id = %s",
        (conv_id,),
    )
    enqueue_text(conn, tenant_id, conv_id, "system", OPT_OUT_REPLY)


def record_inbound(
    conn: Conn,
    tenant_id: uuid.UUID,
    *,
    contact_id: uuid.UUID,
    conv_id: uuid.UUID,
    identity: str,
    text: str,
    message_id: str,
    counts: dict[str, int],
    media_id: str | None = None,
) -> None:
    """`media_id`: áudio a transcrever. A mensagem entra já tratada (o vendedor IA espera) e o
    worker troca o texto pela transcrição; a conferência de opt-out acontece então."""
    optout = is_opt_out(text) and media_id is None
    conn.execute(
        "SELECT id FROM conversations WHERE tenant_id=%s AND id=%s FOR UPDATE",
        (tenant_id, conv_id),
    )
    resume_if_due(conn, tenant_id, conv_id)
    conversation = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM conversations pv WHERE pv.tenant_id=cv.tenant_id "
        "AND pv.contact_id=cv.contact_id AND pv.personal_contact) AS personal_contact, "
        "cv.manual_pause_until, (cv.channel='whatsapp' AND EXISTS ("
        "SELECT 1 FROM staff_handoff_settings sh WHERE sh.tenant_id=cv.tenant_id "
        "AND sh.conversation_id=cv.id AND sh.recipient_phone_sha256=%s)) AS staff_recipient "
        "FROM conversations cv WHERE tenant_id=%s AND id=%s",
        (hashlib.sha256(identity.encode()).hexdigest(), tenant_id, conv_id),
    ).fetchone()
    activate = media_id is None and normalize(text) == "ativar avisos"
    private = bool(conversation and conversation["personal_contact"])
    internal_staff = bool(conversation and conversation["staff_recipient"])
    if private and not (internal_staff and activate):
        # Do not persist body, message ID or media for excluded contacts.
        # A consent revocation still applies, silently, without sending a reply.
        if optout:
            suppress_identity(conn, tenant_id, identity, "opt_out")
            if internal_staff:
                counts["opt_outs"] += 1
        return
    if internal_staff:
        # Audio never opens the staff window or reaches transcription or sales.
        if not (activate or optout):
            return
        # For an opted-in personal number, retain only a digest of the activation
        # receipt, not its raw ID or content. Do not touch contact activity.
        receipt_id = message_id
        if private:
            digest = hashlib.sha256(f"{tenant_id}:{conv_id}:{message_id}".encode()).hexdigest()
            receipt_id = "staff-private-activation:" + digest
        internal = conn.execute(
            "INSERT INTO messages (tenant_id, conversation_id, direction, author, body, status, "
            "provider_message_id, handled) VALUES (%s,%s,'in','system','','received',%s,true) "
            "ON CONFLICT DO NOTHING RETURNING id",
            (tenant_id, conv_id, receipt_id),
        ).fetchone()
        if internal is None:
            counts["duplicates"] += 1
            return
        if optout:
            suppress_identity(conn, tenant_id, identity, "opt_out")
            counts["opt_outs"] += 1
        elif not private:
            conn.execute(
                "UPDATE conversations SET last_inbound_at=now() WHERE tenant_id=%s AND id=%s",
                (tenant_id, conv_id),
            )
        return
    paused = bool(conversation and conversation["manual_pause_until"] is not None)
    inserted = conn.execute(
        "INSERT INTO messages (tenant_id, conversation_id, direction, author, body, status, "
        "provider_message_id, handled, media_id, media_status) "
        "VALUES (%s, %s, 'in', 'customer', %s, 'received', %s, %s, %s, %s) "
        "ON CONFLICT DO NOTHING RETURNING id",
        (
            tenant_id,
            conv_id,
            text,
            message_id,
            paused or optout or media_id is not None,
            media_id if not paused else None,
            ("failed" if paused else "pending") if media_id is not None else None,
        ),
    ).fetchone()
    if inserted is None:
        counts["duplicates"] += 1
        return
    counts["messages"] += 1
    suppressed = conn.execute(
        "SELECT 1 FROM suppressions WHERE tenant_id = %s AND identity = %s", (tenant_id, identity)
    ).fetchone()
    if optout:
        apply_opt_out(conn, tenant_id, conv_id, identity)
        counts["opt_outs"] += 1
        return
    stop_cold_cases(conn, tenant_id, contact_id, datetime.now(UTC))
    # Quem escreveu reabre a conversa; o vendedor IA só volta a falar se a pessoa não foi bloqueada.
    conn.execute(
        "UPDATE conversations SET last_inbound_at = now(), last_message_at = now(), "
        "status = CASE WHEN personal_contact THEN 'human' "
        "WHEN status = 'closed' THEN 'bot' ELSE status END WHERE id = %s",
        (conv_id,),
    )
    if suppressed:
        conn.execute("UPDATE messages SET handled = true WHERE id = %s", (inserted["id"],))
