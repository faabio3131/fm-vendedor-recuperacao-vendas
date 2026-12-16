"""Tenant-scoped staff consent and internal alerts through the standard outbox."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, datetime
from typing import Any, TypedDict
from urllib.parse import urlsplit

from fm_seller.channels.reply_policy import window_open
from fm_seller.channels.whatsapp import upsert_conversation
from fm_seller.config import Settings
from fm_seller.db import Conn, Database
from fm_seller.errors import bad_request
from fm_seller.security.restricted import require_owner
from fm_seller.services import Principal, audit

STAFF_ALERT = "Aviso automático: há um atendimento aguardando a equipe. Abra a fila de conversas: "

_ELIGIBLE = (
    " FROM conversations cv "
    "JOIN contacts ct ON ct.id=cv.contact_id AND ct.tenant_id=cv.tenant_id "
    "WHERE cv.tenant_id=%s AND cv.channel='whatsapp' "
    "AND cv.manual_pause_until IS NULL "
    "AND ct.phone IS NOT NULL AND ct.phone<>'' "
    "AND NOT EXISTS (SELECT 1 FROM suppressions sp WHERE sp.tenant_id=cv.tenant_id "
    "AND sp.identity=ct.phone) "
)
# Ordinary personal traffic must never renew the opt-in window. Only a
# verified text command recorded by record_inbound can open it.
_COLUMNS = (
    "SELECT cv.id,cv.contact_id,ct.phone,CASE WHEN EXISTS ("
    "SELECT 1 FROM conversations pc WHERE pc.tenant_id=cv.tenant_id "
    "AND pc.contact_id=cv.contact_id AND pc.personal_contact) THEN ("
    "SELECT max(m.created_at) FROM messages m WHERE m.tenant_id=cv.tenant_id "
    "AND m.conversation_id=cv.id AND m.direction='in' AND m.author='system' "
    "AND m.provider_message_id LIKE 'staff-private-activation:%%') "
    "ELSE cv.last_inbound_at END AS last_inbound_at"
)


class StaffHandoffStatus(TypedDict):
    configured: bool
    enabled: bool
    masked_phone: str | None
    window_open: bool


def _phone_digest(phone: str) -> str:
    return hashlib.sha256(phone.encode("ascii")).hexdigest()


def _normalize_phone(phone: object) -> str:
    if (
        isinstance(phone, str)
        and len(phone) <= 48
        and re.fullmatch(r"\+?[0-9 ()-]+", phone.strip())
    ):
        digits = re.sub(r"[^0-9]", "", phone)
        if re.fullmatch(r"[1-9][0-9]{7,14}", digits):
            return digits
    raise bad_request("staff_phone_invalid", "Informe um número internacional válido, com DDI.")


def retire_staff_inbound(conn: Conn, tenant_id: uuid.UUID, conv_id: uuid.UUID) -> None:
    """Under the conversation lock, retire automation without erasing customer history."""
    conn.execute(
        "UPDATE messages SET handled=true, media_id=NULL, "
        "media_status=CASE WHEN media_status='pending' THEN 'failed' ELSE media_status END "
        "WHERE tenant_id=%s AND conversation_id=%s AND direction='in' "
        "AND (NOT handled OR media_status='pending')",
        (tenant_id, conv_id),
    )


def staff_destination(conn: Conn, tenant_id: uuid.UUID) -> dict[str, Any] | None:
    config = conn.execute(
        "SELECT conversation_id,recipient_phone_sha256 FROM staff_handoff_settings "
        "WHERE tenant_id=%s",
        (tenant_id,),
    ).fetchone()
    if config is None:
        return None
    destination = conn.execute(
        _COLUMNS + _ELIGIBLE + "AND cv.id=%s",
        (tenant_id, config["conversation_id"]),
    ).fetchone()
    if destination is None:
        return None
    phone = destination["phone"]
    if not re.fullmatch(r"[1-9][0-9]{7,14}", phone):
        return None
    return destination if _phone_digest(phone) == config["recipient_phone_sha256"] else None


def _status(row: dict[str, Any] | None, *, configured: bool = False) -> StaffHandoffStatus:
    if row is None:
        return {
            "configured": configured,
            "enabled": False,
            "masked_phone": None,
            "window_open": False,
        }
    return {
        "configured": True,
        "enabled": True,
        "masked_phone": "•••• " + row["phone"][-4:],
        "window_open": window_open(row["last_inbound_at"], datetime.now(UTC)),
    }


def get_staff_handoff(db: Database, principal: Principal) -> StaffHandoffStatus:
    require_owner(principal)
    with db.tx(tenant_id=principal.tenant_id, user_id=principal.user_id) as conn:
        destination = staff_destination(conn, principal.tenant_id)
        if destination is not None:
            return _status(destination)
        configured = conn.execute(
            "SELECT 1 FROM staff_handoff_settings WHERE tenant_id=%s", (principal.tenant_id,)
        ).fetchone()
        return _status(None, configured=configured is not None)


def put_staff_handoff(db: Database, principal: Principal, body: object) -> StaffHandoffStatus:
    require_owner(principal)
    if (
        not isinstance(body, dict)
        or set(body) != {"phone", "consent_confirmed"}
        or type(body["consent_confirmed"]) is not bool
    ):
        raise bad_request(
            "staff_destination_invalid", "Informe o número e a confirmação de consentimento."
        )
    tenant_id = principal.tenant_id
    phone = body["phone"]
    with db.tx(tenant_id=tenant_id, user_id=principal.user_id) as conn:
        if phone is None:
            conn.execute("DELETE FROM staff_handoff_settings WHERE tenant_id=%s", (tenant_id,))
            audit(
                conn,
                tenant_id=tenant_id,
                actor=principal.user_id,
                action="fm.staff_handoff.disabled",
            )
            return _status(None)
        if body["consent_confirmed"] is not True:
            raise bad_request("staff_consent_required", "Confirme o consentimento da equipe.")
        digits = _normalize_phone(phone)
        # The conversation is just the existing WhatsApp transport record.
        # Do not create a human handoff or send a message when saving a recipient.
        _, conversation_id = upsert_conversation(conn, tenant_id, digits, "")
        selected = conn.execute(
            _COLUMNS + _ELIGIBLE + "AND cv.id=%s FOR UPDATE OF cv",
            (tenant_id, conversation_id),
        ).fetchone()
        if selected is None:
            raise bad_request(
                "staff_destination_unavailable",
                "Este número está indisponível para avisos. "
                "Use outro contato interno autorizado ou verifique se o contato está bloqueado.",
            )
        conn.execute(
            "INSERT INTO staff_handoff_settings(tenant_id,conversation_id,recipient_phone_sha256) "
            "VALUES(%s,%s,%s) ON CONFLICT (tenant_id) DO UPDATE SET "
            "conversation_id=EXCLUDED.conversation_id, "
            "recipient_phone_sha256=EXCLUDED.recipient_phone_sha256",
            (tenant_id, selected["id"], _phone_digest(digits)),
        )
        retire_staff_inbound(conn, tenant_id, conversation_id)
        audit(conn, tenant_id=tenant_id, actor=principal.user_id, action="fm.staff_handoff.enabled")
        return _status(selected)


def enqueue_staff_handoff(
    conn: Conn, cfg: Settings, tenant_id: uuid.UUID, source_id: uuid.UUID, now: datetime
) -> None:
    """Called under the source conversation lock, only at explicit transition."""
    configured = conn.execute(
        "SELECT 1 FROM staff_handoff_settings WHERE tenant_id=%s", (tenant_id,)
    ).fetchone()
    if configured is None:
        return
    try:
        origin = urlsplit(cfg.web_origin)
    except ValueError:
        return
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username
        or origin.password
        or origin.path not in ("", "/")
        or origin.query
        or origin.fragment
    ):
        return
    destination = staff_destination(conn, tenant_id)
    source = conn.execute(
        "SELECT contact_id FROM conversations WHERE id=%s AND tenant_id=%s "
        "AND status='human' AND handoff_reason='pediu_atendente'",
        (source_id, tenant_id),
    ).fetchone()
    reason = ""
    if destination is None or source is None or source["contact_id"] == destination["contact_id"]:
        reason = "staff_contact_unavailable"
    elif not window_open(destination["last_inbound_at"], now):
        reason = "staff_whatsapp_window_closed"
    if reason or destination is None:
        audit(
            conn,
            tenant_id=tenant_id,
            actor=None,
            action="fm.staff_handoff.not_queued",
            target=str(source_id),
            detail={"reason": reason},
        )
        return
    alert = conn.execute(
        "INSERT INTO messages (tenant_id,conversation_id,direction,author,body,status,staff_alert) "
        "VALUES (%s,%s,'out','human',%s,'queued',true) RETURNING id",
        (tenant_id, destination["id"], STAFF_ALERT + cfg.web_origin.rstrip("/") + "/inbox"),
    ).fetchone()
    assert alert is not None
    audit(
        conn,
        tenant_id=tenant_id,
        actor=None,
        action="fm.staff_handoff.queued",
        target=str(source_id),
        detail={"message_id": str(alert["id"])},
    )
