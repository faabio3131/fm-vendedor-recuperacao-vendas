"""Atendimento conversacional dos clientes do SaaS: sem atalhos por palavra, ligado por conta,
e sem vazar dado de uma conta para outra."""

from __future__ import annotations

import uuid

import pytest

from fm_seller.ai.gemini import CONVERSATION_RULES, build_system_prompt
from fm_seller.ai.model import AiContext, AiReply, SimulatedAiModel
from fm_seller.ai.seller import merchant_cognition, run_ai_replies
from fm_seller.channels.outbound import HANDOFF_MESSAGE
from fm_seller.channels.whatsapp import upsert_conversation
from fm_seller.config import Settings
from fm_seller.db import Database
from tests.conftest import Env, unique_email

FM = "19d835d5-2d72-4e75-a3f3-0b1bc9330789"


def settings(value: str, **extra: object) -> Settings:
    return Settings(merchant_cognition_tenants=value, **extra)  # type: ignore[arg-type]


class Shop:
    def __init__(self, env: Env, db: Database, name: str, product: str, cents: int) -> None:
        self.env = env
        self.tid = env.tenant(name, unique_email("conv"))
        self.tenant = uuid.UUID(self.tid)
        self.link = f"https://pay.example.test/{self.tid}"
        env.sql(
            "INSERT INTO tenant_settings (tenant_id, ai_enabled, ai_persona) VALUES (%s, true, %s)",
            (self.tid, f"Atendente da {name}"),
        )
        env.sql(
            "INSERT INTO offers (tenant_id, name, description, price_cents, payment_url) "
            "VALUES (%s, %s, %s, %s, %s)",
            (self.tid, product, f"Descrição de {product}", cents, self.link),
        )
        env.sql(
            "INSERT INTO knowledge_items (tenant_id, question, answer) VALUES (%s, %s, %s)",
            (self.tid, "Qual o horário de atendimento?", f"Horário da {name}: 8h às 18h."),
        )
        self.offer = str(env.sql("SELECT id FROM offers WHERE tenant_id=%s", (self.tid,))[0][0])
        with db.tx(tenant_id=self.tenant) as conn:
            _, self.conv = upsert_conversation(conn, self.tenant, "5511944442222", "Dani Silva")

    def say(self, body: str) -> None:
        self.env.sql(
            "INSERT INTO messages (tenant_id, conversation_id, direction, author, body, status, "
            "handled) VALUES (%s, %s, 'in', 'customer', %s, 'received', false)",
            (self.tid, self.conv, body),
        )

    def outbound(self) -> list[str]:
        return [
            row[0]
            for row in self.env.sql(
                "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'out' "
                "ORDER BY created_at",
                (self.conv,),
            )
        ]


@pytest.fixture
def clean(env: Env) -> Env:
    env.sql("UPDATE messages SET handled = true WHERE direction = 'in'")  # fila global
    return env


def test_switch_is_off_by_default_and_never_touches_the_fm_account() -> None:
    other = uuid.uuid4()
    site = uuid.uuid4()
    assert not merchant_cognition(settings(""), other)
    assert not merchant_cognition(None, other)
    assert merchant_cognition(settings(f" {str(other).upper()} , {site}"), other)
    assert not merchant_cognition(settings(str(site)), other)
    every = settings("*", pilot_greeting_tenant_id=FM, web_chat_tenants=f"nfcore:{site}")
    assert merchant_cognition(every, other)
    assert not merchant_cognition(every, uuid.UUID(FM))
    assert not merchant_cognition(every, site)
    assert not merchant_cognition(settings(FM, pilot_greeting_tenant_id=FM), uuid.UUID(FM))


def test_keyword_shortcut_only_when_switch_is_off(clean: Env, db: Database) -> None:
    shop = Shop(clean, db, "Loja A", "Curso X", 19700)
    model = SimulatedAiModel(forced=AiReply("Claro, Dani! Me conta o que você quer aprender?"))
    shop.say("Quanto custa o Curso X?")
    run_ai_replies(db, model, pilot_settings=settings(""))
    assert model.calls == []
    assert "R$ 197,00" in shop.outbound()[-1]

    for body in ("Quanto custa o Curso X?", "Qual o horário de atendimento?", "quero comprar"):
        shop.say(body)
        run_ai_replies(db, model, pilot_settings=settings(shop.tid))
        assert shop.outbound()[-1] == "Claro, Dani! Me conta o que você quer aprender?"
    assert len(model.calls) == 3
    assert all(call.conversational for call in model.calls)


def test_each_account_only_sees_and_sells_its_own_data(clean: Env, db: Database) -> None:
    first = Shop(clean, db, "Loja A", "Curso X", 19700)
    second = Shop(clean, db, "Loja B", "Plano Pilates", 8900)
    cfg = settings("*")
    model = SimulatedAiModel(forced=AiReply("{oferta} sai por {preco}.", first.offer))
    first.say("e o valor?")
    run_ai_replies(db, model, pilot_settings=cfg)
    assert first.outbound()[-1] == "Curso X sai por R$ 197,00."
    ctx = model.calls[-1]
    assert [o.id for o in ctx.offers] == [first.offer]
    assert ctx.persona == "Atendente da Loja A"
    assert [answer for _, answer in ctx.knowledge] == ["Horário da Loja A: 8h às 18h."]
    prompt = build_system_prompt(ctx)
    assert "Loja B" not in prompt and "Pilates" not in prompt and "FM Tecnologia" not in prompt

    # A oferta da loja A não existe para a loja B: a resposta é barrada, nunca enviada.
    second.say("e o valor?")
    run_ai_replies(db, model, pilot_settings=cfg)
    assert second.outbound() == [HANDOFF_MESSAGE]
    assert clean.sql("SELECT status FROM conversations WHERE id=%s", (second.conv,)) == [("human",)]


def test_conversation_rules_only_in_conversational_mode() -> None:
    base = AiContext(persona="", customer_name="", offers=(), history=())
    assert CONVERSATION_RULES not in build_system_prompt(base)
    on = AiContext(persona="", customer_name="", offers=(), history=(), conversational=True)
    assert CONVERSATION_RULES in build_system_prompt(on)
