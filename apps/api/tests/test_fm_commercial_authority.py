"""Institutional commercial authority: deterministic facts, consent and tenant isolation."""

from __future__ import annotations

import uuid

import pytest

from fm_seller.ai import commercial_authority as authority
from fm_seller.ai.model import AiReply, SimulatedAiModel, UnavailableAiModel
from fm_seller.ai.seller import run_ai_replies
from fm_seller.config import Settings
from fm_seller.db import Database
from tests.conftest import Env, unique_email
from tests.test_ai_seller import Setup


def institutional(s: Setup) -> Settings:
    for label in ("FM", "Iron Fit Core", "NFCore", "Kordena"):
        s.env.sql(
            "INSERT INTO knowledge_items (tenant_id,question,answer) VALUES (%s,%s,%s)",
            (s.tid, f"FMPORTFOLIO:{label} | O que faz?", "Conhecimento sintetico"),
        )
    return s.env.settings().model_copy(update={"pilot_greeting_tenant_id": s.tid})


def test_all_capabilities_have_pinned_evidence_and_explicit_boundary() -> None:
    assert len({c.key for c in authority.CAPABILITIES}) == len(authority.CAPABILITIES)
    for cap in authority.CAPABILITIES:
        repo, sha, path = authority.SOURCES[cap.source]
        assert repo.startswith("faabio3131/") and len(sha) == 40 and path
        assert cap.boundary and cap.fact and cap.terms
    assert all(
        c.state != authority.State.AVAILABLE_CONDITIONAL
        for c in authority.CAPABILITIES
        if c.product in (authority.NF, authority.KORDENA)
    )


@pytest.mark.parametrize(
    ("question", "segment", "capability"),
    [
        (
            "Preciso de uma atendente virtual para meu escritório de advocacia",
            "legal",
            "av.attendance",
        ),
        ("Quero controlar entrada de veículos no meu lava rápido", "vehicle", "gap.vehicle"),
        ("Preciso de prontuário para minha clínica", "health", "gap.clinical"),
        ("Preciso de processos judiciais no escritório de advocacia", "legal", "gap.legal"),
    ],
)
def test_qualification_uses_evidence_not_model(
    question: str, segment: str, capability: str
) -> None:
    decision = authority.decide(question, [])
    assert decision is not None and decision.segment == segment
    assert capability in decision.capabilities
    assert not decision.handoff
    if capability.startswith("gap."):
        assert decision.kind == "development_offered"
        assert decision.text.endswith(authority.DEV_CTA)
        assert "não têm aderência confirmada" in decision.text


@pytest.mark.parametrize(
    "question",
    [
        "Quero falar com um atendente humano",
        "Quero uma atendente virtual e falar com uma pessoa",
        "Me transfira para um atendente",
    ],
)
def test_explicit_human_is_never_treated_as_product_request(question: str) -> None:
    assert not authority.product_staffing_request(question)


def test_product_request_is_not_a_handoff() -> None:
    assert authority.product_staffing_request(
        "Preciso de uma atendente virtual para meu escritório de advocacia"
    )


@pytest.mark.parametrize("answer", ["não", "sim, mas não agora", "talvez", "simule"])
def test_development_transfer_requires_unambiguous_consent(answer: str) -> None:
    decision = authority.decide(
        answer, [], authority.DEV_CTA, prior_bot_delivered=True, prior_consent_offer=True
    )
    assert decision is None or not decision.handoff


def test_queued_or_stale_offer_cannot_authorize_transfer() -> None:
    for delivered, fresh in ((False, True), (True, False), (False, False)):
        decision = authority.decide(
            "sim",
            [],
            authority.DEV_CTA,
            prior_bot_delivered=delivered,
            prior_consent_offer=fresh,
        )
        assert decision is None or not decision.handoff


def test_memory_is_bounded_and_does_not_copy_arbitrary_content() -> None:
    d = authority.decide("Preciso de prontuário para minha clínica", [])
    assert d is not None
    projection = authority.project_memory(
        {"segments": ["health", "secret"], "capabilities": ["unknown"], "raw": "private"},
        d,
        str(uuid.uuid4()),
    )
    assert projection["segments"] == ["health"]
    assert "gap.clinical" in projection["capabilities"]
    assert "secret" not in str(projection) and "private" not in str(projection)
    assert "unknown" not in str(projection)


def test_fm_worker_consultation_is_persistent_and_idempotent(env: Env, db: Database) -> None:
    s = Setup(env, db)
    settings = institutional(s)
    model = UnavailableAiModel()
    s.say("Preciso de uma atendente virtual para meu escritório de advocacia")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert s.conv_state() == ("bot", None)
    assert "AtendeVendeIA" in s.outbound()[-1][1]
    s.say("Preciso também de controle de processos judiciais")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert s.outbound()[-1][1].endswith(authority.DEV_CTA)
    env.sql(
        "UPDATE messages SET status='delivered' WHERE conversation_id=%s AND direction='out'",
        (s.conv,),
    )
    s.say("Sim")
    assert run_ai_replies(db, model, pilot_settings=settings).handoffs == 1
    assert s.conv_state() == ("human", authority.DEV_REASON)
    assert s.outbound()[-1][1] == authority.DEV_ACK
    assert run_ai_replies(db, model, pilot_settings=settings).handoffs == 0
    assert len(s.outbound()) == 3
    memory = env.sql("SELECT fm_commercial_context FROM conversations WHERE id=%s", (s.conv,))[0][0]
    assert memory["development_requested"] is True
    assert "gap.legal" in memory["capabilities"]
    assert env.sql(
        "SELECT count(*) FROM audit_log WHERE tenant_id=%s AND target=%s "
        "AND action='fm.commercial.development_requested'",
        (s.tid, str(s.conv)),
    ) == [(1,)]
    other = uuid.UUID(env.tenant("Other tenant", unique_email("other")))
    with db.tx(tenant_id=other) as conn:
        assert (
            conn.execute(
                "SELECT fm_commercial_context FROM conversations WHERE id=%s", (s.conv,)
            ).fetchone()
            is None
        )
        assert (
            conn.execute(
                "UPDATE conversations SET fm_commercial_context='{}' WHERE id=%s", (s.conv,)
            ).rowcount
            == 0
        )


def test_fm_name_capture_and_unknown_capability_are_safe(env: Env, db: Database) -> None:
    s = Setup(env, db)
    settings = institutional(s)
    env.sql(
        "UPDATE contacts SET name='' WHERE id=(SELECT contact_id FROM conversations WHERE id=%s)",
        (s.conv,),
    )
    model = SimulatedAiModel(forced=AiReply("Garantimos qualquer integração sem limitações."))
    s.say("Olá")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert "Como posso chamar" in s.outbound()[-1][1]
    s.say("Me chamo Dani Silva")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert env.sql(
        "SELECT ct.name FROM contacts ct JOIN conversations cv ON cv.contact_id=ct.id "
        "WHERE cv.id=%s",
        (s.conv,),
    ) == [("Dani Silva",)]
    s.say("Quero saber se o sistema faz uma integração nunca documentada")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert "Garantimos" not in s.outbound()[-1][1]
    assert s.conv_state() == ("bot", None)


def test_non_fm_tenant_keeps_existing_model_and_empty_projection(env: Env, db: Database) -> None:
    s = Setup(env, db)
    settings = institutional(s).model_copy(update={"pilot_greeting_tenant_id": str(uuid.uuid4())})
    model = SimulatedAiModel(forced=AiReply("Posso explicar o produto da sua loja."))
    s.say("Como funciona para meu escritório de advocacia?")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert s.outbound()[-1][1] == "Posso explicar o produto da sua loja."
    assert env.sql("SELECT fm_commercial_context FROM conversations WHERE id=%s", (s.conv,)) == [
        ({},)
    ]
