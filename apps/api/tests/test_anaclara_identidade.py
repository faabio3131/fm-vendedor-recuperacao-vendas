"""Identidade AtendeVendeIA e verdade comercial (31/12/2026). Dados sintéticos."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from fm_seller.ai import commercial_authority as authority
from fm_seller.ai import portfolio
from fm_seller.ai.fm_governance import (
    FmModelOutput,
    GovernedResult,
    out_of_context_claim,
    validate_and_compose,
)
from fm_seller.ai.seller import asks_for_human
from tests.test_fm_governance import DEFAULT, NOW, OFFERS, PLANS

ROOT = Path(__file__).resolve().parents[3]


def govern(output: FmModelOutput, messages: tuple[str, ...]) -> GovernedResult:
    return validate_and_compose(
        output,
        inbound_texts=messages,
        offers=OFFERS,
        av_plans=PLANS,
        knowledge=(),
        memory={},
        customer_name="",
        now_iso=NOW,
        last_inbound_id="synthetic-turn",
    )


def test_av_identity_is_multi_sector_until_confirmed_receipt() -> None:
    decision = authority.decide("O que é o AtendeVendeIA?", [])
    assert decision is not None
    assert "configurável para vários setores" in decision.text
    assert "desde o início até a cobrança" in decision.text
    assert "recebimento confirmado pela fonte autorizada" in decision.text


def test_portfolio_lists_identity_and_nutrisnapia_without_checkout() -> None:
    reply = portfolio.portfolio_reply("Quais produtos a FM tem?", None, [])
    assert reply is not None
    assert "cinco plataformas" in reply
    assert "NutriSnapIA" in reply
    assert "NutriSnapIA" in portfolio.PRODUCTS
    assert "NutriSnapIA" in portfolio.INFORMATION_ONLY
    assert "NutriSnapIA" not in portfolio.SELLABLE
    assert portfolio.mentioned("vocês têm NutriSnapIA?") == {"NutriSnapIA"}
    offer = {
        "name": "NutriSnapIA Mensal",
        "category": "FMPORTFOLIO:NutriSnapIA",
        "payment_url": "https://pay.cakto.com.br/test-nutri",
    }
    assert portfolio.checkout_allowed(offer) is False


def test_nutrisnapia_answer_invents_no_price_or_link() -> None:
    decision = authority.decide("O que é o NutriSnapIA?", [])
    assert decision is not None
    assert "não está liberada" in decision.text
    assert "R$" not in decision.text
    assert "http" not in decision.text


@pytest.mark.parametrize(
    "text",
    [
        "preciso de uma atendente virtual",
        "quero um atendente virtual para minha loja",
        "preciso de atendente de IA",
    ],
)
def test_virtual_attendant_request_is_not_human_handoff(text: str) -> None:
    assert asks_for_human(text) is False
    assert authority.product_staffing_request(text) is True


@pytest.mark.parametrize(
    "text",
    ["quero falar com um atendente", "preciso de um atendente humano", "quero uma pessoa real"],
)
def test_human_request_still_hands_off(text: str) -> None:
    assert asks_for_human(text) is True


def test_regression_eyewear_invention_is_rejected() -> None:
    output = replace(
        DEFAULT,
        reply_text="Temos óculos e controlamos o estoque de armações da sua ótica.",
    )
    result = govern(output, ("Tenho um lava-rápido, o que a FM tem para mim?",))
    assert result.ok is False
    assert result.violation_code == "out_of_context"


def test_regression_eyewear_disclaimer_and_optical_shop_allowed() -> None:
    assert not out_of_context_claim(
        "A FM não fabrica óculos; ela oferece soluções de atendimento para negócios.",
        ("Vocês fabricam óculos aí?",),
    )
    assert not out_of_context_claim(
        "Para sua ótica, o AtendeVendeIA pode conduzir o atendimento no WhatsApp.",
        ("Tenho uma ótica e perco clientes no WhatsApp",),
    )


def test_price_objection_anchors_without_invented_discount() -> None:
    decision = authority.decide("Achei caro demais", [])
    assert decision is not None
    assert decision.kind == "objection"
    assert "plano menor cadastrado" in decision.text
    assert "sem desconto inventado" in decision.text
    assert "%" not in decision.text


def test_compose_wires_whatsapp_kill_switch_preserving_default_on() -> None:
    compose = (ROOT / "deploy" / "contabo" / "compose.yml").read_text()
    assert (
        "FM_INSTITUTIONAL_COGNITION_V2_WHATSAPP: "
        "${FM_INSTITUTIONAL_COGNITION_V2_WHATSAPP:-true}" in compose
    )


def test_law_office_gets_pertinent_offer_not_generic_reply() -> None:
    decision = authority.decide(
        "Tenho um escritório de advocacia e perco clientes porque demoro a responder no WhatsApp",
        [],
    )
    assert decision is not None
    assert decision.segment == "legal"
    assert "advocacia" in decision.text.lower() or "escritório" in decision.text.lower()


@pytest.mark.parametrize(
    "claim",
    [
        "Fabricamos blocos e vendemos o milheiro para você.",
        "Temos pneus e controlamos o estoque da sua borracharia.",
        "Oferecemos ração e entregamos para o seu pet shop.",
    ],
)
def test_any_physical_product_claim_is_rejected_generically(claim: str) -> None:
    assert out_of_context_claim(claim, ("Vocês fabricam isso aí? Quero comprar.",))


@pytest.mark.parametrize(
    "reply",
    [
        "A FM Tecnologia não fabrica blocos; fabrica software. Para sua loja, o "
        "AtendeVendeIA conduz atendimento, venda e cobrança configurada.",
        "Não vendemos pneus. Oferecemos soluções de atendimento para o seu negócio.",
        "Temos o AtendeVendeIA, software de atendimento configurável para vários setores.",
    ],
)
def test_out_of_scope_disclaimer_and_portfolio_claim_are_allowed(reply: str) -> None:
    assert not out_of_context_claim(reply, ("Quero comprar um milheiro de bloco",))


@pytest.mark.parametrize(
    "text",
    [
        "Tenho uma floricultura e quero atender pedidos pelo WhatsApp",
        "Trabalho com instalação de energia solar e perco orçamentos no WhatsApp",
    ],
)
def test_never_cited_sector_is_mapped_to_attendance_journey(text: str) -> None:
    # Principle: any sector maps to the configurable attendance journey;
    # the model prompt carries this, deterministic layer must not handoff
    # or refuse just because the sector was never listed.
    from fm_seller.ai.fm_cognition import FM_SYSTEM_RULES

    assert "qualquer setor" in FM_SYSTEM_RULES
    assert "mesmo que nunca tenha sido citado" in FM_SYSTEM_RULES
    decision = authority.decide(text, [])
    if decision is not None:
        assert not decision.handoff


def test_natural_conversation_mechanics_are_principles_not_script() -> None:
    from fm_seller.ai.fm_cognition import FM_SYSTEM_RULES

    for principle in (
        "entenda a intenção e o contexto",
        "mapeie isso para o conhecimento",
        "boa atendente humana",
        "próximo passo concreto",
        "fora do escopo da FM, reconheça sem travar",
        "sem menu nem formulário",
    ):
        assert principle in FM_SYSTEM_RULES


# --- 01/01/2027 new-customer test: journey truth + first-reply scope ---


@pytest.mark.parametrize(
    "question",
    [
        # Exact follow-ups that failed in the new-customer test.
        "E como fica a cobrança da consulta? Ele cobra e confirma o pagamento também?",
        "Ele agenda a lavagem e cobra pelo Pix também?",
        "E a mensalidade, ele cobra os pais e confirma quem pagou?",
        # Neighbouring sectors never cited by the owner: same principle.
        "Tenho uma floricultura: ele cobra a assinatura mensal e confirma quem pagou?",
        "No meu pet shop, ele agenda o banho e cobra pelo Pix?",
        "Sou marceneiro: ele cobra o sinal do orçamento e confirma o recebimento?",
    ],
)
def test_journey_truth_never_denies_charging_or_confirmed_receipt(question: str) -> None:
    truth = authority.institutional_truth_reply(question)
    assert truth is not None
    assert truth.kind == "journey"
    assert "cobrança" in truth.text
    assert "confirma o recebimento pela fonte autorizada" in truth.text
    assert "Sem integração, não há confirmação automática" in truth.text
    assert not authority.journey_denial(truth.text)
    assert "R$" not in truth.text and "http" not in truth.text
    assert truth.text.count("?") <= 1


def test_pending_payment_is_not_confirmed_by_customer_claim() -> None:
    truth = authority.institutional_truth_reply(
        "Meu cliente disse que pagou e mandou o comprovante. Ele confirma o pagamento?"
    )
    assert truth is not None
    assert truth.kind == "journey_pending"
    assert "fica pendente" in truth.text
    assert "fonte autorizada" in truth.text
    assert "sem baixa automática" in truth.text


def test_confirmed_receipt_comes_from_authorized_source() -> None:
    truth = authority.institutional_truth_reply(
        "Quando a integração confirmar o pagamento, ele registra o recebimento?"
    )
    assert truth is not None
    assert "confirma o recebimento pela fonte autorizada" in truth.text


@pytest.mark.parametrize(
    "question",
    [
        "Oi, vocês fabricam bloco aí? Quero comprar um milheiro de bloco, quanto sai com entrega?",
        "Vocês vendem pneu? Preciso de quatro para o meu carro.",
        "Vocês vendem ração para cachorro?",
        "Oi, meu carro tá fazendo um barulho estranho no motor. Vocês consertam carro aí?",
        "Quero comprar um sofá, vocês entregam?",
        "Vocês fazem bolo de aniversário para festa?",
        "Quero comprar uma telha com entrega amanhã.",
    ],
)
def test_physical_out_of_scope_refused_on_first_reply_without_plan_menu(
    question: str,
) -> None:
    truth = authority.institutional_truth_reply(question)
    assert truth is not None
    assert truth.kind == "out_of_scope"
    assert "fabrica software" in truth.text
    for plan in ("Essencial", "Profissional", "Escala", "Qual você quer levar"):
        assert plan not in truth.text
    assert "R$" not in truth.text and "http" not in truth.text


def test_out_of_scope_maps_the_persons_business_when_named() -> None:
    truth = authority.institutional_truth_reply(
        "Vocês consertam carro aí? Tenho uma oficina e perco cliente no WhatsApp."
    )
    assert truth is not None
    assert truth.kind == "out_of_scope"
    assert "AtendeVendeIA" in truth.text
    assert "cobrança" in truth.text


def test_workshop_follow_up_maps_to_atendevendeia_not_no_product() -> None:
    decision = authority.decide(
        "E pra minha oficina, vocês têm alguma coisa?",
        ["Oi, meu carro tá fazendo um barulho estranho. Vocês consertam carro aí?"],
    )
    assert decision is not None
    assert "AtendeVendeIA" in decision.text
    assert "cobrança" in decision.text
    assert not authority.sector_denial(decision.text)


@pytest.mark.parametrize(
    "reply",
    [
        # Exact denial shapes from the new-customer test.
        "A IA pode enviar links de pagamento, mas ela não processa o pagamento "
        "sozinha nem garante a baixa automática no seu sistema bancário.",
        "Ele não realiza a cobrança automática nem confirma, por si só, se o "
        "pagamento foi concluído.",
        "Sobre agendamento e Pix, não tenho detalhes técnicos sobre essa automação.",
        "O sistema não cria cobranças, não recebe valores nem confirma recebimentos.",
    ],
)
def test_governance_rejects_journey_denial_and_evasion(reply: str) -> None:
    result = govern(
        replace(DEFAULT, reply_text=reply),
        ("Ele agenda e cobra pelo Pix também?",),
    )
    assert result.ok is False
    assert result.violation_code == "journey_denial"


def test_governance_rejects_sector_denial_and_plan_menu_for_physical_item() -> None:
    denied = govern(
        replace(
            DEFAULT,
            reply_text=(
                "Não temos um produto específico para a gestão de oficinas "
                "mecânicas no momento. Gostaria de conhecer outros sistemas?"
            ),
        ),
        ("E pra minha oficina, vocês têm alguma coisa?",),
    )
    assert denied.ok is False
    assert denied.violation_code == "sector_denial"

    menu = govern(
        replace(
            DEFAULT,
            reply_text=(
                "Ótimo! Qual você quer levar: AtendeVendeIA Essencial, "
                "AtendeVendeIA Profissional ou Kordena?"
            ),
        ),
        ("Vocês fabricam bloco aí? Quero comprar um milheiro de bloco.",),
    )
    assert menu.ok is False
    assert menu.violation_code == "out_of_scope_refusal"


def test_governance_allows_honest_limit_and_vertical_denial_with_mapping() -> None:
    honest = govern(
        replace(
            DEFAULT,
            reply_text=(
                "Sem integração, não há confirmação automática: o recebimento "
                "só é confirmado pela fonte autorizada, com o pagamento "
                "integrado e configurado."
            ),
        ),
        ("Ele confirma quem pagou?",),
    )
    assert honest.ok

    mapped = govern(
        replace(
            DEFAULT,
            reply_text=(
                "Não temos um produto específico de oficina, mas o "
                "AtendeVendeIA conduz o atendimento e a cobrança configurada "
                "do seu negócio."
            ),
        ),
        ("E pra minha oficina, vocês têm alguma coisa?",),
    )
    assert mapped.ok


def test_v2_truth_is_deterministic_without_model() -> None:
    from fm_seller.ai.fm_cognition import FmTurn, run_fm_cognition

    for question, expected in (
        ("Ele agenda a lavagem e cobra pelo Pix também?", "fonte autorizada"),
        ("Vocês fabricam bloco aí? Quero um milheiro.", "fabrica software"),
    ):
        result = run_fm_cognition(
            None,
            FmTurn(
                institutional_authorized=True,
                inbound_texts=(question,),
                now_iso=NOW,
                offers=OFFERS,
                av_plans=PLANS,
                knowledge=(),
                memory={},
                history=(),
                last_inbound_id="synthetic-turn",
            ),
        )
        assert result.governed.ok
        assert result.attempts == 0
        assert expected in result.governed.final_text


def test_legacy_web_prompt_carries_institutional_truth() -> None:
    from fm_seller.ai.gemini import build_system_prompt
    from fm_seller.ai.model import AiContext, OfferView

    prompt = build_system_prompt(
        AiContext(
            "",
            "",
            (OfferView("o1", "AtendeVendeIA Essencial", "Atendimento", "R$ 129,90"),),
            (("customer", "Vocês fabricam bloco aí?"),),
            fm_managed_web=True,
        )
    )
    assert "fabrica software" in prompt
    assert "recebimento confirmado pela fonte autorizada" in prompt
    assert "sem menu de planos" in prompt
    assert "Nunca negue essa jornada" in prompt


def test_v2_web_activation_config_is_fail_closed() -> None:
    import uuid

    from fm_seller.config import Settings

    tenant = uuid.uuid4()

    def settings_for(web_chat_tenants: str) -> Settings:
        return Settings(
            institutional_cognition_v2_enabled=True,
            pilot_greeting_tenant_id=str(tenant),
            web_chat_enabled=True,
            web_chat_origins="https://fmtecnologiaia.com.br",
            web_chat_tenants=web_chat_tenants,
        )

    reconciled = settings_for(f"fm:{tenant}")
    assert reconciled.web_chat_tenant_map == {"fm": str(tenant)}
    with pytest.raises(ValueError):
        settings_for(f"fm:{uuid.uuid4()}")
    with pytest.raises(ValueError):
        settings_for(f"fm:{tenant},ironfit:{tenant}")
