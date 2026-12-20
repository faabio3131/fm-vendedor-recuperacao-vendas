"""Internal WhatsApp journeys: real app and PostgreSQL, simulated providers."""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, cast

import httpx
import pytest
from pydantic import SecretStr

from fm_seller.ai import commercial_authority as authority
from fm_seller.ai.fm_cognition import FIRST_CONTACT_INTRO
from fm_seller.ai.model import AiModel
from fm_seller.ai.seller import run_ai_replies
from fm_seller.channels.evolution_runtime import (
    EvolutionSender,
    RoutedWhatsAppSender,
    webhook_token,
)
from fm_seller.channels.inbound import OPT_OUT_REPLY
from fm_seller.channels.outbox import flush_outbox
from fm_seller.channels.whatsapp import upsert_conversation
from fm_seller.db import Database
from fm_seller.recovery.senders import SimulatedSender
from tests.conftest import Env, login_restricted, unique_email
from tests.test_evolution_runtime import FakeSendClient
from tests.test_fm_cognition import GOOD, Server, ok
from tests.test_fm_operational import DETAIL, Setup
from tests.test_openai import chain, response
from tests.test_ops import ops as ops


@pytest.mark.parametrize(
    "scenario",
    [
        "av_confirmed",
        "av_unconfirmed",
        "iron",
        "nfcore",
        "kordena",
        "human",
        "optout",
        "reserve_price",
        "reserve_legal",
        "reserve_outage",
    ],
)
def test_fm_whatsapp_pipeline(ops: tuple[Env, Database], scenario: str) -> None:
    # A new disposable PostgreSQL database per case: the global worker/outbox
    # cannot claim anything belonging to another test, let alone a real tenant.
    env, db = ops
    s = Setup(env, db)
    instance = "fmav-" + hashlib.sha256(s.tenant.bytes).hexdigest()[:32]
    cfg = s.cfg(evolution_webhook_key=SecretStr("synthetic-webhook-key-" + "x" * 40))
    env.sql(
        "UPDATE connections SET public_id=%s,config_encrypted=%s WHERE tenant_id=%s",
        (
            instance,
            env.box.encrypt({"instance_name": instance}, tenant_id=s.tid, provider="evolution"),
            s.tid,
        ),
    )
    env.sql(
        "INSERT INTO knowledge_items(tenant_id,question,answer,active) VALUES(%s,%s,%s,true)",
        (s.tid, "FMPORTFOLIO:Kordena | Planos e valores cadastrados", "R$ 150,00"),
    )
    if scenario == "kordena":
        # Kordena is for sale (owner decision 10/12/2026); prices come from Cakto offers.
        for period, cents in (("mensal", 15000), ("anual", 150000)):
            s.ids[f"kordena-{period}"] = str(
                env.sql(
                    "INSERT INTO offers(tenant_id,name,category,price_cents,currency,"
                    "payment_url,active) VALUES(%s,%s,%s,%s,'BRL',%s,true) RETURNING id",
                    (
                        s.tid,
                        f"Kordena ({period})",
                        "FMPORTFOLIO:Kordena",
                        cents,
                        f"https://pay.cakto.com.br/test-kordena-{period}",
                    ),
                )[0][0]
            )
    other = uuid.UUID(env.tenant("Other synthetic", unique_email("other")))
    with db.tx(tenant_id=other) as conn:
        _, other_conv = upsert_conversation(conn, other, s.phone, "")
    proposal: dict[str, Any] = {
        **GOOD,
        "products_in_focus": ["NFCore" if scenario == "nfcore" else "Kordena"],
        "capability_ids": [],
        "commercial_action": "show_info_only_pricing",
        "reply_text": "Posso apresentar os valores cadastrados.",
    }
    nf_price = {**proposal, "products_in_focus": ["NFCore"]}
    legal_question = (
        "Você precisa de atendimento e organização de contatos e consultas "
        "ou gestão de processos jurídicos?"
    )
    legal_first = {
        **GOOD,
        "reply_text": legal_question,
        "intent": "product_discovery",
        "capability_ids": [],
        "detected_segment": "legal",
    }
    legal_answer = {
        **GOOD,
        "reply_text": (
            "O AtendeVendeIA pode atender novos contatos pelo WhatsApp. "
            "A integração do CRM e da agenda precisa ser validada. "
            "A gestão de processos jurídicos não está confirmada. " + authority.DEV_CTA
        ),
        "intent": "dev_consultation_offer",
        "commercial_action": "offer_dev_consultation",
        "capability_ids": ["av.attendance", "av.crm", "av.schedule", "gap.legal"],
        "detected_segment": "legal",
    }
    reserve_server = Server()
    if scenario == "reserve_price":
        # Two turns, both providers down on the second (20/12/2026: no price shortcut).
        server = Server(httpx.Response(503), httpx.Response(503))
        reserve_server = Server(response(nf_price), httpx.Response(503))
    elif scenario == "reserve_legal":
        server = Server(*(httpx.Response(503) for _ in range(3)))
        reserve_server = Server(
            response(legal_first), response(legal_first), response(legal_answer)
        )
    elif scenario == "reserve_outage":
        server = Server(httpx.Response(429), httpx.Response(429))
        reserve_server = Server(httpx.Response(429), httpx.Response(429))
    elif scenario in ("av_confirmed", "av_unconfirmed", "optout"):
        server = Server(ok(DETAIL), ok(s.checkout()), ok())
    elif scenario == "iron":
        server = Server(
            ok(
                {
                    **s.checkout(),
                    "products_in_focus": ["Iron Fit Core"],
                    "capability_ids": [],
                    "selected_offer_id": s.ids["iron-growth-anual"],
                }
            )
        )
    elif scenario == "nfcore":
        server = Server(ok(proposal))
    elif scenario == "kordena":
        server = Server(
            ok(
                {
                    **proposal,
                    "intent": "plan_inquiry",
                    "commercial_action": "list_kordena_plans",
                    "reply_text": "Estes são os planos do Kordena. Qual período você prefere?",
                }
            ),
            ok(
                {
                    **s.checkout(),
                    "products_in_focus": ["Kordena"],
                    "capability_ids": [],
                    "selected_offer_id": s.ids["kordena-mensal"],
                }
            ),
        )
    else:
        server = Server()
    model: AiModel
    if scenario.startswith("reserve_"):
        model = chain(server, reserve_server)
    else:
        model = server.model(retries=0)
    fake = FakeSendClient()
    sender = RoutedWhatsAppSender(
        SimulatedSender(),
        EvolutionSender(cast(Any, fake)),
        meta_enabled=False,
        evolution_enabled=True,
        general_enabled=True,
    )
    path = f"/v1/webhooks/evolution/{instance}"
    headers = {"x-fm-evolution-auth": webhook_token(cfg, s.tenant, instance)}
    with s.client(model, cfg) as client:

        def inbound(body: str) -> dict[str, Any]:
            event = {
                "event": "messages.upsert",
                "instance": instance,
                "data": {
                    "key": {
                        "remoteJid": s.phone + "@s.whatsapp.net",
                        "fromMe": False,
                        "id": uuid.uuid4().hex,
                    },
                    "message": {"conversation": body},
                    "pushName": "Synthetic",
                },
            }
            assert client.post(path, json=event).status_code == 401
            response = client.post(path, json=event, headers=headers)
            assert response.status_code == 200
            counts = response.json()
            assert counts["messages"] == 1
            replay = client.post(path, json=event, headers=headers)
            assert replay.status_code == 200 and replay.json()["duplicates"] == 1
            return cast(dict[str, Any], counts)

        def process() -> None:
            run_ai_replies(db, model, pilot_settings=cfg, box=env.box)

        def send(*, receipt: bool = True) -> str:
            before = len(fake.sent)
            provider_id = uuid.uuid4().hex
            fake.result = {"key": {"id": provider_id}}
            assert flush_outbox(db, env.box, sender).sent == 1
            assert len(fake.sent) == before + 1
            body = fake.sent[-1]["text"]
            assert fake.sent[-1]["number"] == s.phone
            assert s.replies()[-1][2] == "sent"
            if receipt:
                receipt_data = {"keyId": provider_id, "status": "READ"}
                event = {
                    "event": "messages.update",
                    "instance": instance,
                    "data": receipt_data,
                }
                assert client.post(path, json=event).status_code == 401
                assert client.post(path, json=event, headers=headers).status_code == 200
                assert client.post(path, json=event, headers=headers).status_code == 200
                receipt_data["status"] = "SERVER_ACK"
                assert client.post(path, json=event, headers=headers).status_code == 200
                assert s.replies()[-1][2] == "read"
            assert flush_outbox(db, env.box, sender).sent == 0
            assert len(fake.sent) == before + 1
            return cast(str, body)

        if scenario == "reserve_price":
            inbound("Quais os valores do NFCore?")
            process()
            assert "R$ 100,00" in send()
            inbound("Qual o valor do essencial")
            process()
            body = send()
            assert "Essencial" in body and "R$" in body
            assert "NFCore" not in body and "https://" not in body
            assert s.projection()["products_in_focus"] == ["AtendeVendeIA"]
            assert s.projection()["pending_action"] is None
            # 20/12/2026: the price question went to the AI first; with both
            # providers down, the exact registered price is the reserve answer.
            assert s.used() == {"calls": 1, "failures": 1, "tokens_in": 13, "tokens_out": 9}
            assert s.env.sql(
                "SELECT detail->>'source',detail->>'fallback' FROM audit_log "
                "WHERE tenant_id=%s AND action='fm.cognition.turn' "
                "AND detail->>'response_id'=%s",
                (s.tid, str(s.replies()[-1][0])),
            ) == [("cognition", "true")]
        elif scenario == "reserve_legal":
            inbound("Tenho um escritório de advocacia")
            process()
            # A new conversation opens with AnaClara's introduction.
            assert send() == f"{FIRST_CONTACT_INTRO} {legal_question}"
            inbound("As duas opções")
            process()
            body = send()
            assert body == legal_answer["reply_text"] and body != legal_question
            assert "AtendeVendeIA" in body and "processos jurídicos não está confirmada" in body
            assert "https://" not in body
            assert s.projection()["active_capabilities"] == legal_answer["capability_ids"]
            assert s.projection()["pending_action"] == "awaiting_dev_consent"
            assert "cliente já respondeu" in reserve_server.request(2)["messages"][0]["content"]
            projected = json.loads(reserve_server.request(2)["messages"][1]["content"])
            assert (
                projected["last_delivered_assistant"] == f"{FIRST_CONTACT_INTRO} {legal_question}"
            )
            assert projected["current_inbound"] == ["As duas opções"]
            assert s.used() == {"calls": 2, "failures": 0, "tokens_in": 39, "tokens_out": 27}
        elif scenario == "reserve_outage":
            inbound("Como funciona o atendimento?")
            process()
            assert "R$" not in send()
            inbound("Qual o valor do essencial")
            process()
            body = send()
            assert "Essencial" in body and "R$" in body
            assert "https://" not in body and s.projection()["pending_action"] is None
            assert s.used() == {"calls": 0, "failures": 2, "tokens_in": 0, "tokens_out": 0}
        elif scenario in ("av_confirmed", "av_unconfirmed", "optout"):
            inbound("Quero conhecer os detalhes do plano Essencial")
            process()
            price = send(receipt=scenario != "av_unconfirmed")
            assert "R$" in price and "https://" not in price
            if scenario == "optout":
                assert inbound("SAIR")["opt_outs"] == 1
                process()
                assert send() == OPT_OUT_REPLY
                assert s.projection() == {}
                inbound("Oi")
                process()
                assert flush_outbox(db, env.box, sender).sent == 0
                assert len(fake.sent) == 2 and len(server.requests) == 1
            else:
                inbound("Sim")
                process()
                body = send()
                assert ("https://pay.cakto.com.br/test-av-essencial" in body) == (
                    scenario == "av_confirmed"
                )
                if scenario == "av_unconfirmed":
                    assert "https://" not in body
        elif scenario == "iron":
            inbound("Quero o Growth anual, manda o link")
            process()
            assert "https://pay.cakto.com.br/test-Growth-anual" in send()
        elif scenario == "nfcore":
            inbound("Quais os valores do NFCore?")
            process()
            body = send()
            assert "não está disponível para contratação" in body and "https://" not in body
            assert "R$ 100,00" in body
        elif scenario == "kordena":
            inbound("Quais os valores do Kordena?")
            process()
            body = send()
            assert "R$ 150,00" in body and "R$ 1.500,00" in body and "https://" not in body
            inbound("Quero o Kordena mensal, manda o link")
            process()
            assert "https://pay.cakto.com.br/test-kordena-mensal" in send()
        else:
            inbound("Quero falar com um atendente")
            process()
            assert send() and not server.requests

        # Inspect the actual authenticated inbox endpoint, not just a SQL row.
        client.headers["Origin"] = cfg.web_origin
        assert login_restricted(client, s.email).status_code == 200
        detail = client.get(f"/v1/inbox/{s.conv}")
        assert detail.status_code == 200
        assert detail.json()["messages"]
        assert detail.json()["messages"][-1]["body"]
        if scenario == "human":
            assert detail.json()["status"] == "human"
        if scenario.startswith("reserve_"):
            assert detail.json()["status"] == "bot"
            expected = 3 if scenario == "reserve_legal" else 2
            assert len(server.requests) == len(reserve_server.requests) == expected
            assert all(s.phone not in req.content.decode() for req in reserve_server.requests)
        assert client.get(f"/v1/inbox/{other_conv}").status_code == 404
    assert env.sql("SELECT count(*) FROM messages WHERE tenant_id=%s", (other,)) == [(0,)]
