"""FM-only governance: synthetic data, no provider access or runtime activation."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from fm_seller.ai import commercial_authority as authority
from fm_seller.ai import fm_knowledge, portfolio
from fm_seller.ai.fm_governance import FmModelOutput, parse_fm_output, validate_and_compose

NOW = "2026-12-06T20:00:00+00:00"
PLANS = [
    {"key": "av-" + name.lower(), "display_name": name, "price_cents": cents, "quota": quota}
    for name, cents, quota in (
        ("Essencial", 12990, 500),
        ("Profissional", 19990, 1000),
        ("Escala", 39990, 3000),
    )
]
OFFERS = [
    {
        "id": p["key"],
        "name": "AtendeVendeIA " + str(p["display_name"]),
        "category": "FMPORTFOLIO:AtendeVendeIA",
        "price_cents": p["price_cents"],
        "payment_url": "https://pay.cakto.com.br/test-" + str(p["key"]),
        "active": True,
    }
    for p in PLANS
] + [
    {
        "id": f"iron-{tier.lower()}-{period}",
        "name": f"Iron Fit {tier} ({period})",
        "category": "FMPORTFOLIO:Iron Fit Core",
        "price_cents": 12345 + i * 100,
        "payment_url": f"https://pay.cakto.com.br/test-{tier}-{period}",
        "active": True,
    }
    for i, tier in enumerate(("Start", "Growth", "Scale", "Enterprise"))
    for period in ("mensal", "anual")
]
DEFAULT = FmModelOutput(
    "O AtendeVendeIA pode apoiar seu atendimento conforme configuração.",
    "product_explanation",
    ("AtendeVendeIA",),
    ("av.attendance",),
    "none",
    False,
)


def govern(
    output: FmModelOutput = DEFAULT,
    messages: tuple[str, ...] = ("Como funciona?",),
    **overrides: Any,
) -> Any:
    kwargs: dict[str, Any] = {
        "inbound_texts": messages,
        "offers": OFFERS,
        "av_plans": PLANS,
        "knowledge": (),
        "memory": {},
        "customer_name": "",
        "now_iso": NOW,
        "last_inbound_id": "synthetic-turn",
    }
    kwargs.update(overrides)
    return validate_and_compose(output, **kwargs)


def test_contract_strict_and_natural_answer() -> None:
    payload = {
        "reply_text": DEFAULT.reply_text,
        "intent": DEFAULT.intent,
        "products_in_focus": ["AtendeVendeIA"],
        "capability_ids": ["av.attendance"],
        "commercial_action": "none",
        "topic_switched": False,
    }
    assert parse_fm_output(payload) == DEFAULT
    for change in (
        {"topic_switched": 1},
        {"intent": "invented"},
        {"products_in_focus": ["FM Command"]},
        {"capability_ids": ["invented"]},
        {"capability_ids": ["av.attendance"] * 2},
        {"extra": True},
        {"reply_text": "a" * 1201},
        {"handoff_reason": "invented"},
    ):
        assert parse_fm_output({**payload, **change}) is None
    assert govern().ok and govern().final_text == DEFAULT.reply_text


@pytest.mark.parametrize(
    "text",
    [
        "Custa R$ 99,00",
        "Custa 99,00",
        "O plano custa noventa reais",
        "Veja https://golpe.example",
        "Veja golpe.example",
        "chave Pix",
        "Use av.schedule",
        "FM_NEEDS",
        "INTERNAL_EVIDENCE",
        "O agendamento confirmado automaticamente.",
        "Economia tributária garantida",
        "Disparamos campanhas em massa",
        "Enviei o link.",
        "A assinatura ativada.",
        "A franquia de 500 respostas de IA.",
        "R\u200b$ 1",
    ],
)
def test_rejects_untrusted_prose(text: str) -> None:
    assert not govern(replace(DEFAULT, reply_text=text)).ok


def test_capability_scope_and_readiness() -> None:
    assert not govern(replace(DEFAULT, capability_ids=("iron.access",))).ok
    assert not govern(
        replace(DEFAULT, capability_ids=("av.schedule",), reply_text="O agendamento funciona hoje.")
    ).ok
    assert govern(
        replace(
            DEFAULT,
            capability_ids=("av.schedule",),
            reply_text="A integração de agenda precisa ser validada.",
        )
    ).ok


def test_catalog_is_backend_only() -> None:
    result = govern(replace(DEFAULT, commercial_action="list_av_plans"))
    assert result.ok
    assert "R$" in result.final_text and "1.000 respostas" in result.final_text
    assert "https://" not in result.final_text
    assert not govern(replace(DEFAULT, commercial_action="list_av_plans"), offers=OFFERS[1:]).ok
    iron = portfolio.iron_catalog_text(OFFERS)
    assert iron and iron.count("\n") == 7 and "https://" not in iron
    assert portfolio.iron_catalog_text(OFFERS[:-1]) is None


def test_information_only_price_and_checkout_block() -> None:
    output = replace(
        DEFAULT,
        products_in_focus=("NFCore",),
        capability_ids=(),
        commercial_action="show_info_only_pricing",
        reply_text="Posso explicar os planos cadastrados.",
    )
    result = govern(
        output,
        knowledge=(
            ("FMPORTFOLIO:NFCore | Planos e valores cadastrados", "Plano sintético: R$ 100,00"),
        ),
    )
    assert result.ok and "não está disponível" in result.final_text
    assert "R$ 100,00" in result.final_text
    assert not govern(
        replace(output, commercial_action="send_checkout_link", selected_offer_id="av-essencial"),
        ("Quero contratar NFCore",),
    ).ok
    assert not govern(
        replace(output, commercial_action="none", reply_text="Quer que eu envie o link?")
    ).ok


def test_checkout_requires_current_choice_and_consent() -> None:
    output = replace(
        DEFAULT,
        commercial_action="send_checkout_link",
        intent="checkout_request",
        selected_offer_id="av-essencial",
    )
    good = govern(output, ("Quero contratar o Essencial, pode mandar o link",))
    assert good.ok and good.final_text.endswith("https://pay.cakto.com.br/test-av-essencial")
    for messages in (
        ("Quanto custa o Essencial?",),
        ("Não quero contratar Essencial",),
        ("Quero contratar Profissional",),
        ("Sim",),
        ("Quero contratar Essencial", "Não"),
        ("Quero contratar Essencial", "Qual a diferença?"),
        ("Quero contratar NFCore Essencial",),
    ):
        assert not govern(output, messages).ok
    iron = replace(
        output,
        products_in_focus=("Iron Fit Core",),
        capability_ids=(),
        selected_offer_id="iron-growth-anual",
    )
    assert govern(iron, ("Quero o Growth anual, manda o link",)).ok
    assert not govern(iron, ("Quero o Growth, manda o link",)).ok
    assert not govern(iron, ("Quero o Growth mensal, manda o link",)).ok


def test_bound_confirmation_requires_delivered_exact_current_offer() -> None:
    ask = govern(
        replace(
            DEFAULT,
            commercial_action="show_av_plan_detail",
            selected_plan_key="av-essencial",
            reply_text="Quer que eu envie o link?",
        ),
        ("Essencial",),
    )
    assert ask.ok and ask.updated_memory["pending_offer_id"] == "av-essencial"
    output = replace(
        DEFAULT, commercial_action="send_checkout_link", selected_offer_id="av-essencial"
    )
    context = {
        "memory": ask.updated_memory,
        "previous_bot": ask.final_text,
        "prior_bot_delivered": True,
    }
    assert govern(output, ("Sim",), **context).ok
    assert not govern(output, ("Não",), **context).ok
    assert not govern(replace(output, selected_offer_id="av-profissional"), ("Sim",), **context).ok
    assert not govern(replace(output, topic_switched=True), ("Sim",), **context).ok
    assert not govern(output, ("Sim",), **{**context, "prior_bot_delivered": False}).ok
    assert not govern(output, ("Sim",), **{**context, "previous_bot": "Outra pergunta?"}).ok
    assert not govern(output, ("Sim",), **{**context, "now_iso": "2026-12-08T20:00:00+00:00"}).ok


def test_development_consent_is_not_memory_alone() -> None:
    offer = govern(
        replace(
            DEFAULT,
            intent="dev_consultation_offer",
            commercial_action="offer_dev_consultation",
            reply_text="Gostaria de uma avaliação com a equipe de desenvolvimento?",
        )
    )
    assert offer.ok and not offer.handoff and offer.updated_memory["pending_dev_consultation"]
    confirmation = replace(
        DEFAULT, commercial_action="confirm_dev_consultation", intent="dev_consultation_confirm"
    )
    context = {
        "memory": offer.updated_memory,
        "previous_bot": offer.final_text,
        "prior_bot_delivered": True,
    }
    result = govern(confirmation, ("Sim, pode encaminhar",), **context)
    assert result.ok and result.handoff and result.handoff_reason == authority.DEV_REASON
    assert result.audit_event == "fm.commercial.development_requested"
    for message in ("Não", "Talvez", "Sim, mas depois", "Quanto custa?", "Ok"):
        assert not govern(confirmation, (message,), **context).ok
    assert not govern(confirmation, ("Sim",), memory=offer.updated_memory).ok


def test_handoff_and_name_require_current_evidence() -> None:
    output = replace(
        DEFAULT,
        commercial_action="handoff_human",
        handoff_reason="reembolso",
        intent="support_handoff",
    )
    assert govern(output, ("Já paguei e quero reembolso",)).handoff
    assert not govern(output, ("Oi",)).ok
    named = replace(DEFAULT, customer_name_detected="Marcos")
    assert govern(named, ("Oi, sou o Marcos, tenho uma clínica",)).detected_name == "Marcos"
    assert govern(named, ("Tenho uma clínica",)).detected_name is None
    assert govern(named, ("Meu nome é Marcos",), customer_name="Fábio").detected_name is None
    for name in ("None", "Sem Nome", "FM Tecnologia", "123", "Essencial"):
        assert govern(replace(named, customer_name_detected=name), (name,)).detected_name is None


def test_memory_switch_drops_old_scope_and_untrusted_fields() -> None:
    output = replace(
        DEFAULT,
        products_in_focus=("Kordena",),
        capability_ids=(),
        topic_switched=True,
        detected_segment="food",
    )
    memory = {
        "intro_done": True,
        "name_asked": True,
        "segment": "beauty",
        "products_in_focus": ["AtendeVendeIA"],
        "pending_offer_id": "old",
        "private": "do not propagate",
    }
    result = govern(output, ("Agora quero saber sobre pizzaria",), memory=memory)
    assert result.ok
    assert result.updated_memory["products_in_focus"] == ["Kordena"]
    assert result.updated_memory["pending_offer_id"] is None
    assert result.updated_memory["intro_done"] and result.updated_memory["name_asked"]
    assert "private" not in result.updated_memory


def test_knowledge_dossier_and_catalog_without_raw_urls() -> None:
    matrix = fm_knowledge.format_capability_matrix(authority.CAPABILITIES)
    assert all(cap.key in matrix for cap in authority.CAPABILITIES)
    assert "INTERNAL_EVIDENCE" not in matrix
    assert "FM Command" not in fm_knowledge.FM_INSTITUTIONAL_DOSSIER
    summary = fm_knowledge.format_catalog_summary(OFFERS, PLANS)
    assert "https://" not in summary and "monthly_ai_replies" in summary
    assert "iron-growth-anual" in summary
    items = [
        ("FMPORTFOLIO:FM | Quem somos?", "Empresa de tecnologia."),
        ("FMPORTFOLIO:Kordena | Pizza e restaurante", "Pedidos de pizza."),
        ("FMPORTFOLIO:Iron Fit Core | Academia", "Alunos."),
        ("FMPORTFOLIO:NFCore | Site", "https://example.test"),
        ("FMPORTFOLIO:NFCore | Planos e valores cadastrados", "R$ 100"),
        ("OUTRO:segredo", "Não pertence ao portfólio."),
    ]
    selected = fm_knowledge.select_relevant_knowledge(items, ["Tenho uma pizzaria, pizza"], [])
    assert selected[0] == items[0] and selected[1] == items[1]
    assert not any("https://" in a or "R$" in a or "segredo" in q for q, a in selected)
    assert fm_knowledge.select_relevant_knowledge([], [], [])


def test_plan_detail_uses_exact_decimal_and_refuses_wrong_plan() -> None:
    output = replace(
        DEFAULT, commercial_action="show_av_plan_detail", selected_plan_key="av-essencial"
    )
    result = govern(output, ("Essencial",))
    assert result.ok
    assert "R$ 129,90" in result.final_text and "500 respostas" in result.final_text
    assert not govern(output, ("Profissional",)).ok


def test_unbound_bare_name_is_not_identity_evidence() -> None:
    output = replace(DEFAULT, customer_name_detected="Marcos")
    assert govern(output, ("Marcos",)).detected_name is None
    assert (
        govern(
            output, ("Marcos",), previous_bot="Qual é seu nome?", prior_bot_delivered=True
        ).detected_name
        == "Marcos"
    )


def test_development_question_must_actually_request_consent() -> None:
    output = replace(
        DEFAULT,
        commercial_action="offer_dev_consultation",
        reply_text="A equipe de desenvolvimento existe. Quer conhecer os planos?",
    )
    assert not govern(output).ok


def test_model_cannot_emit_arbitrary_quota_even_without_price() -> None:
    assert not govern(replace(DEFAULT, reply_text="Inclui 7.000 respostas de IA.")).ok
    assert not govern(replace(DEFAULT, reply_text="Inclui quinhentas respostas de IA.")).ok
