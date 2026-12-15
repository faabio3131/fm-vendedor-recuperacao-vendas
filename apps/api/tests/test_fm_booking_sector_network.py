"""Commercial regressions for the FM institutional scope, with no live calls."""

from __future__ import annotations

from dataclasses import replace

import pytest

from fm_seller.ai import commercial_authority, portfolio
from fm_seller.ai.fm_cognition import (
    resolve_beauty_discovery,
    resolve_iron_tier,
    run_fm_cognition,
)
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
    legacy = commercial_authority.decide(utterance, ())
    v2 = resolve_beauty_discovery(turn(utterance))
    assert legacy and v2 and v2.attempts == 0
    for answer in (legacy.text, v2.governed.final_text):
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
    question = f"Tenho uma academia com 280 alunos em {units}. Qual plano do Iron Fit serve?"
    assert portfolio.iron_network(question)
    result = resolve_iron_tier(turn(question))
    assert result and result.attempts == 0
    assert "avaliação" in result.governed.final_text
    assert "Growth" not in result.governed.final_text and "R$" not in result.governed.final_text
    assert result.governed.updated_memory["pending_action"] is None


def test_iron_network_context_blocks_later_link_but_can_be_corrected() -> None:
    first = "Tenho uma academia com 280 alunos em três unidades. Qual plano serve?"
    network = resolve_iron_tier(turn(first))
    assert network
    previous = network.governed.final_text
    memory = network.governed.updated_memory
    follow = resolve_iron_tier(
        turn(
            "Manda o link anual.",
            history=(("customer", first), ("assistant", previous)),
            prior_bot_delivered=True,
            previous_bot=previous,
            memory=memory,
        ),
    )
    assert follow and "avaliação" in follow.governed.final_text
    assert "https://" not in follow.governed.final_text
    single = resolve_iron_tier(
        turn("Corrigindo, é uma academia com 280 alunos e uma unidade. Qual plano serve?")
    )
    assert single and "Growth" in single.governed.final_text
    assert "/mês" in single.governed.final_text and "/ano" in single.governed.final_text


@pytest.mark.parametrize(
    ("correction", "expected", "pricing"),
    [
        (
            "Corrigindo: das três academias, só uma faz parte deste orçamento. "
            "Essa unidade tem 280 alunos. Qual plano serve?",
            "Growth",
            True,
        ),
        (
            "Corrigindo: das três academias, só uma faz parte deste orçamento. "
            "As três têm 280 alunos ao todo. Qual plano serve?",
            "Quantos alunos essa unidade tem?",
            False,
        ),
        (
            "Corrigindo: das três academias, só uma faz parte deste orçamento. "
            "Mas quero incluir duas filiais também. Tenho 280 alunos. Qual plano serve?",
            "avaliação",
            False,
        ),
        (
            "Se só uma unidade faz parte deste orçamento, ainda atendemos em três endereços. "
            "Tenho 280 alunos. Qual plano serve?",
            "avaliação",
            False,
        ),
        (
            "Corrigindo: das três academias, só uma faz parte deste orçamento. "
            "Essa unidade tem 280 alunos. Manda o link anual.",
            "avaliação",
            False,
        ),
    ],
)
def test_iron_budget_correction_rechecks_scope_in_same_thread(
    correction: str, expected: str, pricing: bool
) -> None:
    first = "Tenho 280 alunos em três endereços físicos. Qual plano do Iron Fit serve?"
    network = resolve_iron_tier(turn(first))
    assert network
    previous = network.governed.final_text
    result = resolve_iron_tier(
        turn(
            correction,
            history=(("customer", first), ("assistant", previous)),
            prior_bot_delivered=True,
            previous_bot=previous,
            memory=network.governed.updated_memory,
        )
    )
    assert result and result.attempts == 0
    answer = result.governed.final_text
    assert expected in answer
    assert ("R$" in answer) is pricing
    assert "https://" not in answer
    assert result.governed.updated_memory["pending_action"] is None


def test_iron_one_address_or_email_addresses_are_not_a_network() -> None:
    for detail in ("um endereço", "três endereços de e-mail para contato"):
        question = f"Minha academia tem 280 alunos e {detail}. Qual plano do Iron Fit serve?"
        assert not portfolio.iron_network(question)
        result = resolve_iron_tier(turn(question))
        assert result and "Growth" in result.governed.final_text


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
