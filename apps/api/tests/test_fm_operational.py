"""PR 3 integration tests on real PostgreSQL/RLS and simulated provider HTTP."""

from __future__ import annotations

import hashlib
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from psycopg import IntegrityError

from fm_seller.ai import fm_operational, usage
from fm_seller.ai.fm_cognition import FIRST_CONTACT_INTRO
from fm_seller.ai.fm_operational import institutional_scope, institutional_tenant
from fm_seller.ai.model import AiModel, AiReply, SimulatedAiModel
from fm_seller.ai.seller import (
    _farewell_only,
    _handle_conversation,
    _silent_whatsapp_turn,
    run_ai_replies,
)
from fm_seller.api.app import create_app
from fm_seller.channels.inbound import OPT_OUT_REPLY, record_inbound
from fm_seller.channels.manual_attendance import discard_automation
from fm_seller.channels.outbox import _send_one
from fm_seller.channels.whatsapp import upsert_conversation
from fm_seller.config import Settings
from fm_seller.db import Database
from fm_seller.recovery import checkout_link
from fm_seller.recovery.senders import SimulatedSender
from fm_seller.services import audit
from tests.conftest import Env, unique_email
from tests.test_fm_cognition import GOOD, Server, ok
from tests.test_fm_governance import OFFERS

ORIGIN = "https://fmtecnologiaia.com.br"


class Setup:
    def __init__(self, env: Env, db: Database) -> None:
        self.env, self.db = env, db
        self.email = unique_email("fm-v2")
        self.tid = env.tenant("FM synthetic", self.email, plan="av-essencial")
        self.tenant = uuid.UUID(self.tid)
        self.phone = "55119" + str(uuid.uuid4().int % 100000000).zfill(8)
        env.sql(
            "INSERT INTO tenant_settings(tenant_id,ai_enabled,ai_persona) "
            "VALUES(%s,true,'AnaClara') "
            "ON CONFLICT(tenant_id) DO UPDATE SET ai_enabled=true,ai_persona='AnaClara'",
            (self.tid,),
        )
        env.sql(
            "INSERT INTO connections(tenant_id,provider,public_id,config_encrypted,status) "
            "VALUES(%s,'evolution',%s,%s,'connected')",
            (self.tid, uuid.uuid4().hex, b"synthetic-not-a-credential"),
        )
        for label in ("FM", "Iron Fit Core", "NFCore", "Kordena", "AtendeVendeIA"):
            env.sql(
                "INSERT INTO knowledge_items(tenant_id,question,answer,active) "
                "VALUES(%s,%s,%s,true)",
                (self.tid, f"FMPORTFOLIO:{label} | O que faz?", f"{label} apoia a gestão."),
            )
        env.sql(
            "INSERT INTO knowledge_items(tenant_id,question,answer,active) VALUES(%s,%s,%s,true)",
            (self.tid, "FMPORTFOLIO:NFCore | Planos e valores cadastrados", "R$ 100,00"),
        )
        plans = {
            key: cents
            for key, cents in env.sql(
                "SELECT key,price_monthly_cents FROM plans "
                "WHERE key IN ('av-essencial','av-profissional','av-escala')"
            )
        }
        self.ids: dict[str, str] = {}
        for offer in OFFERS:
            key = str(offer["id"])
            oid = env.sql(
                "INSERT INTO offers(tenant_id,name,category,price_cents,"
                "currency,payment_url,active) "
                "VALUES(%s,%s,%s,%s,'BRL',%s,true) RETURNING id",
                (
                    self.tid,
                    offer["name"],
                    offer["category"],
                    plans.get(key, offer["price_cents"]),
                    offer["payment_url"],
                ),
            )[0][0]
            self.ids[key] = str(oid)
        with db.tx(tenant_id=self.tenant) as conn:
            self.contact, self.conv = upsert_conversation(conn, self.tenant, self.phone, "")

    def cfg(self, **changes: Any) -> Settings:
        values = {
            "institutional_cognition_v2_enabled": True,
            "pilot_greeting_tenant_id": self.tid,
            "web_chat_enabled": True,
            "web_chat_tenants": f"fm:{self.tid}",
            "web_chat_origins": ORIGIN,
            "evolution_enabled": True,
            "evolution_api_base_url": "https://evolution.example.test",
            "evolution_send_enabled": True,
        }
        return self.env.settings().model_copy(update={**values, **changes})

    def incoming(self, text: str, provider: str | None = None) -> dict[str, int]:
        counts = {"messages": 0, "opt_outs": 0, "duplicates": 0}
        with self.db.tx(tenant_id=self.tenant) as conn:
            record_inbound(
                conn,
                self.tenant,
                contact_id=self.contact,
                conv_id=self.conv,
                identity=self.phone,
                text=text,
                message_id=provider or uuid.uuid4().hex,
                counts=counts,
            )
        return counts

    def process(self, model: AiModel, cfg: Settings | None = None) -> str:
        with self.db.tx(tenant_id=self.tenant) as conn:
            return _handle_conversation(
                conn,
                model,
                self.tenant,
                self.conv,
                datetime.now(UTC),
                pilot_settings=cfg or self.cfg(),
                box=self.env.box,
            )

    def replies(self) -> list[tuple[Any, ...]]:
        return self.env.sql(
            "SELECT id,body,status FROM messages WHERE tenant_id=%s AND conversation_id=%s "
            "AND direction='out' ORDER BY created_at,id",
            (self.tid, self.conv),
        )

    def projection(self) -> dict[str, Any]:
        row = self.env.sql(
            "SELECT fm_commercial_context FROM conversations WHERE id=%s", (self.conv,)
        )[0][0]
        assert isinstance(row, dict)
        return row

    def used(self) -> dict[str, int]:
        with self.db.tx(tenant_id=self.tenant) as conn:
            return usage.month_usage(conn, self.tenant, "UTC")

    def client(self, model: AiModel, cfg: Settings | None = None) -> TestClient:
        return TestClient(
            create_app(cfg or self.cfg(), db=self.db, box=self.env.box, ai_model=model)
        )

    def checkout(self) -> dict[str, Any]:
        return {
            **GOOD,
            "intent": "checkout_request",
            "commercial_action": "send_checkout_link",
            "selected_offer_id": self.ids["av-essencial"],
            "reply_text": "Segue o link do plano.",
        }


DETAIL = {
    **GOOD,
    "intent": "plan_inquiry",
    "commercial_action": "show_av_plan_detail",
    "selected_plan_key": "av-essencial",
    "reply_text": "O Essencial é uma opção. Quer que eu envie o link?",
}


@pytest.fixture
def s(env: Env, db: Database) -> Setup:
    return Setup(env, db)


def ask(
    client: TestClient,
    session: str,
    message: str,
    *,
    request_id: str | None = None,
    ack: str | None = None,
    site: str = "fm",
    origin: str = ORIGIN,
) -> dict[str, Any]:
    body = {
        "site": site,
        "session_id": session,
        "message": message,
        "request_id": request_id or str(uuid.uuid4()),
        "ack_reply_id": ack,
    }
    res = client.post("/v1/web/chat", json=body, headers={"Origin": origin})
    assert res.status_code == 200, res.text
    data = res.json()
    assert isinstance(data, dict)
    return data


@pytest.mark.parametrize("catalogue_matches", [True, False])
@pytest.mark.parametrize(
    "question",
    ["Gostaria de saber o preço mensal do plano essencial", "Qual o valor do essencial"],
)
def test_legacy_current_plan_price_overrides_stale_nfcore(
    s: Setup, catalogue_matches: bool, question: str
) -> None:
    cfg = s.cfg(institutional_cognition_v2_enabled=False)
    model = SimulatedAiModel(forced=AiReply("Resposta que não deve ser utilizada."))
    s.incoming("Quais os valores do NFCore?")
    assert s.process(model, cfg) == "replied"
    first = s.replies()[-1]
    assert "NFCore" in first[1] and "R$ 100,00" in first[1]
    s.env.sql("UPDATE messages SET status='read' WHERE id=%s", (first[0],))
    s.incoming("Boa noite")
    assert s.process(model, cfg) == "replied"
    if not catalogue_matches:
        s.env.sql(
            "UPDATE offers SET price_cents=price_cents+1 WHERE id=%s",
            (s.ids["av-essencial"],),
        )
    s.incoming(question)
    assert s.process(model, cfg) == "replied"
    answer = s.replies()[-1][1]
    assert "AtendeVendeIA" in answer
    assert "NFCore" not in answer and "https://" not in answer
    assert ("R$" in answer) is catalogue_matches
    assert "?" not in answer and s.projection() == {}
    assert not model.calls
    assert s.env.sql(
        "SELECT detail->>'provider_calls',detail->>'source' FROM audit_log "
        "WHERE tenant_id=%s AND action='fm.commercial.catalog_price'",
        (s.tid,),
    ) == [("0", "catalogue")]


def test_whatsapp_iron_network_address_and_same_thread_budget_correction(s: Setup) -> None:
    # 20/12/2026: the AI answers both turns; the backend still prints prices.
    iron = {**GOOD, "products_in_focus": ["Iron Fit Core"], "capability_ids": []}
    network = {**iron, "reply_text": "Para três unidades, a equipe da FM faz uma avaliação."}
    single = {
        **iron,
        "intent": "plan_inquiry",
        "commercial_action": "list_iron_plans",
        "reply_text": "Para 280 alunos numa unidade, o indicado é o Growth. Mensal ou anual?",
    }
    model = Server(ok(network), ok(single)).model(retries=0)
    s.incoming("Tenho uma academia com 280 alunos em três endereços físicos. Qual plano serve?")
    assert s.process(model) == "replied"
    first = s.replies()[-1]
    assert "avaliação" in first[1] and "Growth" not in first[1] and "https://" not in first[1]
    s.env.sql("UPDATE messages SET status='read' WHERE id=%s", (first[0],))

    s.incoming(
        "Corrigindo: das três academias, só uma faz parte deste orçamento. "
        "Essa unidade tem 280 alunos. Qual plano serve?"
    )
    assert s.process(model) == "replied"
    second = s.replies()[-1]
    assert second[0] != first[0]
    assert "Growth" in second[1] and "R$" in second[1] and "https://" not in second[1]
    assert "280 alunos" in second[1]  # the customer's own number is not a quota
    assert s.projection()["pending_action"] == "awaiting_plan_choice"


def test_worker_routes_institutional_wa_before_legacy_and_persists_atomic_turn(s: Setup) -> None:
    server = Server(ok({**GOOD, "customer_name_detected": "Camila"}))
    provider_id = uuid.uuid4().hex
    s.incoming("Meu nome é Camila, vc atende?")
    s.incoming("Quero conhecer o AtendeVendeIA", provider_id)
    assert s.incoming("Quero conhecer o AtendeVendeIA", provider_id)["duplicates"] == 1
    # Use the real worker entry point, with the same tenant-bound transaction.
    run_ai_replies(s.db, server.model(), pilot_settings=s.cfg(), box=s.env.box)
    rows = s.replies()
    assert (
        len(rows) == 1
        and rows[0][2] == "queued"
        and rows[0][1] == f"{FIRST_CONTACT_INTRO} {GOOD['reply_text']}"
    )
    assert server.projected()["current_inbound"][0] == "Meu nome é Camila, vc atende?"
    assert server.projected()["history"] == []
    assert s.projection()["response_message_id"] == str(rows[0][0])
    assert s.env.sql("SELECT name FROM contacts WHERE id=%s", (s.contact,)) == [("Camila",)]
    assert s.env.sql(
        "SELECT count(*) FROM messages WHERE conversation_id=%s AND direction='in' "
        "AND handled AND fm_response_id=%s",
        (s.conv, rows[0][0]),
    ) == [(2,)]
    assert s.used() == {"calls": 1, "failures": 0, "tokens_in": 11, "tokens_out": 12}
    assert s.process(server.model()) == "ignored" and len(server.requests) == 1
    assert s.env.sql(
        "SELECT count(*) FROM audit_log WHERE tenant_id=%s AND action='fm.cognition.turn'",
        (s.tid,),
    ) == [(1,)]


@pytest.mark.parametrize(
    "status,receipt,expected_name",
    [
        ("queued", False, ""),
        ("sent", True, ""),
        ("delivered", False, ""),
        ("delivered", True, "Dani Silva"),
        ("read", True, "Dani Silva"),
    ],
)
@pytest.mark.parametrize("standalone", [True, False])
def test_wa_name_after_opening_requires_provider_delivery(
    s: Setup, status: str, receipt: bool, expected_name: str, standalone: bool
) -> None:
    answer = {**GOOD, "reply_text": "O AtendeVendeIA pode apoiar seu atendimento."}
    named = {**GOOD, "customer_name_detected": "Dani Silva"}
    server = Server(ok(answer), ok(named))
    s.incoming("Oi" if standalone else "Como funciona o AtendeVendeIA?")
    assert s.process(server.model()) == "replied"
    first = s.replies()[0]
    assert "como posso te chamar?" in first[1].lower()
    assert s.projection()["name_asked"] is True
    assert s.projection()["response_sha256"] == hashlib.sha256(first[1].encode()).hexdigest()
    s.env.sql(
        "UPDATE messages SET status=%s,provider_message_id=%s WHERE id=%s",
        (status, uuid.uuid4().hex if receipt else None, first[0]),
    )
    s.incoming("Dani Silva")
    assert s.process(server.model()) == "replied"
    assert s.env.sql("SELECT name FROM contacts WHERE id=%s", (s.contact,)) == [(expected_name,)]


@pytest.mark.parametrize(
    "status,receipt,allowed",
    [
        ("queued", False, False),
        ("sent", True, False),
        ("failed", False, False),
        ("uncertain", False, False),
        ("delivered", False, False),
        ("delivered", True, True),
        ("read", True, True),
    ],
)
def test_wa_implicit_checkout_requires_provider_delivery(
    s: Setup,
    status: str,
    receipt: bool,
    allowed: bool,
) -> None:
    server = Server(ok(DETAIL), ok(s.checkout()), ok())
    s.incoming("Quero conhecer os detalhes do plano Essencial")
    outcome = s.process(server.model())
    assert outcome == "replied", (
        outcome,
        len(server.requests),
        s.replies(),
        s.used(),
        s.env.sql(
            "SELECT status,last_inbound_at,now(),manual_pause_until FROM conversations WHERE id=%s",
            (s.conv,),
        ),
        s.env.sql("SELECT handled,status FROM messages WHERE conversation_id=%s", (s.conv,)),
        s.env.sql(
            "SELECT action,detail FROM audit_log WHERE tenant_id=%s AND action LIKE 'fm.%%'",
            (s.tid,),
        ),
    )
    first = s.replies()[0]
    assert "R$" in first[1] and "https://" not in first[1]
    s.env.sql(
        "UPDATE messages SET status=%s,provider_message_id=%s WHERE id=%s",
        (status, uuid.uuid4().hex if receipt else None, first[0]),
    )
    s.incoming("Sim")
    assert s.process(server.model()) == "replied"
    assert ("https://pay.cakto.com.br/test-av-essencial" in s.replies()[-1][1]) is allowed
    ctx = server.projected(1)
    assert (ctx["last_delivered_assistant"] is not None) is allowed
    assert (ctx["memory"].get("pending_action") == "awaiting_checkout_confirmation") is allowed
    assert len(server.requests) == (2 if allowed else 3)
    assert s.used()["tokens_in"] == (22 if allowed else 33)


def test_memory_binding_rejects_same_text_different_message(s: Setup) -> None:
    server = Server(ok(DETAIL), ok(s.checkout()), ok())
    s.incoming("Quero conhecer os detalhes do plano Essencial")
    outcome = s.process(server.model())
    assert outcome == "replied", (
        outcome,
        len(server.requests),
        s.replies(),
        s.used(),
        s.env.sql(
            "SELECT status,last_inbound_at,now(),manual_pause_until FROM conversations WHERE id=%s",
            (s.conv,),
        ),
        s.env.sql("SELECT handled,status FROM messages WHERE conversation_id=%s", (s.conv,)),
        s.env.sql(
            "SELECT action,detail FROM audit_log WHERE tenant_id=%s AND action LIKE 'fm.%%'",
            (s.tid,),
        ),
    )
    first = s.replies()[0]
    s.env.sql(
        "UPDATE messages SET status='delivered',provider_message_id=%s WHERE id=%s",
        (uuid.uuid4().hex, first[0]),
    )
    s.env.sql(
        "INSERT INTO messages(tenant_id,conversation_id,direction,author,body,"
        "status,provider_message_id) "
        "VALUES(%s,%s,'out','bot',%s,'delivered',%s)",
        (s.tid, s.conv, first[1], uuid.uuid4().hex),
    )
    s.incoming("Sim")
    assert s.process(server.model()) == "replied"
    # The duplicate does not restore the stored memory. Since 20/12/2026 the
    # customer accepting an offer they actually received is the AI's reading.
    assert server.projected(1)["memory"] == {}
    assert server.projected(1)["last_delivered_assistant"] is not None


def test_raw_nfcore_faq_is_backend_only(s: Setup) -> None:
    proposal = {
        **GOOD,
        "products_in_focus": ["NFCore"],
        "capability_ids": [],
        "commercial_action": "show_info_only_pricing",
        "reply_text": "Posso apresentar os valores cadastrados.",
    }
    server = Server(ok(proposal))
    s.incoming("Quais os valores do NFCore?")
    assert s.process(server.model()) == "replied"
    assert "R$ 100,00" in s.replies()[-1][1]
    assert "R$ 100,00" not in str(server.projected())


def test_fallback_counts_failed_attempts_and_never_transfers(s: Setup) -> None:
    server = Server(ok({**GOOD, "reply_text": "https://evil.example"}), ok("invalid"))
    s.incoming("Como funciona?")
    assert s.process(server.model()) == "replied"
    assert "evil" not in s.replies()[-1][1]
    assert s.env.sql("SELECT status FROM conversations WHERE id=%s", (s.conv,)) == [("bot",)]
    assert s.used() == {"calls": 0, "failures": 1, "tokens_in": 22, "tokens_out": 24}
    assert s.projection()["pending_action"] is None


@pytest.mark.parametrize(
    "message",
    ["Quero falar com um atendente", "Sim atendimento humano", "Sim, atendimento humano!"],
)
def test_explicit_human_is_independent_of_model(s: Setup, message: str) -> None:
    model = SimulatedAiModel()
    s.incoming(message)
    assert s.process(model) == "handoffs"
    assert not model.calls and s.used()["calls"] == 0
    assert s.env.sql("SELECT status,handoff_reason FROM conversations WHERE id=%s", (s.conv,)) == [
        ("human", "pediu_atendente")
    ]
    assert len(s.replies()) == 1
    s.incoming("Ainda posso ver os planos?")
    assert s.process(model) == "ignored"
    assert not model.calls and len(s.replies()) == 1


def test_later_refusal_does_not_transfer(s: Setup) -> None:
    server = Server(ok())
    s.incoming("Quero falar com um atendente")
    s.incoming("Não quero falar com atendente")
    assert s.process(server.model()) == "replied"
    assert len(server.requests) == 1


@pytest.mark.parametrize(
    "gate", ["disabled", "paused", "disconnected", "ambiguous", "private", "optout", "inactive"]
)
def test_gates_before_model(s: Setup, gate: str) -> None:
    server = Server(ok())
    cfg = s.cfg()
    if gate == "disabled":
        s.env.sql("UPDATE tenant_settings SET ai_enabled=false WHERE tenant_id=%s", (s.tid,))
    elif gate == "paused":
        cfg = s.cfg(evolution_outbound_paused=True)
    elif gate == "disconnected":
        s.env.sql("UPDATE connections SET status='disconnected' WHERE tenant_id=%s", (s.tid,))
    elif gate == "ambiguous":
        s.env.sql(
            "INSERT INTO connections(tenant_id,provider,public_id,config_encrypted,status) "
            "VALUES(%s,'whatsapp_cloud',%s,%s,'connected')",
            (s.tid, uuid.uuid4().hex, b"synthetic"),
        )
    elif gate == "private":
        s.env.sql("UPDATE conversations SET personal_contact=true WHERE id=%s", (s.conv,))
    elif gate == "inactive":
        s.env.sql("UPDATE tenant_plans SET status='suspended' WHERE tenant_id=%s", (s.tid,))
    s.incoming("SAIR" if gate == "optout" else "Como funciona?")
    assert s.process(server.model(), cfg) in ("ignored", "handoffs")
    assert not server.requests and s.used()["calls"] == 0
    assert not any(row[1] != OPT_OUT_REPLY for row in s.replies())


def test_monthly_quota_no_model(s: Setup) -> None:
    with s.db.tx(tenant_id=s.tenant) as conn:
        limit = usage.monthly_limit(conn, s.tenant)
        assert limit is not None
    s.env.sql(
        "INSERT INTO ai_usage(tenant_id,day,calls,failures,tokens_in,tokens_out) "
        "VALUES(%s,current_date,%s,0,0,0)",
        (s.tid, limit),
    )
    s.incoming("Como funciona?")
    server = Server(ok())
    assert s.process(server.model()) == "handoffs"
    assert not server.requests
    assert s.env.sql("SELECT handoff_reason FROM conversations WHERE id=%s", (s.conv,)) == [
        ("limite_do_plano",)
    ]


def test_transaction_failure_rolls_back_claim_outbox_memory_and_usage(
    s: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(ok(), ok())
    s.incoming("Como funciona?")

    def fail(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(fm_operational, "audit", fail)
    with pytest.raises(RuntimeError, match="synthetic audit failure"):
        s.process(server.model())
    assert s.replies() == [] and s.projection() == {} and s.used()["calls"] == 0
    assert s.env.sql(
        "SELECT handled,fm_response_id FROM messages WHERE conversation_id=%s", (s.conv,)
    ) == [(False, None)]
    monkeypatch.setattr(fm_operational, "audit", audit)
    assert s.process(server.model()) == "replied" and len(s.replies()) == 1


def test_web_uses_same_v2_and_explicit_session_receipt(s: Setup) -> None:
    server = Server(ok(DETAIL), ok(s.checkout()))
    session = str(uuid.uuid4())
    with s.client(server.model()) as c:
        first = ask(c, session, "Quero conhecer os detalhes do plano Essencial")
        assert "R$" in first["reply"] and first["reply_id"]
        second = ask(c, session, "Sim", ack=first["reply_id"])
    assert "https://pay.cakto.com.br/test-av-essencial" in second["reply"]
    assert server.projected(1)["memory"]["pending_action"] == "awaiting_checkout_confirmation"
    assert s.env.sql(
        "SELECT status,provider_message_id FROM messages WHERE id=%s", (first["reply_id"],)
    ) == [("delivered", "web-ack:" + first["reply_id"])]


@pytest.mark.parametrize("ack_kind", ["missing", "foreign", "stale"])
def test_web_ack_cannot_be_invented_or_reused(s: Setup, ack_kind: str) -> None:
    server = Server(ok(DETAIL), ok(DETAIL), ok(s.checkout()), ok())
    session = str(uuid.uuid4())
    with s.client(server.model()) as c:
        other = ask(c, str(uuid.uuid4()), "Quero conhecer os detalhes do plano Essencial")
        first = ask(c, session, "Quero conhecer os detalhes do plano Essencial")
        ack = None if ack_kind == "missing" else other["reply_id"]
        if ack_kind == "stale":
            s.env.sql(
                "INSERT INTO messages(tenant_id,conversation_id,direction,author,body,status) "
                "SELECT tenant_id,conversation_id,'out','human','Outra resposta','sent' "
                "FROM messages WHERE id=%s",
                (first["reply_id"],),
            )
            ack = first["reply_id"]
        response = ask(c, session, "Sim", ack=ack)
    assert "https://" not in response["reply"]
    assert server.projected(2)["memory"] == {}
    assert len(server.requests) == 4


def test_web_idempotency_and_no_stale_reply_after_optout(s: Setup) -> None:
    server = Server(ok(), ok())
    session, rid = str(uuid.uuid4()), str(uuid.uuid4())
    with s.client(server.model()) as c:
        first = ask(c, session, "Como funciona?", request_id=rid)
        repeat = ask(c, session, "Como funciona?", request_id=rid)
        assert first == repeat and len(server.requests) == 1
        conflict = c.post(
            "/v1/web/chat",
            json={"site": "fm", "session_id": session, "message": "Outra coisa", "request_id": rid},
            headers={"Origin": ORIGIN},
        )
        assert conflict.status_code == 409
        assert ask(c, session, "SAIR")["reply"] == OPT_OUT_REPLY
        assert ask(c, session, "Sim", ack=first["reply_id"])["reply"] == ""
        assert ask(c, session, "Como funciona?", request_id=rid)["reply"] == ""
    assert len(server.requests) == 1 and s.used()["calls"] == 1


def test_web_rejects_untrusted_origin_and_weak_session(s: Setup) -> None:
    server = Server(ok())
    with s.client(server.model()) as c:
        for session, origin, status in (
            (str(uuid.uuid4()), "https://evil.example", 403),
            ("guessable-session", ORIGIN, 400),
        ):
            r = c.post(
                "/v1/web/chat",
                json={"site": "fm", "session_id": session, "message": "Oi"},
                headers={"Origin": origin},
            )
            assert r.status_code == status
    assert not server.requests


def test_noncanonical_slug_and_other_tenant_never_get_v2(s: Setup) -> None:
    other = s.env.tenant("Other", unique_email("other"), plan="av-essencial")
    other_id = uuid.UUID(other)
    assert not institutional_scope(s.cfg(), other_id, "whatsapp")
    assert not institutional_scope(s.cfg(), s.tenant, "messenger")
    assert not institutional_scope(
        s.cfg(institutional_cognition_v2_enabled=False), s.tenant, "whatsapp"
    )
    assert not institutional_scope(s.cfg(web_chat_tenants=f"fm:{other}"), s.tenant, "web")
    assert not institutional_scope(
        s.cfg(web_chat_tenants=f"fm:{s.tid},other:{s.tid}"), s.tenant, "web"
    )
    model = SimulatedAiModel(forced=AiReply("Resposta legado."))
    s.env.sql(
        "INSERT INTO tenant_settings(tenant_id,ai_enabled) VALUES(%s,true) "
        "ON CONFLICT(tenant_id) DO UPDATE SET ai_enabled=true",
        (other,),
    )
    s.env.sql(
        "INSERT INTO offers(tenant_id,name,price_cents,payment_url) "
        "VALUES(%s,'Plano Comum',1000,'https://example.test/plano')",
        (other,),
    )
    with s.client(model, s.cfg(web_chat_tenants=f"fm:{s.tid},other:{other}")) as c:
        result = ask(c, "legacy-session", "Como funciona?", site="other")
    assert result == {"reply": "Resposta legado.", "handoff": False}
    assert len(model.calls) == 1


def test_rls_and_scoped_response_fk(s: Setup) -> None:
    server = Server(ok())
    s.incoming("Como funciona?")
    assert s.process(server.model()) == "replied"
    response = s.replies()[0][0]
    other = uuid.UUID(s.env.tenant("Other", unique_email("rls"), plan="av-essencial"))
    with s.db.tx(tenant_id=other) as conn:
        assert conn.execute("SELECT id FROM messages WHERE id=%s", (response,)).fetchone() is None
        assert (
            conn.execute("UPDATE messages SET status='failed' WHERE id=%s", (response,)).rowcount
            == 0
        )
        _, conv = upsert_conversation(conn, other, "5511999999999", "")
        row = conn.execute(
            "INSERT INTO messages(tenant_id,conversation_id,direction,author,body) "
            "VALUES(%s,%s,'in','customer','test') RETURNING id",
            (other, conv),
        ).fetchone()
        assert row is not None
        with pytest.raises(IntegrityError), conn.transaction():
            conn.execute("UPDATE messages SET fm_response_id=%s WHERE id=%s", (response, row["id"]))


def test_manual_takeover_clears_v2_memory(s: Setup) -> None:
    server = Server(ok(DETAIL))
    s.incoming("Quero conhecer os detalhes do plano Essencial")
    assert s.process(server.model()) == "replied" and s.projection()["pending_action"]
    with s.db.tx(tenant_id=s.tenant) as conn:
        discard_automation(conn, s.tenant, s.conv)
    assert s.projection() == {}
    assert s.replies()[0][2] == "failed"


class SyntheticEvolutionSender(SimulatedSender):
    evolution_enabled = True


@pytest.mark.parametrize("scenario", ["current", "newer_inbound", "manual", "disabled", "revoked"])
def test_fm_outbox_fences_obsolete_replies(s: Setup, scenario: str) -> None:
    server = Server(ok(DETAIL), ok(s.checkout())) if scenario == "revoked" else Server(ok())
    s.incoming(
        "Quero conhecer os detalhes do plano Essencial"
        if scenario == "revoked"
        else "Como funciona?"
    )
    assert s.process(server.model()) == "replied"
    if scenario == "revoked":
        first = s.replies()[0][0]
        s.env.sql(
            "UPDATE messages SET status='delivered',provider_message_id=%s WHERE id=%s",
            (uuid.uuid4().hex, first),
        )
        s.incoming("Sim")
        assert s.process(server.model()) == "replied"
        assert "https://pay.cakto.com.br" in s.replies()[-1][1]
        s.env.sql("UPDATE offers SET active=false WHERE id=%s", (s.ids["av-essencial"],))
    response = s.replies()[-1][0]
    if scenario == "newer_inbound":
        s.incoming("Tenho outra pergunta")
    elif scenario == "manual":
        s.env.sql("UPDATE conversations SET status='human' WHERE id=%s", (s.conv,))
    elif scenario == "disabled":
        s.env.sql("UPDATE tenant_settings SET ai_enabled=false WHERE tenant_id=%s", (s.tid,))
    s.env.sql(
        "UPDATE connections SET config_encrypted=%s WHERE tenant_id=%s AND provider='evolution'",
        (
            s.env.box.encrypt(
                {"instance_name": "synthetic"}, tenant_id=s.tid, provider="evolution"
            ),
            s.tid,
        ),
    )
    with s.db.tx(tenant_id=s.tenant) as conn:
        row = conn.execute(
            "UPDATE messages SET status='sending' WHERE id=%s RETURNING *", (response,)
        ).fetchone()
        assert row is not None
    sender = SyntheticEvolutionSender()
    sent = _send_one(s.db, s.env.box, {"whatsapp": sender}, row, datetime.now(UTC))
    assert sent == (scenario == "current")
    assert len(sender.texts) == int(scenario == "current")
    assert s.env.sql("SELECT status FROM messages WHERE id=%s", (response,)) == [
        ("sent" if scenario == "current" else "failed",)
    ]


def test_web_concurrent_same_request_is_single_turn(s: Setup) -> None:
    server = Server(ok())
    session, rid = str(uuid.uuid4()), str(uuid.uuid4())
    with s.client(server.model()) as c, ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(ask, c, session, "Como funciona?", request_id=rid) for _ in range(2)]
        first, second = [f.result(timeout=30) for f in futures]
    assert first == second and first["reply_id"]
    assert len(server.requests) == 1 and s.used()["calls"] == 1


def test_r2_late_web_receipt_does_not_restore_consent(s: Setup) -> None:
    server = Server(ok(DETAIL), ok(s.checkout()), ok())
    session = str(uuid.uuid4())
    with s.client(server.model()) as c:
        first = ask(c, session, "Quero conhecer os detalhes do plano Essencial")
        # Simulate a prior inbound committed before its receipt arrived.
        s.env.sql(
            "INSERT INTO messages(tenant_id,conversation_id,direction,author,body,status,"
            "handled,created_at) "
            "SELECT tenant_id,conversation_id,'in','customer','Qual a diferença?',"
            "'received',false,clock_timestamp() FROM messages WHERE id=%s",
            (first["reply_id"],),
        )
        reply = ask(c, session, "Sim", ack=first["reply_id"])
    # A late receipt restores no stored memory; the AI reads the batch itself.
    assert reply["reply"]
    assert server.projected(1)["memory"] == {}
    assert s.env.sql(
        "SELECT status,provider_message_id FROM messages WHERE id=%s", (first["reply_id"],)
    ) == [("delivered", "web-ack:" + first["reply_id"])]


def test_r2_web_handoff_receipt_retry_and_no_automation(s: Setup) -> None:
    model = SimulatedAiModel()
    session, request_id = str(uuid.uuid4()), str(uuid.uuid4())
    with s.client(model) as c:
        first = ask(c, session, "Quero falar com um atendente", request_id=request_id)
        assert first["handoff"] and first["reply"] and first["reply_id"]
        assert ask(c, session, "Quero falar com um atendente", request_id=request_id) == first
        later = ask(c, session, "Obrigado", ack=first["reply_id"])
        assert later == {"reply": "", "handoff": True}
    assert not model.calls
    assert s.env.sql(
        "SELECT status,provider_message_id FROM messages WHERE id=%s", (first["reply_id"],)
    ) == [("delivered", "web-ack:" + first["reply_id"])]


@pytest.mark.parametrize("channel", ["messenger", "instagram", ""])
def test_r2_invalid_transport_scope(s: Setup, channel: str) -> None:
    with s.db.tx(tenant_id=s.tenant) as conn:
        assert not fm_operational._transport_ready(
            conn, s.cfg(), s.tenant, channel, {"channel": channel}, datetime.now(UTC)
        )


def test_r2_missing_evolution_url_never_invokes_model(s: Setup) -> None:
    server = Server(ok())
    s.incoming("Como funciona?")
    assert s.process(server.model(), s.cfg(evolution_api_base_url="")) == "ignored"
    assert not server.requests and not s.replies()
    assert s.env.sql(
        "SELECT handled FROM messages WHERE conversation_id=%s AND direction='in'", (s.conv,)
    ) == [(False,)]


def test_r2_v2_recovery_requires_delivery_and_exact_offer(
    s: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(ok(s.checkout()))
    s.incoming("Quero contratar Essencial, pode mandar o link")
    assert s.process(server.model()) == "replied"
    message_id, body, _ = s.replies()[0]
    assert "https://pay.cakto.com.br/test-av-essencial" in body
    calls: list[Any] = []

    def capture(*args: Any, **kwargs: Any) -> tuple[None, bool]:
        calls.append(args)
        return None, False

    monkeypatch.setattr(checkout_link, "open_opportunity", capture)
    s.env.sql(
        "UPDATE messages SET status='sent',provider_message_id=%s WHERE id=%s",
        (uuid.uuid4().hex, message_id),
    )
    with s.db.tx(tenant_id=s.tenant) as conn:
        assert not checkout_link.record_confirmed_checkout_link(conn, s.tenant, message_id)
    assert not calls
    s.env.sql("UPDATE messages SET status='delivered' WHERE id=%s", (message_id,))
    with s.db.tx(tenant_id=s.tenant) as conn:
        checkout_link.record_confirmed_checkout_link(conn, s.tenant, message_id)
    assert len(calls) == 1
    s.env.sql(
        "UPDATE offers SET price_cents=price_cents+1 WHERE tenant_id=%s AND id=%s",
        (s.tid, s.ids["av-essencial"]),
    )
    with s.db.tx(tenant_id=s.tenant) as conn:
        checkout_link.record_confirmed_checkout_link(conn, s.tenant, message_id)
    assert len(calls) == 1


def test_explicit_web_v2_requires_activation_and_correlates_response(s: Setup) -> None:
    server = Server(ok())
    body = {
        "site": "fm",
        "session_id": str(uuid.uuid4()),
        "request_id": str(uuid.uuid4()),
        "message": "Como funciona?",
    }
    with s.client(server.model(), s.cfg(institutional_cognition_v2_enabled=False)) as c:
        rejected = c.post("/v1/web/chat/v2", json=body, headers={"Origin": ORIGIN})
        assert rejected.status_code == 409
        assert not server.requests
    with s.client(server.model()) as c:
        response = c.post("/v1/web/chat/v2", json=body, headers={"Origin": ORIGIN})
        assert response.status_code == 200, response.text
        assert response.headers["access-control-allow-origin"] == ORIGIN
        assert response.json()["protocol"] == "fm-web-v2"
        assert response.json()["request_id"] == body["request_id"]
        assert response.json()["reply_id"]


def test_v2_is_default_on_fm_whatsapp_only_with_server_kill_switch() -> None:
    tenant = uuid.uuid4()
    base = Settings()
    assert base.institutional_cognition_v2_whatsapp is True
    assert base.institutional_cognition_v2_enabled is False
    cfg = base.model_copy(update={"pilot_greeting_tenant_id": str(tenant)})
    assert institutional_scope(cfg, tenant, "whatsapp")
    assert not institutional_scope(cfg, uuid.uuid4(), "whatsapp")
    assert not institutional_scope(cfg, tenant, "web")
    assert institutional_tenant(cfg) is None  # web/worker exclusion stays explicit
    off = cfg.model_copy(update={"institutional_cognition_v2_whatsapp": False})
    assert not institutional_scope(off, tenant, "whatsapp")
    assert not institutional_scope(base, tenant, "whatsapp")  # no canonical tenant


@pytest.mark.parametrize(
    "question",
    [
        "Vocês fazem atendimento no WhatsApp e quanto custa pra começar?",
        "Tenho uma clínica de estética. Qual solução vocês oferecem e quanto custa?",
    ],
)
def test_mixed_commercial_question_reaches_governed_model(s: Setup, question: str) -> None:
    server = Server(ok())
    s.incoming(question)
    assert s.process(server.model()) == "replied"
    assert len(server.requests) == 1
    assert s.env.sql(
        "SELECT detail->>'source' FROM audit_log WHERE tenant_id=%s AND action='fm.cognition.turn'",
        (s.tid,),
    ) == [("cognition",)]


def test_whatsapp_farewell_loop_and_reopening(s: Setup) -> None:
    server = Server(ok(GOOD))
    for text in ("Até mais, Camila!", "Até mais, Camila!", "Até mais! 👋", "Tchau!"):
        s.incoming(text)
        assert s.process(server.model()) == "ignored"
    assert not server.requests
    assert not s.replies()
    assert s.env.sql(
        "SELECT count(*) FROM messages WHERE conversation_id=%s AND direction='in' AND handled",
        (s.conv,),
    ) == [(4,)]
    s.incoming("Quero conhecer o AtendeVendeIA")
    s.incoming("Até mais!")
    s.process(server.model())
    assert len(server.requests) == len(s.replies()) == 1
    assert server.projected()["current_inbound"] == ["Quero conhecer o AtendeVendeIA"]


@pytest.mark.parametrize(
    "text",
    [
        "Até mais, quanto custa?",
        "Até mais! Quero falar com um atendente",
        "Até mais, Preço",
        "Até mais? 👋",
        "Obrigado",
        "Até mais!\nPreciso da segunda via",
        "Quero cancelar, tchau",
        "Até mais, Camila! Me chama amanhã",
    ],
)
def test_farewell_does_not_swallow_other_intents(text: str) -> None:
    assert not _farewell_only(text)


def test_farewell_legacy_institutional_whatsapp(s: Setup) -> None:
    server = Server()
    s.incoming("Obrigado, até logo! 👋")
    cfg = s.cfg(
        institutional_cognition_v2_enabled=False,
        institutional_cognition_v2_whatsapp=False,
    )
    assert s.process(server.model(), cfg) == "ignored"
    assert not server.requests
    assert not s.replies()


@pytest.mark.parametrize(
    "sequence",
    [
        ("Até mais, camila!", "ATE MAIS, CAMILA 👋"),
        ("Muito obrigado!", "Obrigada! 🙏"),
        ("Olá! Como posso ajudar?", "Oi, em que posso ajudar?"),
        ("Estamos fora do horário de atendimento. Em breve retornaremos.",),
        ("Digite 1 para vendas ou 2 para suporte.", "Digite 1 para vendas\n2 para suporte"),
        ("Agradecemos o contato!", "Estamos à disposição!"),
        (
            "Até mais! Quando precisar, estou por aqui.",
            "Até logo! Estou à disposição!",
            "Até mais! Quando precisar de ajuda com o Iron Fit Core, estarei por aqui.",
        ),
        ("👍", "👍🏽", "🙏😊"),
    ],
)
def test_institutional_whatsapp_breaks_automatic_turns(s: Setup, sequence: tuple[str, ...]) -> None:
    server = Server(ok(GOOD))
    for i in range(4):
        assert s.incoming(sequence[i % len(sequence)])["messages"] == 1
        assert s.process(server.model()) == "ignored"
    assert not server.requests and not s.replies() and not s.used()["calls"]
    assert s.env.sql(
        "SELECT count(*) FROM messages WHERE tenant_id=%s AND conversation_id=%s "
        "AND direction='in' AND handled",
        (s.tid, s.conv),
    ) == [(4,)]
    s.incoming(sequence[0])
    s.incoming("Quero conhecer o AtendeVendeIA")
    s.incoming(sequence[-1])
    assert s.process(server.model()) == "replied"
    assert len(server.requests) == len(s.replies()) == 1
    assert server.projected()["current_inbound"] == ["Quero conhecer o AtendeVendeIA"]


def test_automatic_turns_preserve_handoff_and_opt_out(s: Setup) -> None:
    server = Server()
    s.incoming("Agradecemos o contato!")
    s.incoming("Quero falar com um atendente")
    assert s.process(server.model()) == "handoffs"
    assert s.incoming("Pare")["opt_outs"] == 1
    assert s.replies()[-1][1] == OPT_OUT_REPLY
    assert not server.requests


@pytest.mark.parametrize(
    "text",
    [
        "Oi",
        "Bom dia",
        "Sim",
        "1",
        "👍 Quero assinar",
        "Não, obrigado",
        "Muito obrigado! Quanto custa?",
        "Até mais, suporte",
        "Até mais, PIX",
        "Estamos fora do horário de atendimento, pode ligar amanhã?",
        "Digite 1 para vendas ou 2 para suporte. Preciso de ajuda",
        "Como posso ajudar a configurar o sistema?",
        "Quero falar com uma pessoa",
        "Estamos à disposição para uma reunião amanhã",
        "Quanto custa o plano?",
    ],
)
def test_whatsapp_keeps_real_requests(text: str) -> None:
    assert not _silent_whatsapp_turn(text)


def test_first_round_immediate_offer_with_plans_for_business_question(s: Setup) -> None:
    # Real production case, generalized: the customer describes the business
    # and asks what FM has for it. The governed reply must already carry the
    # active AV plans (backend-composed), delimit uncovered scope honestly and
    # cite NFCore only informatively, never inviting its checkout.
    answer = {
        **GOOD,
        "reply_text": (
            "Para sua fábrica, o AtendeVendeIA atende clientes no WhatsApp, "
            "qualifica orçamentos e acompanha as vendas. Controle de produção "
            "precisa de avaliação. Para a parte fiscal, a FM tem o NFCore. "
            "Quer que eu monte esse fluxo para sua rotina?"
        ),
        "products_in_focus": ["AtendeVendeIA", "NFCore"],
        "commercial_action": "list_av_plans",
    }
    server = Server(ok(answer))
    s.incoming("eu tenho uma fábrica de papel. O que você tem para me ajudar na minha empresa?")
    assert s.process(server.model()) == "replied"
    body = s.replies()[-1][1]
    assert "AtendeVendeIA" in body and "NFCore" in body
    assert "R$" in body  # active plans listed by the backend in round one
    assert "produção" in body and "avaliação" in body
    assert "checkout" not in body.lower() and "assinar" not in body.lower()
    system = server.system()
    assert "não segure a oferta para turnos futuros" in system
    assert "list_av_plans" in system
    assert "nunca convide a fechar, assinar ou enviar" in system


def test_resumed_after_days_uses_customer_name(s: Setup) -> None:
    # Prior delivered reply days ago + known name: the turn must flag the
    # resumption so the cognition greets cordially and uses the name.
    s.env.sql("UPDATE contacts SET name='Sophia' WHERE id=%s", (s.contact,))
    first = Server(ok({**GOOD, "reply_text": "Posso te explicar os planos."}))
    s.incoming("Oi, quero conhecer")
    assert s.process(first.model()) == "replied"
    row = s.replies()[-1]
    # Backdate the whole prior exchange; only the outbound reply gets a
    # provider id (messages_provider_uq is unique per tenant).
    s.env.sql(
        "UPDATE messages SET created_at=now()-interval '5 days' WHERE conversation_id=%s",
        (s.conv,),
    )
    s.env.sql(
        "UPDATE messages SET status='delivered',provider_message_id=%s WHERE id=%s",
        (uuid.uuid4().hex, row[0]),
    )
    assert row[2] == "queued"
    second = Server(
        ok({**GOOD, "reply_text": "Boa tarde, Sophia! Que bom falar com você de novo."})
    )
    s.incoming("oii boa tarde")
    assert s.process(second.model()) == "replied"
    projected = second.projected()
    assert projected["customer_name"] == "Sophia"
    assert projected["first_contact"] is False
    assert projected["resumed_after_days"] is True
    assert "Sophia" in s.replies()[-1][1]
    system = second.system()
    assert "chame o cliente pelo nome" in system
    assert "resumed_after_days" in system


@pytest.mark.parametrize("contact_name", ["Sophia", "صوفيا"])
def test_known_contact_name_offers_on_first_attempt_without_name_unverified(
    s: Setup, contact_name: str
) -> None:
    s.env.sql("UPDATE contacts SET name=%s WHERE id=%s", (contact_name, s.contact))
    answer = {
        **GOOD,
        "customer_name_detected": contact_name,
        "reply_text": (
            f"Olá, {contact_name}! Para sua fábrica de papel, o AtendeVendeIA atende "
            "clientes no WhatsApp, qualifica orçamentos e acompanha as vendas. "
            "Controle de produção precisa de avaliação. Para a parte fiscal, a FM "
            "tem o NFCore. Quer que eu monte esse fluxo para sua rotina?"
        ),
        "products_in_focus": ["AtendeVendeIA", "NFCore"],
        "commercial_action": "list_av_plans",
    }
    server = Server(ok(answer))
    s.incoming("eu tenho uma fábrica de papel. O que você tem para me ajudar na minha empresa?")
    assert s.process(server.model()) == "replied"
    body = s.replies()[-1][1]
    assert contact_name in body
    assert "AtendeVendeIA" in body and "R$" in body
    detail = s.env.sql(
        "SELECT detail FROM audit_log "
        "WHERE tenant_id=%s AND action='fm.cognition.turn' ORDER BY id DESC LIMIT 1",
        (s.tenant,),
    )[0][0]
    assert detail["attempts"] == 1
    assert detail["fallback"] is False
    assert detail["violations"] == []


def test_invented_name_still_blocked_as_name_unverified_in_operational_turn(s: Setup) -> None:
    s.env.sql("UPDATE contacts SET name='Maria' WHERE id=%s", (s.contact,))
    invented = {
        **GOOD,
        "customer_name_detected": "Carlos",
        "reply_text": "Olá, Carlos! Posso te explicar como funciona o AtendeVendeIA.",
    }
    clean = {
        **GOOD,
        "reply_text": "Olá, Maria! Posso te explicar como funciona o AtendeVendeIA.",
    }
    server = Server(ok(invented), ok(clean))
    s.incoming("Quero conhecer o sistema")
    assert s.process(server.model()) == "replied"
    body = s.replies()[-1][1]
    assert "Carlos" not in body and "Maria" in body
    detail = s.env.sql(
        "SELECT detail FROM audit_log "
        "WHERE tenant_id=%s AND action='fm.cognition.turn' ORDER BY id DESC LIMIT 1",
        (s.tenant,),
    )[0][0]
    assert detail["attempts"] == 2
    assert detail["fallback"] is False
    assert detail["violations"] == ["name_unverified"]
