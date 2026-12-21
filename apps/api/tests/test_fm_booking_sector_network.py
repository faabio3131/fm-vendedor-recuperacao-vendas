"""Commercial regressions for the FM institutional scope, with no live calls."""

from __future__ import annotations

from dataclasses import replace

import pytest

from fm_seller.ai import commercial_authority, portfolio
from fm_seller.ai.fm_cognition import run_fm_cognition
from fm_seller.ai.fm_governance import booking_claim_without_receipt
from fm_seller.ai.model import AiContext, AiReply, SimulatedAiModel
from fm_seller.ai.seller import propose
from tests.test_fm_cognition import GOOD, Server, ok, turn


@pytest.mark.parametrize(
    ("utterance", "example"),
    [
        ("Tenho uma clínica de estética, o que você tem para meu negócio?", "procedimentos"),
        ("Tenho um salão de beleza, o que vocês oferecem?", "corte e escova"),
        ("Tenho uma barbearia. O que vocês têm para meu negócio?", "cortes e barba"),
    ],
)
def test_beauty_discovery_is_useful_before_asking(utterance: str, example: str) -> None:
    # Legacy path only: since 20/12/2026 the V2 path lets the AI answer sectors.
    legacy = commercial_authority.decide(utterance, ())
    assert legacy
    answer = legacy.text
    assert "AtendeVendeIA" in answer and "WhatsApp" in answer and example in answer
    assert answer.count("?") == 1 and "pedidos de horário" in answer
    assert "confirmado" not in answer


@pytest.mark.parametrize(
    ("phrase", "should_not_say"),
    [
        (
            "Abri uma barbearia e quero organizar minha agenda e atender pelo WhatsApp.",
            "Na clínica",
        ),
        (
            "Tenho uma oficina mecânica e quero agendar revisões e responder clientes.",
            "No lava-rápido",
        ),
        ("Não quero agenda, quero responder dúvidas pelo WhatsApp.", "agenda"),
    ],
)
def test_legacy_sector_and_partial_decline(phrase: str, should_not_say: str) -> None:
    decision = commercial_authority.decide(phrase, ())
    assert decision and "AtendeVendeIA" in decision.text
    assert should_not_say not in decision.text


@pytest.mark.parametrize(
    "phrase",
    [
        "Seu agendamento está confirmado automaticamente.",
        "O agendamento está confirmado.",
        "A sua consulta foi confirmada.",
        "Seu horário ficou reservado.",
        "Confirmei sua consulta.",
        "Seu atendimento foi remarcado.",
        "Seu horário para amanhã ficou reservado.",
        "O agendamento de terça foi confirmado.",
        "Não garanto todos os serviços, mas seu horário ficou reservado.",
    ],
)
def test_no_fake_booking_in_v2_or_legacy(phrase: str) -> None:
    assert booking_claim_without_receipt(phrase)
    out = {**GOOD, "reply_text": phrase, "capability_ids": ["av.schedule"]}
    server = Server(ok(out), ok(out))
    result = run_fm_cognition(
        server.model(retries=0),
        turn("Vocês já conseguem agendar pelo WhatsApp para minha clínica de estética?"),
    )
    assert result.fallback and phrase not in result.governed.final_text
    assert "Nenhum horário foi confirmado" in result.governed.final_text
    legacy = SimulatedAiModel(forced=AiReply(phrase))
    ctx = AiContext("Ana Clara", "", (), (), fm_portfolio=True)
    assert propose(legacy, ctx, {}).kind == "handoff"
    regular = replace(ctx, fm_portfolio=False, fm_managed_web=False)
    assert propose(legacy, regular, {}).kind == "reply"  # unrelated tenants unchanged


@pytest.mark.parametrize(
    "phrase",
    [
        "Nenhum horário foi confirmado por aqui.",
        "O agendamento não está confirmado ainda.",
        "Ainda não agendei. A equipe pode verificar sua preferência.",
        "Podemos receber seu pedido de horário para a equipe verificar.",
        "Quer ajuda para confirmar um agendamento?",
        "Se sua consulta foi confirmada, confira o horário com a equipe.",
    ],
)
def test_honest_booking_text_is_not_blocked(phrase: str) -> None:
    assert not booking_claim_without_receipt(phrase)


@pytest.mark.parametrize(
    "units",
    [
        "3 unidades",
        "três unidades",
        "duas filiais",
        "mais de uma unidade",
        "três endereços físicos",
        "vários endereços",
        "mais de um endereço",
    ],
)
def test_iron_multi_unit_is_consultative_and_does_not_quote(units: str) -> None:
    """20/12/2026: the AI answers; the backend still refuses a network checkout."""
    question = f"Tenho uma academia com 280 alunos em {units}. Manda o link do Growth anual."
    assert portfolio.iron_network(question)
    send = {
        **GOOD,
        "reply_text": "Segue o link.",
        "intent": "checkout_request",
        "products_in_focus": ["Iron Fit Core"],
        "capability_ids": [],
        "commercial_action": "send_checkout_link",
        "selected_offer_id": "iron-growth-anual",
    }
    calm = {
        **GOOD,
        "reply_text": "Para mais de uma unidade, a equipe da FM faz uma avaliação.",
        "products_in_focus": ["Iron Fit Core"],
        "capability_ids": [],
    }
    result = run_fm_cognition(Server(ok(send), ok(calm)).model(), turn(question))
    assert result.governed.ok and "https://" not in result.governed.final_text
    assert result.violations == ("iron_network_consultation",)


def test_iron_one_address_or_email_addresses_are_not_a_network() -> None:
    for detail in ("um endereço", "três endereços de e-mail para contato"):
        question = f"Minha academia tem 280 alunos e {detail}. Qual plano do Iron Fit serve?"
        assert not portfolio.iron_network(question)


def test_scope_managed_web_can_block_an_ungrounded_booking() -> None:
    model = SimulatedAiModel(forced=AiReply("Sua consulta foi confirmada."))
    ctx = AiContext("Ana Clara", "", (), (), fm_managed_web=True)
    assert propose(model, ctx, {}).kind == "handoff"


@pytest.mark.parametrize(
    ("question", "facts"),
    [
        (
            "Tenho uma loja pet e perco vendas quando perguntam preço no WhatsApp.",
            ("AtendeVendeIA", "catálogo", "WhatsApp"),
        ),
        (
            "Tenho uma hamburgueria e preciso controlar caixa e pedidos de delivery.",
            ("Kordena", "delivery", "caixa"),
        ),
        (
            "Tenho uma transportadora e quero rastrear caminhões e calcular frete.",
            ("Não tenho rastreamento", "equipe"),
        ),
        (
            "Tenho uma empresa de manutenção residencial, quero atender e agendar visitas.",
            ("AtendeVendeIA", "agenda"),
        ),
    ],
)
def test_other_sectors_present_fit_or_boundary(question: str, facts: tuple[str, ...]) -> None:
    result = commercial_authority.decide(question, ())
    assert result and all(fact in result.text for fact in facts)
    assert result.text.count("?") <= 1
