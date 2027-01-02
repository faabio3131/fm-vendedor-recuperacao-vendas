"""Falhas do teste real de 02/01/2027 no WhatsApp. Dados sintéticos.

Nome de perfil com inicial, bloco fixo de planos repetido e resposta pronta
no lugar da IA.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from fm_seller.ai.fm_cognition import (
    FmModelContext,
    FmProposal,
    FmTurn,
    run_fm_cognition,
)
from fm_seller.ai.fm_governance import FmModelOutput, GovernedResult, greeting_name
from tests.test_fm_governance import DEFAULT, NOW, OFFERS, PLANS

OFFER_BY_AI = (
    "Fábio, para sua fábrica o AtendeVendeIA cuida dos orçamentos no WhatsApp. "
    "O Essencial sai por R$ 129,90 por mês, o Profissional por R$ 199,90 e o "
    "Escala por R$ 399,90. Quantos pedidos chegam por dia?"
)


class Model:
    available = True

    def __init__(self, *outputs: FmModelOutput) -> None:
        self.outputs = list(outputs)
        self.contexts: list[FmModelContext] = []

    def reply_fm(self, ctx: FmModelContext) -> FmProposal:
        self.contexts.append(ctx)
        index = min(len(self.contexts), len(self.outputs)) - 1
        return FmProposal(output=self.outputs[index])


def long_history(last_reply: str = "Posso explicar como funciona.") -> tuple[tuple[str, str], ...]:
    turns = tuple(
        pair
        for n in range(20)
        for pair in (("customer", f"pergunta {n}"), ("assistant", f"resposta {n}"))
    )
    return (*turns, ("customer", "e agora?"), ("assistant", last_reply))


def turn(
    message: str, history: tuple[tuple[str, str], ...] = (), name: str = "Fábio A Silva"
) -> FmTurn:
    previous = next((body for who, body in reversed(history) if who == "assistant"), "")
    return FmTurn(
        institutional_authorized=True,
        inbound_texts=(message,),
        now_iso=NOW,
        offers=OFFERS,
        av_plans=PLANS,
        knowledge=(),
        memory={},
        history=history,
        customer_name=name,
        previous_bot=previous,
        prior_bot_delivered=bool(previous),
        last_inbound_id="synthetic-turn",
    )


def answer(text: str, action: str = "none") -> FmModelOutput:
    return replace(
        DEFAULT,
        reply_text=text,
        commercial_action=action,
        products_in_focus=("AtendeVendeIA",),
        capability_ids=(),
        topic_switched=True,
    )


def text_of(governed: GovernedResult) -> str:
    assert governed.ok
    return governed.final_text


@pytest.mark.parametrize(
    ("profile", "expected"),
    [
        ("Fábio A Silva", "Fábio"),
        ("Fábio A. Silva", "Fábio"),
        ("Maria da Conceição dos Santos", "Maria"),
        ("Sophia", "Sophia"),
        ("صوفيا", "صوفيا"),
        ("Loja do João", None),
        ("Fábio 2", None),
        ("", None),
    ],
)
def test_greeting_name_from_profile(profile: str, expected: str | None) -> None:
    assert greeting_name(profile) == expected


def test_name_with_initial_reaches_the_model_in_a_long_conversation() -> None:
    model = Model(answer("Fábio, posso ajudar com o seu atendimento no WhatsApp."))
    result = run_fm_cognition(model, turn("Tenho um consultório", long_history()))
    assert json.loads(model.contexts[0].data_json)["customer_name"] == "Fábio"
    assert result.attempts == 1 and "Fábio" in text_of(result.governed)


def test_missing_name_is_retried_and_never_costs_the_reply() -> None:
    plain = answer("Posso ajudar com o seu atendimento no WhatsApp.")
    named = answer("Fábio, posso ajudar com o seu atendimento no WhatsApp.")
    retried = run_fm_cognition(Model(plain, named), turn("Tenho um consultório", long_history()))
    assert retried.violations == ("name_missing",) and "Fábio" in text_of(retried.governed)
    stubborn = run_fm_cognition(Model(plain), turn("Tenho um consultório", long_history()))
    assert not stubborn.fallback
    assert text_of(stubborn.governed) == plain.reply_text


def test_same_subject_never_costs_a_second_call_for_the_name() -> None:
    same = replace(answer("Posso ajudar com o seu atendimento."), topic_switched=False)
    result = run_fm_cognition(Model(same), turn("as duas", long_history()))
    assert result.attempts == 1 and not result.violations


def test_recently_used_name_is_not_forced_again() -> None:
    model = Model(answer("Posso ajudar com o seu atendimento no WhatsApp."))
    result = run_fm_cognition(model, turn("e o preço?", long_history("Claro, Fábio.")))
    assert result.attempts == 1 and not result.violations


def test_offer_written_by_the_ai_gets_no_pasted_block() -> None:
    model = Model(answer(OFFER_BY_AI, "list_av_plans"))
    final = text_of(
        run_fm_cognition(model, turn("Tenho uma fábrica de papel", long_history())).governed
    )
    assert final == OFFER_BY_AI


def test_plan_block_is_still_attached_when_the_ai_omits_the_prices() -> None:
    model = Model(answer("Fábio, o AtendeVendeIA cuida dos orçamentos.", "list_av_plans"))
    final = text_of(
        run_fm_cognition(model, turn("Tenho uma fábrica de papel", long_history())).governed
    )
    assert "R$ 129,90/mês" in final and "R$ 399,90/mês" in final


def test_plans_already_shown_are_not_pasted_again() -> None:
    history = long_history(OFFER_BY_AI)
    model = Model(answer("Fábio, no consultório ele responde os pacientes.", "list_av_plans"))
    final = text_of(run_fm_cognition(model, turn("Tenho um consultório", history)).governed)
    assert "R$" not in final
    again = text_of(run_fm_cognition(model, turn("Quais são os planos?", history)).governed)
    assert "R$ 129,90/mês" in again


def test_payment_data_request_gets_no_plan_list_and_a_clear_answer() -> None:
    reply = (
        "Fábio, por segurança eu não envio chave nem dados de pagamento por mensagem. "
        "O pagamento é só pelo checkout oficial. Qual plano você quer para eu mandar o link?"
    )
    model = Model(answer(reply, "list_av_plans"))
    final = text_of(run_fm_cognition(model, turn("Passa a chave pix aí", long_history())).governed)
    assert final == reply


def test_out_of_scope_is_answered_by_the_ai_in_its_own_words() -> None:
    reply = (
        "Fábio, panela a FM não fabrica: a gente faz software. Se você tiver um negócio, "
        "o AtendeVendeIA atende seus clientes no WhatsApp. Qual é o seu ramo?"
    )
    model = Model(answer(reply))
    result = run_fm_cognition(
        model,
        turn("Você fabrica panela? Quero comprar um conjunto com frete", long_history()),
    )
    assert result.attempts == 1 and text_of(result.governed) == reply


def test_fixed_truth_remains_the_safety_net_when_the_ai_keeps_failing() -> None:
    model = Model(answer("Vendemos panelas, sim."))
    result = run_fm_cognition(
        model, turn("Você fabrica panela? Quero comprar um conjunto", long_history())
    )
    assert result.attempts == 3 and not result.fallback
    assert "fabrica software" in text_of(result.governed)
