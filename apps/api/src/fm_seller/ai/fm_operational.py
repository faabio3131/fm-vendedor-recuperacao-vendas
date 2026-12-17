"""Canonical FM v2 caller: one tenant transaction, one governed outbound.

No provider send is performed here. The existing outbox remains the only WhatsApp
delivery authority. The web route can acknowledge an exact returned response;
a queued/sent/uncertain WhatsApp message is never proof of delivery.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from psycopg.types.json import Jsonb

from fm_seller.ai import portfolio, usage
from fm_seller.ai.fm_cognition import (
    FmTurn,
    first_contact_greeting,
    introduce_first_contact,
    resolve_beauty_discovery,
    resolve_catalogue_price,
    resolve_iron_tier,
    resolve_registered_knowledge,
    run_fm_cognition,
)
from fm_seller.ai.fm_governance import FmModelOutput, GovernedResult, validate_and_compose
from fm_seller.channels.outbound import enqueue_text
from fm_seller.channels.reply_policy import connected_whatsapp_provider, window_open
from fm_seller.channels.staff_handoff import enqueue_staff_handoff
from fm_seller.config import Settings
from fm_seller.contact_names import clean_name
from fm_seller.db import Conn
from fm_seller.provisioning import trial
from fm_seller.services import audit

FM_SITE = "fm"
FM_ORIGINS = frozenset(("https://fmtecnologiaia.com.br", "https://www.fmtecnologiaia.com.br"))
FM_MANAGED_WEB_ORIGINS = {
    "fm": FM_ORIGINS,
    "nfcore": frozenset(("https://nfcore.com.br", "https://www.nfcore.com.br")),
    "ironfit": frozenset(("https://ironfitcore.com.br", "https://www.ironfitcore.com.br")),
    "kordena": frozenset(("https://kordenaia.com.br", "https://www.kordenaia.com.br")),
}


def managed_web_site(cfg: Settings | None, tenant_id: uuid.UUID) -> str | None:
    """The explicit FM fallback opt-in covers only uniquely mapped official web tenants."""
    if (
        cfg is None
        or not cfg.web_chat_enabled
        or not (cfg.ai_openai_fallback_enabled or cfg.ai_openai_primary_enabled)
    ):
        return None
    matches = [slug for slug, mapped in cfg.web_chat_tenant_map.items() if mapped == str(tenant_id)]
    if len(matches) != 1:
        return None
    site = matches[0]
    if not FM_MANAGED_WEB_ORIGINS.get(site, frozenset()).intersection(cfg.web_chat_allowed_origins):
        return None
    return site


def institutional_tenant(cfg: Settings | None) -> str | None:
    if cfg is None or cfg.institutional_cognition_v2_enabled is not True:
        return None
    return _canonical_tenant(cfg)


def _whatsapp_default_tenant(cfg: Settings | None) -> str | None:
    if cfg is None or cfg.institutional_cognition_v2_whatsapp is not True:
        return None
    return _canonical_tenant(cfg)


def _canonical_tenant(cfg: Settings) -> str | None:
    try:
        parsed = uuid.UUID(cfg.pilot_greeting_tenant_id)
    except (ValueError, AttributeError, TypeError):
        return None
    return str(parsed) if parsed.int and str(parsed) == cfg.pilot_greeting_tenant_id else None


def institutional_scope(cfg: Settings | None, tenant_id: uuid.UUID, channel: str) -> bool:
    if channel == "whatsapp":
        canonical_whatsapp = institutional_tenant(cfg) or _whatsapp_default_tenant(cfg)
        return canonical_whatsapp is not None and str(tenant_id) == canonical_whatsapp
    canonical = institutional_tenant(cfg)
    if canonical is None or str(tenant_id) != canonical or cfg is None:
        return False
    if channel == "whatsapp":
        return True
    if channel != "web" or not cfg.web_chat_enabled:
        return False
    mapping = cfg.web_chat_tenant_map
    return mapping.get(FM_SITE) == canonical and all(
        slug == FM_SITE or mapped != canonical for slug, mapped in mapping.items()
    )


def _uuid(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _delivery_proven(row: Mapping[str, Any], channel: str) -> bool:
    if row["direction"] != "out" or row["author"] != "bot":
        return False
    if row["status"] not in ("delivered", "read"):
        return False
    # Web acknowledgements are persisted only by the session-bound route.
    if channel == "web":
        return bool(row["provider_message_id"] == f"web-ack:{row['id']}")
    return bool(row["provider_message_id"])


def _context(
    conn: Conn,
    tenant_id: uuid.UUID,
    conv_id: uuid.UUID,
    channel: str,
    inbound_ids: list[uuid.UUID],
    memory: Mapping[str, Any],
) -> tuple[tuple[tuple[str, str], ...], str, bool, Mapping[str, Any]]:
    # Do not give current batch twice. Failed, queued, uncertain, human and system
    # outbound are not assistant history. The newest prior row is also the
    # continuity barrier: intervening inbound/human/failed output invalidates consent.
    previous = conn.execute(
        "SELECT id,direction,author,body,status,provider_message_id "
        "FROM messages WHERE tenant_id=%s AND conversation_id=%s AND NOT(id=ANY(%s)) "
        "ORDER BY created_at DESC, direction DESC, id DESC LIMIT 1",
        (tenant_id, conv_id, inbound_ids),
    ).fetchone()
    rows = conn.execute(
        "SELECT id,direction,author,body,status,provider_message_id "
        "FROM messages WHERE tenant_id=%s AND conversation_id=%s AND NOT(id=ANY(%s)) "
        "AND (direction='in' OR (direction='out' AND author='bot' "
        "AND status IN ('delivered','read'))) "
        "ORDER BY created_at DESC,direction DESC,id DESC LIMIT 12",
        (tenant_id, conv_id, inbound_ids),
    ).fetchall()
    history = tuple(
        ("customer" if row["direction"] == "in" else "assistant", str(row["body"]))
        for row in reversed(rows)
        if row["direction"] == "in" or _delivery_proven(row, channel)
    )
    if previous is None or not _delivery_proven(previous, channel):
        return history, "", False, {}
    last_input = _uuid(memory.get("last_inbound_id"))
    if (
        memory.get("version") != "fm-memory-v2"
        or str(previous["id"]) != memory.get("response_message_id")
        or last_input is None
        or not conn.execute(
            "SELECT 1 FROM messages WHERE tenant_id=%s AND conversation_id=%s "
            "AND id=%s AND direction='in' AND handled AND fm_response_id=%s",
            (tenant_id, conv_id, last_input, previous["id"]),
        ).fetchone()
    ):
        # A real earlier legacy reply may support ordinary name/context evidence,
        # but cannot carry pending v2 authorizations.
        return history, str(previous["body"]), True, {}
    return history, str(previous["body"]), True, memory


HOURLY_LIMIT_NOTICE = (
    "Recebi suas mensagens! Estou com muitas conversas agora e continuo com você "
    "em alguns minutos. Se preferir, escreva atendimento humano."
)


def _defer(conn: Conn, tenant_id: uuid.UUID, conv_id: uuid.UUID, ids: list[uuid.UUID]) -> str:
    conn.execute(
        "UPDATE messages SET handled=false WHERE tenant_id=%s AND conversation_id=%s "
        "AND direction='in' AND id=ANY(%s) AND fm_response_id IS NULL",
        (tenant_id, conv_id, ids),
    )
    return "ignored"


def _set_human(conn: Conn, tenant_id: uuid.UUID, conv_id: uuid.UUID, reason: str) -> None:
    conn.execute(
        "UPDATE conversations SET status='human',manual_pause_until=NULL,handoff_reason=%s "
        "WHERE tenant_id=%s AND id=%s",
        (reason, tenant_id, conv_id),
    )


def _persist(
    conn: Conn,
    tenant_id: uuid.UUID,
    conv_id: uuid.UUID,
    contact_id: uuid.UUID,
    ids: list[uuid.UUID],
    governed: GovernedResult,
    *,
    attempts: int,
    fallback: bool,
    violations: tuple[str, ...],
    source: str = "cognition",
) -> str:
    if not governed.ok or not governed.final_text.strip():
        # No rejected text, name, action or memory can escape.
        audit(
            conn,
            tenant_id=tenant_id,
            actor=None,
            action="fm.cognition.rejected",
            target=str(conv_id),
            detail={"attempts": attempts, "violations": list(violations), "fallback": fallback},
        )
        return "ignored"
    response_id = enqueue_text(conn, tenant_id, conv_id, "bot", governed.final_text)
    conn.execute(
        "UPDATE messages SET created_at=clock_timestamp() "
        "WHERE tenant_id=%s AND conversation_id=%s AND id=%s",
        (tenant_id, conv_id, response_id),
    )
    projection = {
        **governed.updated_memory,
        "response_message_id": str(response_id),
        "response_handoff_reason": governed.handoff_reason if governed.handoff else None,
    }
    conn.execute(
        "UPDATE conversations SET fm_commercial_context=%s,last_message_at=clock_timestamp() "
        "WHERE tenant_id=%s AND id=%s",
        (Jsonb(projection), tenant_id, conv_id),
    )
    if governed.detected_name:
        conn.execute(
            "UPDATE contacts SET name=%s WHERE tenant_id=%s AND id=%s "
            "AND (name IS NULL OR lower(trim(name)) IN ('','none','null','undefined','sem nome'))",
            (governed.detected_name, tenant_id, contact_id),
        )
    changed = conn.execute(
        "UPDATE messages SET fm_response_id=%s WHERE tenant_id=%s AND conversation_id=%s "
        "AND direction='in' AND id=ANY(%s) AND handled AND fm_response_id IS NULL",
        (response_id, tenant_id, conv_id, ids),
    ).rowcount
    if changed != len(ids):
        # Roll back the reply, memory, name, usage and all input claims together.
        raise RuntimeError("FM turn claim mismatch")
    audit(
        conn,
        tenant_id=tenant_id,
        actor=None,
        action="fm.cognition.turn",
        target=str(conv_id),
        detail={
            "response_id": str(response_id),
            "input_count": len(ids),
            "source": source,
            "attempts": attempts,
            "fallback": fallback,
            "violations": list(violations),
            "handoff_reason": governed.handoff_reason,
        },
    )
    if governed.audit_event:
        audit(
            conn,
            tenant_id=tenant_id,
            actor=None,
            action=governed.audit_event,
            target=str(conv_id),
            detail={"authority": "fm-cognition-v2"},
        )
    if governed.handoff:
        if not governed.handoff_reason:
            raise RuntimeError("FM handoff without governed reason")
        _set_human(conn, tenant_id, conv_id, governed.handoff_reason)
        return "handoffs"
    return "replied"


def _transport_ready(
    conn: Conn,
    cfg: Settings,
    tenant_id: uuid.UUID,
    channel: str,
    locked: Mapping[str, Any],
    now: datetime,
) -> bool:
    if locked.get("channel") != channel or channel not in ("web", "whatsapp"):
        return False
    if channel == "web":
        # Institutional sites are not a trial distribution channel. The normal
        # trial ledger is system-only; do not bypass it through synchronous web.
        return trial.snapshot(conn, tenant_id, now=now) is None
    return bool(
        channel == "whatsapp"
        and cfg.evolution_enabled
        and bool(cfg.evolution_api_base_url.strip())
        and cfg.evolution_send_enabled
        and not cfg.evolution_outbound_paused
        and not cfg.whatsapp_live
        and connected_whatsapp_provider(conn, tenant_id) == "evolution"
        and window_open(locked["last_inbound_at"], now)
        and locked["last_inbound_at"] <= now
    )


def handle_fm_turn(
    conn: Conn,
    model: object,
    cfg: Settings,
    tenant_id: uuid.UUID,
    conv_id: uuid.UUID,
    locked: Mapping[str, Any],
    inbound: Sequence[Mapping[str, Any]],
    knowledge: Sequence[tuple[str, str]],
    *,
    now: datetime,
    timezone: str,
    explicit_human: bool,
    hourly_limit: int,
) -> str:
    """Called only after the canonical conversation/tenant quota locks and gates."""
    channel = str(locked["channel"])
    if not institutional_scope(cfg, tenant_id, channel):
        raise RuntimeError("FM scope mismatch")
    # The worker's cycle timestamp may precede a message received while it
    # iterates other conversations. Use the fresh database clock under the lock.
    stamp = conn.execute("SELECT clock_timestamp() AS stamp").fetchone()
    assert stamp is not None
    now = max(now, stamp["stamp"])
    ids = [uuid.UUID(str(row["id"])) for row in inbound]
    texts = tuple(str(row["body"]) for row in inbound)
    if not texts or not any(text.strip() for text in texts):
        return "ignored"
    tenant = conn.execute("SELECT status FROM tenants WHERE id=%s", (tenant_id,)).fetchone()
    if tenant is None or tenant["status"] != "active" or locked["manual_pause_until"] is not None:
        return "ignored"
    history, previous, delivered, memory = _context(
        conn, tenant_id, conv_id, channel, ids, locked["fm_commercial_context"]
    )
    # Explicit human intent never depends on model availability or quota.
    # Reuse the same governance engine so a later refusal cannot be ignored.
    if explicit_human:
        decision = validate_and_compose(
            FmModelOutput(
                "Entendi seu pedido de atendimento humano.",
                "support_handoff",
                (),
                (),
                "handoff_human",
                False,
                handoff_reason="pediu_atendente",
            ),
            inbound_texts=texts,
            offers=(),
            av_plans=(),
            knowledge=(),
            memory={},
            customer_name=clean_name(locked["name"]),
            now_iso=now.isoformat(),
            last_inbound_id=str(ids[-1]),
            explicit_human=True,
        )
        if decision.ok and decision.handoff:
            if not _transport_ready(conn, cfg, tenant_id, channel, locked, now):
                _set_human(conn, tenant_id, conv_id, "pediu_atendente")
                enqueue_staff_handoff(conn, cfg, tenant_id, conv_id, now)
                return "handoffs"
            outcome = _persist(
                conn,
                tenant_id,
                conv_id,
                locked["contact_id"],
                ids,
                decision,
                attempts=0,
                fallback=False,
                violations=(),
            )
            if outcome == "handoffs":
                enqueue_staff_handoff(conn, cfg, tenant_id, conv_id, now)
            return outcome
    if not _transport_ready(conn, cfg, tenant_id, channel, locked, now):
        return _defer(conn, tenant_id, conv_id, ids) if channel == "whatsapp" else "ignored"
    recent = conn.execute(
        "SELECT count(*) AS c FROM messages WHERE tenant_id=%s AND conversation_id=%s "
        "AND direction='out' AND author='bot' AND status<>'failed' AND created_at>%s",
        (tenant_id, conv_id, now - timedelta(hours=1)),
    ).fetchone()
    assert recent is not None
    if recent["c"] >= hourly_limit:
        if channel != "whatsapp":
            return "ignored"
        # Never go silent: tell the customer once per window, keep the messages
        # for when the rolling window reopens.
        noticed = conn.execute(
            "SELECT 1 FROM messages WHERE tenant_id=%s AND conversation_id=%s "
            "AND direction='out' AND author='bot' AND body=%s AND created_at>%s LIMIT 1",
            (tenant_id, conv_id, HOURLY_LIMIT_NOTICE, now - timedelta(hours=1)),
        ).fetchone()
        if noticed is None:
            enqueue_text(conn, tenant_id, conv_id, "bot", HOURLY_LIMIT_NOTICE)
        return _defer(conn, tenant_id, conv_id, ids)
    limit = usage.monthly_limit(conn, tenant_id)
    if limit is None or usage.month_usage(conn, tenant_id, timezone)["calls"] >= limit:
        _set_human(conn, tenant_id, conv_id, "limite_do_plano")
        return "handoffs"
    # The institutional marker does not authorize a tenant by itself. If the
    # configured tenant lacks its reconciled knowledge, never fall into legacy
    # checkout or send a model an incomplete commercial registry.
    ready = portfolio.enabled(knowledge)
    offers = (
        conn.execute(
            "SELECT id,name,brand,category,description,price_cents,currency,payment_url,active "
            "FROM offers WHERE tenant_id=%s AND active ORDER BY created_at,id LIMIT 81",
            (tenant_id,),
        ).fetchall()
        if ready
        else []
    )
    if len(offers) > 80:
        offers = []
        ready = False
    plans = conn.execute(
        "SELECT key,display_name,price_monthly_cents AS price_cents,"
        "limits->>'ai_replies_per_month' AS quota FROM plans "
        "WHERE key IN ('av-essencial','av-profissional','av-escala') AND active"
    ).fetchall()
    # A conversation starts when AnaClara has never answered in it: she
    # introduces herself and asks the customer's name (WhatsApp profile names
    # are not a confirmed name).
    first_contact = (
        conn.execute(
            "SELECT 1 FROM messages WHERE tenant_id=%s AND conversation_id=%s "
            "AND direction='out' AND author='bot' AND status<>'failed' LIMIT 1",
            (tenant_id, conv_id),
        ).fetchone()
        is None
    )
    greeting = portfolio.greeting_reply(texts)
    identity = portfolio.identity_reply(texts)
    opening = identity
    if greeting is not None:
        opening = (
            first_contact_greeting(greeting)
            if first_contact
            else f"{greeting} Como posso te ajudar?"
        )
    if opening is not None:
        hello = validate_and_compose(
            FmModelOutput(opening, "greeting", (), (), "none", False),
            inbound_texts=texts,
            offers=(),
            av_plans=(),
            knowledge=(),
            memory=memory,
            customer_name="",
            now_iso=now.isoformat(),
            previous_bot=previous,
            prior_bot_delivered=delivered,
            last_inbound_id=str(ids[-1]),
        )
        if hello.ok:
            return _persist(
                conn,
                tenant_id,
                conv_id,
                locked["contact_id"],
                ids,
                hello,
                attempts=0,
                fallback=False,
                violations=(),
                source="greeting",
            )
    turn = FmTurn(
        institutional_authorized=True,
        inbound_texts=texts,
        now_iso=now.isoformat(),
        offers=offers,
        av_plans=plans,
        knowledge=knowledge if ready else (),
        memory=memory,
        history=history,
        customer_name=clean_name(locked["name"]),
        previous_bot=previous,
        prior_bot_delivered=delivered,
        last_inbound_id=str(ids[-1]),
        explicit_human=explicit_human,
        first_contact=first_contact,
    )
    local = resolve_catalogue_price(turn) if ready else None
    source = "catalogue" if local is not None else "cognition"
    if local is None and ready:
        local = resolve_iron_tier(turn)
        if local is not None:
            source = "iron_tier"
    if local is None and ready:
        local = resolve_beauty_discovery(turn)
        if local is not None:
            source = "sector_fit"
    if local is None and ready:
        local = resolve_registered_knowledge(turn)
        if local is not None:
            source = "knowledge"
    result = local if local is not None else run_fm_cognition(model if ready else None, turn)
    if result.attempts:
        # One successful governed reply counts as one reply under the plan;
        # all provider-reported tokens (including rejected attempts) are counted.
        usage.record(
            conn,
            tenant_id,
            timezone,
            ok=result.governed.ok and not result.fallback,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
        )
    violations = result.violations + (() if ready else ("portfolio_not_ready",))
    governed = result.governed
    if first_contact and not result.fallback:
        governed = introduce_first_contact(governed)
    return _persist(
        conn,
        tenant_id,
        conv_id,
        locked["contact_id"],
        ids,
        governed,
        attempts=result.attempts,
        fallback=result.fallback,
        violations=violations,
        source=source,
    )
