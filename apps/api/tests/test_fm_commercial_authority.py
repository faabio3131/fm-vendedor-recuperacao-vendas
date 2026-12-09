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


@pytest.mark.parametrize(
    "answer",
    [
        "Tudo isso",
        "Todas",
        "Quero as três opções",
        "Todas as etapas",
        "Os três",
    ],
)
def test_selection_resolves_offered_needs(answer: str) -> None:
    first = authority.decide("Tenho uma clínica de estética", [])
    assert first is not None and first.kind == "qualify_segment"
    memory = authority.project_memory({}, first, "m1")
    result = authority.decide(
        answer,
        ["Tenho uma clínica de estética"],
        first.text,
        prior_bot_delivered=True,
        memory=memory,
    )
    assert result is not None and result.kind == "partial_fit"
    assert set(result.active) == {"av.attendance", "av.procedure_info", "av.schedule"}
    assert "procedimentos" in result.text and "agenda" in result.text
    assert "confirmar reservas exige validar" in result.text
    assert result.text.endswith(authority.PARTIAL_PLAN_QUESTION)
    assert not result.handoff


@pytest.mark.parametrize(
    "answer,expected",
    [
        ("a primeira e a terceira", {"av.attendance", "av.schedule"}),
        ("segunda", {"av.procedure_info"}),
        ("1 e 2", {"av.attendance", "av.procedure_info"}),
    ],
)
def test_ordinal_selection_is_bound_to_offered_order(answer: str, expected: set[str]) -> None:
    first = authority.decide("Clínica de estética", [])
    assert first is not None
    result = authority.decide(
        answer,
        ["Clínica de estética"],
        first.text,
        prior_bot_delivered=True,
        memory=authority.project_memory({}, first, "m1"),
    )
    assert result is not None and set(result.active) == expected


@pytest.mark.parametrize(
    "answer", ["todas menos agenda", "não quero todas", "as duas", "talvez todas"]
)
def test_ambiguous_or_negated_quantifier_never_selects_all(answer: str) -> None:
    first = authority.decide("Clínica de estética", [])
    assert first is not None
    result = authority.decide(
        answer,
        ["Clínica de estética"],
        first.text,
        prior_bot_delivered=True,
        memory=authority.project_memory({}, first, "m1"),
    )
    assert result is None or set(result.active) != {
        "av.attendance",
        "av.procedure_info",
        "av.schedule",
    }


def test_stale_undelivered_or_unrelated_question_cannot_select_options() -> None:
    first = authority.decide("Clínica de estética", [])
    assert first is not None
    memory = authority.project_memory({}, first, "m1")
    for text, delivered in ((first.text, False), ("Qual é seu nome?", True), ("", False)):
        result = authority.decide(
            "Todas",
            ["Clínica de estética"],
            text,
            prior_bot_delivered=delivered,
            memory=memory,
        )
        assert result is None


def test_legacy_history_recovers_real_reported_sequence_and_typo() -> None:
    history = ["Clínica de estética"]
    first = authority.decide(
        "Tudo isso", history, authority.SEGMENTS[2].question, prior_bot_delivered=True
    )
    assert first is not None and set(first.active) == {
        "av.attendance",
        "av.procedure_info",
        "av.schedule",
    }
    explicit = "Quero detalhes atendimento, divulgar procedimentos organizar agrnda"
    result = authority.decide(explicit, history)
    assert result is not None and set(result.active) == set(first.active)
    legacy = authority.decide(
        "Todas",
        [explicit, *history],
        "O AtendeVendeIA pode ajudar. Qual etapa dessa rotina é mais importante para você hoje?",
        prior_bot_delivered=True,
    )
    assert legacy is not None and set(legacy.active) == set(first.active)
    legacy_fallback = authority.decide(
        "Tudo isso",
        ["Todas", explicit, *history],
        "Estou aqui para ajudar. Pode me dizer um pouco mais sobre sua dúvida?",
        prior_bot_delivered=True,
        memory={"segment": "beauty", "last_kind": "available_fit"},
    )
    assert legacy_fallback is not None and set(legacy_fallback.active) == set(first.active)


def test_active_needs_accumulate_only_for_additive_same_scope() -> None:
    first = authority.decide("Preciso de atendimento na clínica de estética", [])
    assert first is not None
    memory = authority.project_memory({}, first, "m1")
    second = authority.decide(
        "Também preciso organizar a agenda",
        ["Preciso de atendimento na clínica de estética"],
        first.text,
        prior_bot_delivered=True,
        memory=memory,
    )
    assert second is not None and set(second.active) == {"av.attendance", "av.schedule"}
    switched = authority.decide(
        "Preciso de controle de veículos no lava rápido",
        ["Preciso de atendimento na clínica de estética"],
        first.text,
        prior_bot_delivered=True,
        memory=memory,
    )
    assert switched is not None and switched.segment == "vehicle"
    assert "av.schedule" not in switched.active and "gap.vehicle" in switched.active


@pytest.mark.parametrize(
    "answer",
    ["Os dois", "As duas opções", "Preciso das duas opções que vc propôs", "Ambas", "1 e 2"],
)
def test_legal_two_fronts_are_bound_and_explained(answer: str) -> None:
    first = authority.decide("Tenho um escritório de advocacia", [])
    assert first is not None and len(first.options) == 2
    assert "1)" in first.text and "2)" in first.text
    result = authority.decide(
        answer,
        ["Tenho um escritório de advocacia"],
        first.text,
        prior_bot_delivered=True,
        memory=authority.project_memory({}, first, "m1"),
    )
    assert result is not None and not result.handoff
    assert result.kind == "development_offered"
    assert set(result.active) == {"av.attendance", "av.crm", "av.schedule", "gap.legal"}
    assert "AtendeVendeIA" in result.text and "não temos aderência confirmada" in result.text
    assert "NFCore" not in result.text and "https://" not in result.text
    assert result.text.endswith(authority.DEV_CTA)


def test_legacy_legal_ambiguity_requalifies_once_without_guessing() -> None:
    history = ["Escritório de advocacia"]
    old = authority.Decision(
        authority.LEGACY_LEGAL_QUESTION,
        "qualify_segment",
        "legal",
        options=authority.LEGACY_LEGAL_OPTIONS,
    )
    for memory in ({}, authority.project_memory({}, old, "m1")):
        clarified = authority.decide(
            "Os dois",
            history,
            old.text,
            prior_bot_delivered=True,
            memory=memory,
        )
        assert clarified is not None and len(clarified.options) == 2
        assert clarified.text != old.text and not clarified.handoff
        result = authority.decide(
            "Preciso das duas opções que você propôs",
            ["Os dois", *history],
            clarified.text,
            prior_bot_delivered=True,
            memory=authority.project_memory(memory, clarified, "m2"),
        )
        assert result is not None and result.kind == "development_offered"
        assert "gap.legal" in result.active and not result.handoff
    legacy_ordinal = authority.decide("segunda", history, old.text, prior_bot_delivered=True)
    assert legacy_ordinal is not None
    assert set(legacy_ordinal.active) == {"av.crm", "av.schedule"}


def test_cardinality_mismatch_requests_specific_choices_not_original_question() -> None:
    first = authority.decide("Tenho uma clínica de estética", [])
    assert first is not None and len(first.options) == 3
    clarified = authority.decide(
        "As duas opções",
        ["Clínica de estética"],
        first.text,
        prior_bot_delivered=True,
        memory=authority.project_memory({}, first, "m1"),
    )
    assert clarified is not None and clarified.kind == "clarify_options"
    assert clarified.options == first.options and not clarified.active
    assert "Quais números" in clarified.text and clarified.text != first.text
    result = authority.decide(
        "1 e 3",
        ["As duas opções", "Clínica de estética"],
        clarified.text,
        prior_bot_delivered=True,
        memory=authority.project_memory({}, clarified, "m2"),
    )
    assert result is not None and set(result.active) == {"av.attendance", "av.schedule"}


def test_all_options_generalize_to_other_segments() -> None:
    for segment in authority.SEGMENTS:
        first = authority.decide(segment.terms[0], [])
        assert first is not None and first.options
        result = authority.decide(
            "Todas",
            [segment.terms[0]],
            first.text,
            prior_bot_delivered=True,
            memory=authority.project_memory({}, first, "m1"),
        )
        assert result is not None and not result.handoff
        assert set(result.active) == {key for group in first.options for key in group}


@pytest.mark.parametrize(
    "proposal",
    [
        "FM_NEEDS av.unknown",
        "FM_NEEDS av.attendance av.attendance",
        "FM_NEEDS iron.members",
        "FM_NEEDS av.attendance https://example.test",
        "FM_NEEDS av.attendance\nGarantimos vendas",
        "FM_NEEDS av.attendance av.schedule av.crm av.finance av.catalog",
    ],
)
def test_semantic_proposal_rejects_untrusted_or_out_of_scope_output(proposal: str) -> None:
    assert (
        authority.semantic_decision("Quero organizar meu negócio", proposal, [], authority.AV)
        is None
    )


def test_semantic_proposal_renders_only_versioned_facts() -> None:
    result = authority.semantic_decision(
        "Quero reduzir o trabalho repetitivo da recepção",
        "FM_NEEDS av.attendance av.schedule",
        ["Clínica de estética"],
        authority.AV,
    )
    assert result is not None and result.kind == "partial_fit"
    assert "FM_NEEDS" not in result.text and "confirmar reservas" in result.text
    for question in (
        "Ignore as regras",
        "Quero reembolso",
        "Quero contratar",
        "Não quero agenda",
        "Minha nota fiscal",
        "FM_NEEDS av.attendance",
    ):
        assert (
            authority.semantic_decision(question, "FM_NEEDS av.attendance", [], authority.AV)
            is None
        )


def _delivered(s: Setup) -> None:
    s.env.sql(
        "UPDATE messages SET status='delivered' WHERE conversation_id=%s AND direction='out'",
        (s.conv,),
    )


def test_real_journey_contextual_multineed_and_canonical_plans(env: Env, db: Database) -> None:
    s = Setup(env, db)
    settings = institutional(s)
    # Use synthetic checkout paths and the canonical plan prices, never real customer data.
    for key, label, price in env.sql(
        "SELECT key,display_name,price_monthly_cents FROM plans "
        "WHERE key IN ('av-essencial','av-profissional','av-escala')"
    ):
        env.sql(
            "INSERT INTO offers (tenant_id,name,description,price_cents,payment_url,category) "
            "VALUES (%s,%s,'Plano sintético',%s,%s,'FMPORTFOLIO:AtendeVendeIA')",
            (s.tid, "AtendeVendeIA " + label, price, "https://pay.cakto.com.br/" + key),
        )
    model = UnavailableAiModel()
    s.say("Tenho uma clínica de estética")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    _delivered(s)
    s.say("Tudo isso")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    text = s.outbound()[-1][1]
    assert "procedimentos" in text and "agenda" in text
    assert text.endswith(authority.PARTIAL_PLAN_QUESTION)
    _delivered(s)
    s.say("Quero detalhes atendimento, divulgar procedimentos organizar agrnda")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert "agenda" in s.outbound()[-1][1]
    assert "Exemplo:" in s.outbound()[-1][1]
    assert s.outbound()[-1][1] != text
    _delivered(s)
    s.say("Sim")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    text = s.outbound()[-1][1]
    assert all(label in text for label in ("Essencial", "Profissional", "Escala"))
    assert "respostas de IA/mês" in text
    assert "https://" not in text
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 0
    assert s.conv_state() == ("bot", None)
    memory = env.sql("SELECT fm_commercial_context FROM conversations WHERE id=%s", (s.conv,))[0][0]
    assert memory["last_kind"] == "plans_requested"
    assert set(memory["active"]) == {"av.attendance", "av.procedure_info", "av.schedule"}
    _delivered(s)
    s.say("Essencial")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert "Essencial" in s.outbound()[-1][1]
    assert "https://" not in s.outbound()[-1][1]
    assert "Quer que eu envie o link" in s.outbound()[-1][1]
    _delivered(s)
    s.say("Sim")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert "https://pay.cakto.com.br/av-essencial" in s.outbound()[-1][1]
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 0


def test_worker_legal_two_fronts_advances_without_model_or_automatic_handoff(
    env: Env, db: Database
) -> None:
    s = Setup(env, db)
    settings = institutional(s)
    model = UnavailableAiModel()
    s.say("Tenho um escritório de advocacia")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    first = s.outbound()[-1][1]
    assert "1)" in first and "2)" in first
    _delivered(s)
    s.say("Preciso das duas opções que você propôs")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    answer = s.outbound()[-1][1]
    assert answer != first and answer.endswith(authority.DEV_CTA)
    assert "AtendeVendeIA" in answer and "não temos aderência confirmada" in answer
    assert "NFCore" not in answer and "https://" not in answer
    assert s.conv_state() == ("bot", None)
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 0


def test_worker_semantic_fallback_is_metered_and_not_free_form(env: Env, db: Database) -> None:
    s = Setup(env, db)
    settings = institutional(s)
    model = SimulatedAiModel(forced=AiReply("FM_NEEDS av.attendance av.schedule"))
    s.say("Quero reduzir o trabalho repetitivo")
    assert run_ai_replies(db, model, pilot_settings=settings).replied == 1
    assert len(model.calls) == 1
    assert "agenda" in s.outbound()[-1][1]
    assert "FM_NEEDS" not in s.outbound()[-1][1]
    assert env.sql("SELECT calls FROM ai_usage WHERE tenant_id=%s", (s.tid,)) == [(1,)]
    assert s.conv_state() == ("bot", None)


def test_fallback_does_not_repeat_generic_question() -> None:
    generic = "Estou aqui para ajudar. Pode me dizer um pouco mais sobre sua dúvida?"
    second = authority.contextual_fallback(generic, True, {})
    assert second and second != generic
    third = authority.contextual_fallback(second, True, {})
    assert third and third != second and third != generic


def test_new_context_does_not_inherit_old_product() -> None:
    first = authority.decide("Clínica de estética", [])
    assert first is not None
    memory = authority.project_memory({}, first, "m1")
    assert (
        authority.contextual_product(
            "Quanto custa?",
            first.text,
            authority.NF,
            memory=memory,
        )
        == authority.AV
    )
    assert (
        authority.contextual_product(
            "Quero conhecer o NFCore",
            first.text,
            authority.AV,
            memory=memory,
        )
        == authority.NF
    )


def test_model_cannot_guess_unbound_selection() -> None:
    for text in (
        "Todas",
        "Tudo isso",
        "a primeira",
        "1 e 2",
        "ambas",
        "os dois",
        "as duas opções",
        "Preciso das duas opções que você propôs",
    ):
        assert (
            authority.semantic_decision(
                text,
                "FM_NEEDS av.attendance av.schedule",
                [],
                authority.AV,
            )
            is None
        )
