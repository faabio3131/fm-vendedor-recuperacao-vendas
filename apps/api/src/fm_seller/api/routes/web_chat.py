"""Widget chat. Institutional v2 uses the same seller transaction and exact reply correlation.

The legacy API stays compatible. Institutional clients may supply a stable request_id
for retries and acknowledge the exact reply_id they received in their next request.
Neither HTTP enqueue nor a model assertion counts as receipt.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import UUID4, BaseModel, Field

from fm_seller.ai.fm_governance import commercial_content_violation
from fm_seller.ai.fm_operational import (
    FM_MANAGED_WEB_ORIGINS,
    FM_ORIGINS,
    FM_SITE,
    institutional_scope,
    institutional_tenant,
    managed_web_site,
)
from fm_seller.ai.model import AiModel
from fm_seller.ai.seller import handle_conversation_now, handle_institutional_web_now
from fm_seller.channels.inbound import OPT_OUT_REPLY, record_inbound
from fm_seller.channels.social import identity_of, upsert_social_conversation
from fm_seller.channels.web import ingest_web_message, latest_reply, valid_session_id
from fm_seller.config import Settings
from fm_seller.db import Conn
from fm_seller.errors import AppError, bad_request, forbidden, not_found
from fm_seller.provisioning import trial
from fm_seller.provisioning.lifecycle import blocks_service

router = APIRouter(tags=["web_chat"])

MAX_MESSAGE = 2000


class WebChatIn(BaseModel):
    site: str = Field(min_length=1, max_length=32)
    session_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=MAX_MESSAGE)
    request_id: uuid.UUID | None = None
    ack_reply_id: uuid.UUID | None = None


class WebChatOut(BaseModel):
    reply: str
    handoff: bool
    reply_id: uuid.UUID | None = None


class WebChatV2In(WebChatIn):
    request_id: UUID4


class WebChatV2Out(WebChatOut):
    protocol: Literal["fm-web-v2"] = "fm-web-v2"
    request_id: UUID4


@router.post("/web/chat/v2", response_model=WebChatV2Out, response_model_exclude_none=True)
def chat_v2(body: WebChatV2In, request: Request) -> WebChatV2Out:
    cfg: Settings = request.app.state.settings
    if body.site != FM_SITE or not cfg.institutional_cognition_v2_enabled:
        raise AppError(409, "protocol_unavailable", "Protocolo institucional indisponível.")
    result = chat(body, request)
    return WebChatV2Out(**result.model_dump(), request_id=body.request_id)


def _strong_session(value: str) -> bool:
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return False
    return parsed.version == 4 and value in (str(parsed), parsed.hex)


def _available(conn: Conn, tenant: uuid.UUID, conv: uuid.UUID, identity: str) -> tuple[bool, bool]:
    row = conn.execute(
        "SELECT cv.status,cv.manual_pause_until,t.status AS tenant_status,tp.status AS plan_status,"
        "COALESCE(s.ai_enabled,false) AS ai_enabled,"
        "EXISTS(SELECT 1 FROM conversations p WHERE p.tenant_id=cv.tenant_id "
        "AND p.contact_id=cv.contact_id AND p.personal_contact) AS private,"
        "EXISTS(SELECT 1 FROM suppressions sp WHERE sp.tenant_id=cv.tenant_id "
        "AND sp.identity=%s) AS suppressed "
        "FROM conversations cv JOIN tenants t ON t.id=cv.tenant_id "
        "LEFT JOIN tenant_plans tp ON tp.tenant_id=cv.tenant_id "
        "LEFT JOIN tenant_settings s ON s.tenant_id=cv.tenant_id "
        "WHERE cv.tenant_id=%s AND cv.id=%s",
        (identity, tenant, conv),
    ).fetchone()
    if row is None:
        return False, False
    return (
        bool(
            not row["private"]
            and not row["suppressed"]
            and row["tenant_status"] == "active"
            and row["plan_status"] is not None
            and not blocks_service(row["plan_status"])
            and row["ai_enabled"]
            and row["manual_pause_until"] is None
            and row["status"] in ("bot", "human")
            and trial.snapshot(conn, tenant) is None
        ),
        row["status"] == "human" and not row["private"] and not row["suppressed"],
    )


def _latest_response(
    conn: Conn, tenant: uuid.UUID, conv: uuid.UUID, response_id: uuid.UUID
) -> dict[str, Any] | None:
    # Replay is limited to the most recent exact v2 response. Receipt recording
    # is separate and must never grant an old commercial authorization.
    row = conn.execute(
        "SELECT id,body,author,direction,status,created_at,provider_message_id FROM messages "
        "WHERE tenant_id=%s AND conversation_id=%s "
        "ORDER BY created_at DESC,direction DESC,id DESC LIMIT 1",
        (tenant, conv),
    ).fetchone()
    if (
        row is None
        or row["id"] != response_id
        or row["direction"] != "out"
        or row["author"] != "bot"
        or row["status"] not in ("queued", "delivered", "read")
        or not conn.execute(
            "SELECT 1 FROM messages WHERE tenant_id=%s AND conversation_id=%s "
            "AND direction='in' AND handled AND fm_response_id=%s",
            (tenant, conv, response_id),
        ).fetchone()
    ):
        return None
    return dict(row)


def _current_handoff(
    conn: Conn, tenant: uuid.UUID, conv: uuid.UUID, response_id: uuid.UUID
) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM conversations WHERE tenant_id=%s AND id=%s AND status='human' "
            "AND fm_commercial_context->>'version'='fm-memory-v2' "
            "AND fm_commercial_context->>'response_message_id'=%s "
            "AND handoff_reason IS NOT NULL "
            "AND fm_commercial_context->>'response_handoff_reason'=handoff_reason",
            (tenant, conv, str(response_id)),
        ).fetchone()
    )


def _acknowledge(conn: Conn, tenant: uuid.UUID, conv: uuid.UUID, reply_id: uuid.UUID) -> None:
    # Session/conversation locks and availability gates are held by the caller.
    # A receipt may arrive after a subsequent inbound, but not after another
    # outbound (including a human/system response or failed output).
    row = conn.execute(
        "SELECT EXISTS(SELECT 1 FROM messages n WHERE n.tenant_id=o.tenant_id "
        "AND n.conversation_id=o.conversation_id AND n.direction='in' "
        "AND (n.created_at,n.direction,n.id)>(o.created_at,o.direction,o.id)) AS late "
        "FROM messages o WHERE o.tenant_id=%s AND o.conversation_id=%s AND o.id=%s "
        "AND o.direction='out' AND o.author='bot' AND o.status='queued' "
        "AND o.provider_message_id IS NULL "
        "AND EXISTS(SELECT 1 FROM messages i WHERE i.tenant_id=o.tenant_id "
        "AND i.conversation_id=o.conversation_id AND i.direction='in' AND i.handled "
        "AND i.fm_response_id=o.id) "
        "AND NOT EXISTS(SELECT 1 FROM messages n WHERE n.tenant_id=o.tenant_id "
        "AND n.conversation_id=o.conversation_id AND n.direction='out' "
        "AND (n.created_at,n.direction,n.id)>(o.created_at,o.direction,o.id))",
        (tenant, conv, reply_id),
    ).fetchone()
    if row is None:
        return
    conn.execute(
        "UPDATE messages SET status='delivered',provider_message_id=%s "
        "WHERE tenant_id=%s AND conversation_id=%s AND id=%s AND direction='out' "
        "AND author='bot' AND status='queued' AND provider_message_id IS NULL",
        (f"web-ack:{reply_id}", tenant, conv, reply_id),
    )
    if row["late"]:
        # Historical receipt is not proof that the intervening inbound was
        # written after delivery. Invalidate the exact old memory even if that
        # inbound will be included in the next claimed batch.
        conn.execute(
            "UPDATE conversations SET fm_commercial_context='{}'::jsonb "
            "WHERE tenant_id=%s AND id=%s "
            "AND fm_commercial_context->>'response_message_id'=%s",
            (tenant, conv, str(reply_id)),
        )


def _institutional_chat(
    conn: Conn, cfg: Settings, model: AiModel, tenant: uuid.UUID, body: WebChatIn
) -> WebChatOut:
    # Serializes all same-session requests before contact creation, even the
    # first one. Does not grant a new tenant or conversation identity.
    identity = identity_of("web", body.session_id)
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
        (f"fmav:web:session:{tenant}:{identity}",),
    )
    contact, conv = upsert_social_conversation(conn, tenant, "web", body.session_id)
    conn.execute(
        "SELECT id FROM conversations WHERE tenant_id=%s AND id=%s FOR UPDATE",
        (tenant, conv),
    )
    allowed, human = _available(conn, tenant, conv, identity)
    provider_id = (
        "web-fm-v2:"
        + hashlib.sha256(
            f"{tenant}:{body.session_id}:{body.request_id or uuid.uuid4()}".encode()
        ).hexdigest()
    )
    existing = conn.execute(
        "SELECT id,body,fm_response_id FROM messages WHERE tenant_id=%s AND conversation_id=%s "
        "AND direction='in' AND provider_message_id=%s",
        (tenant, conv, provider_id),
    ).fetchone()
    if existing:
        if existing["body"] != body.message:
            raise AppError(
                409, "request_id_conflict", "Identificador já usado para outra mensagem."
            )
        # Idempotent retry, never create a second model/outbox/cost event. Do not
        # replay an old link after a subsequent turn, opt-out or operator takeover.
        if (
            allowed
            and body.ack_reply_id is not None
            and (not human or _current_handoff(conn, tenant, conv, body.ack_reply_id))
        ):
            _acknowledge(conn, tenant, conv, body.ack_reply_id)
        prior = (
            _latest_response(conn, tenant, conv, existing["fm_response_id"])
            if allowed
            and existing["fm_response_id"]
            and (not human or _current_handoff(conn, tenant, conv, existing["fm_response_id"]))
            else None
        )
        if prior is not None:
            # Commercial conditions may have changed since composition. Never
            # replay the old checkout/price via transport retries.
            text = str(prior["body"])
            if commercial_content_violation(text) is None:
                return WebChatOut(reply=text, handoff=human, reply_id=prior["id"])
        return WebChatOut(reply="", handoff=human)

    if (
        allowed
        and body.ack_reply_id is not None
        and (not human or _current_handoff(conn, tenant, conv, body.ack_reply_id))
    ):
        _acknowledge(conn, tenant, conv, body.ack_reply_id)
    counts = {"messages": 0, "opt_outs": 0, "duplicates": 0}
    record_inbound(
        conn,
        tenant,
        contact_id=contact,
        conv_id=conv,
        identity=identity,
        text=body.message,
        message_id=provider_id,
        counts=counts,
    )
    if counts["opt_outs"]:
        # The canonical opt-out ingress creates this confirmation; never invoke
        # the model or use a stale commercial reply.
        return WebChatOut(reply=OPT_OUT_REPLY, handoff=False)
    if counts["messages"] != 1:
        return WebChatOut(reply="", handoff=False)
    # Use actual insertion time under the session lock, not transaction-start
    # time from a concurrent request that had to wait on the lock.
    row = conn.execute(
        "UPDATE messages SET created_at=clock_timestamp() WHERE tenant_id=%s "
        "AND conversation_id=%s AND direction='in' AND provider_message_id=%s RETURNING id",
        (tenant, conv, provider_id),
    ).fetchone()
    assert row is not None
    handle_institutional_web_now(conn, model, cfg, tenant, conv)
    allowed, human = _available(conn, tenant, conv, identity)
    # Join exclusively to this input's response; never SELECT latest reply
    # without correlation, including disabled/human/suppressed/limit cases.
    response = conn.execute(
        "SELECT o.id,o.body,o.status FROM messages i JOIN messages o "
        "ON o.tenant_id=i.tenant_id AND o.conversation_id=i.conversation_id "
        "AND o.id=i.fm_response_id WHERE i.tenant_id=%s AND i.conversation_id=%s "
        "AND i.id=%s AND i.direction='in' AND o.direction='out' AND o.author='bot'",
        (tenant, conv, row["id"]),
    ).fetchone()
    if not allowed or response is None or response["status"] != "queued":
        return WebChatOut(reply="", handoff=human)
    return WebChatOut(reply=str(response["body"]), handoff=human, reply_id=response["id"])


@router.post("/web/chat", response_model=WebChatOut, response_model_exclude_none=True)
def chat(body: WebChatIn, request: Request) -> WebChatOut:
    cfg: Settings = request.app.state.settings
    if not cfg.web_chat_enabled:
        raise not_found()
    tenant_map = cfg.web_chat_tenant_map
    tenant_raw = tenant_map.get(body.site)
    if tenant_raw is None:
        raise not_found("Site não reconhecido.")
    if not valid_session_id(body.session_id):
        raise bad_request("invalid_session_id", "Sessão inválida.")
    tenant_id = uuid.UUID(tenant_raw)
    db = request.app.state.db
    canonical = institutional_tenant(cfg)
    if cfg.institutional_cognition_v2_enabled and (
        body.site == FM_SITE or canonical == str(tenant_id)
    ):
        if body.site != FM_SITE or not institutional_scope(cfg, tenant_id, "web"):
            raise not_found("Site institucional não reconciliado.")
        origin = request.headers.get("origin", "")
        if origin not in FM_ORIGINS or origin not in cfg.web_chat_allowed_origins:
            raise forbidden("Origem institucional não autorizada.")
        if not _strong_session(body.session_id):
            raise bad_request("invalid_session_id", "Sessão institucional inválida.")
        if not body.message.strip():
            raise bad_request("empty_message", "Mensagem vazia.")
        with db.tx(tenant_id=tenant_id) as conn:
            return _institutional_chat(conn, cfg, request.app.state.ai_model, tenant_id, body)

    # The reserve's scope is the configured FM site/tenant pair, never a body flag.
    managed_site = managed_web_site(cfg, tenant_id)
    if managed_site is not None:
        origin = request.headers.get("origin", "")
        if (
            body.site != managed_site
            or origin not in FM_MANAGED_WEB_ORIGINS[managed_site]
            or origin not in cfg.web_chat_allowed_origins
        ):
            raise forbidden("Origem institucional não autorizada.")

    # Legacy path for ordinary tenants and for a disabled activation flag.
    message_id = uuid.uuid4().hex
    with db.tx(tenant_id=tenant_id) as conn:
        conv_id, _ = ingest_web_message(
            conn,
            tenant_id,
            session_id=body.session_id,
            text=body.message,
            message_id=message_id,
        )
    handle_conversation_now(db, request.app.state.ai_model, tenant_id, conv_id, pilot_settings=cfg)
    with db.tx(tenant_id=tenant_id) as conn:
        result = latest_reply(conn, conv_id)
    if result is None:
        return WebChatOut(
            reply="Desculpe, não consegui responder agora. Posso te atender pelo WhatsApp?",
            handoff=True,
        )
    text, handoff = result
    return WebChatOut(reply=text, handoff=handoff)
