"""Canal "web": widget de chat embutido em site. Sem cookie; identidade por site+session_id,
IA real (aqui simulada) só com dados do cadastro do tenant, igual aos outros canais."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from fm_seller.ai.model import AiReply, SimulatedAiModel
from fm_seller.api.app import create_app
from fm_seller.config import Settings
from fm_seller.db import Database
from tests.conftest import Env, unique_email

LINK = "https://pay.example.test/plano-site"
SITE = "fm"
ORIGIN = "https://fmtecnologiaia.com.br"
OTHER_ORIGIN = "https://nao-autorizado.example.test"


class WebChatSetup:
    def __init__(self, env: Env, db: Database) -> None:
        self.env, self.db = env, db
        self.tid = env.tenant("FM Site", unique_email("webchat"))
        self.tenant = uuid.UUID(self.tid)
        env.sql(
            "INSERT INTO tenant_settings (tenant_id, ai_enabled, ai_persona) "
            "VALUES (%s, true, 'Consultora')",
            (self.tid,),
        )
        env.sql(
            "INSERT INTO offers (tenant_id, name, description, price_cents, payment_url) "
            "VALUES (%s, 'Plano Site', 'Assinatura mensal', 9700, %s)",
            (self.tid, LINK),
        )

    def settings(self) -> Settings:
        base = self.env.settings()
        return base.model_copy(
            update={
                "web_chat_enabled": True,
                "web_chat_tenants": f"{SITE}:{self.tid}",
                "web_chat_origins": f"{ORIGIN},https://outronfcore.com.br",
            }
        )

    def client(self) -> TestClient:
        app = create_app(self.settings(), db=self.db, box=self.env.box, ai_model=SimulatedAiModel())
        return TestClient(app)


@pytest.fixture
def s(env: Env, db: Database) -> WebChatSetup:
    return WebChatSetup(env, db)


def test_reply_comes_from_registered_offer_not_from_the_model(s: WebChatSetup) -> None:
    with s.client() as c:
        res = c.post(
            "/v1/web/chat",
            json={
                "site": SITE,
                "session_id": "sess-abc-1",
                "message": "Quanto custa o Plano Site?",
            },
            headers={"Origin": ORIGIN},
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["handoff"] is False
    assert "R$ 97,00" in body["reply"]
    assert res.headers["access-control-allow-origin"] == ORIGIN


def test_same_session_continues_the_same_conversation(s: WebChatSetup) -> None:
    with s.client() as c:
        c.post(
            "/v1/web/chat",
            json={"site": SITE, "session_id": "sess-abc-2", "message": "oi"},
            headers={"Origin": ORIGIN},
        )
        c.post(
            "/v1/web/chat",
            json={"site": SITE, "session_id": "sess-abc-2", "message": "quero comprar"},
            headers={"Origin": ORIGIN},
        )
    rows = s.env.sql(
        "SELECT count(DISTINCT conversation_id) FROM messages m "
        "JOIN contact_channels cc ON true "
        "WHERE cc.tenant_id = %s AND cc.channel = 'web' AND cc.external_id = 'sess-abc-2' "
        "AND m.conversation_id IN (SELECT id FROM conversations WHERE tenant_id = %s)",
        (s.tid, s.tid),
    )
    assert rows[0][0] == 1


def test_disallowed_origin_gets_no_cors_header(s: WebChatSetup) -> None:
    with s.client() as c:
        res = c.post(
            "/v1/web/chat",
            json={"site": SITE, "session_id": "sess-abc-3", "message": "oi"},
            headers={"Origin": OTHER_ORIGIN},
        )
    # A chamada ainda é processada no servidor (defesa é o navegador bloqueando a leitura),
    # mas sem o cabeçalho a origem não autorizada não consegue ler a resposta.
    assert "access-control-allow-origin" not in res.headers


def test_unknown_site_is_not_found(s: WebChatSetup) -> None:
    with s.client() as c:
        res = c.post(
            "/v1/web/chat",
            json={"site": "nao-existe", "session_id": "sess-abc-4", "message": "oi"},
            headers={"Origin": ORIGIN},
        )
    assert res.status_code == 404


def test_disabled_by_default(env: Env, db: Database) -> None:
    app = create_app(env.settings(), db=db, box=env.box, ai_model=SimulatedAiModel())
    with TestClient(app) as c:
        res = c.post(
            "/v1/web/chat",
            json={"site": SITE, "session_id": "sess-abc-5", "message": "oi"},
            headers={"Origin": ORIGIN},
        )
    assert res.status_code == 404


def test_rejects_malformed_session_id(s: WebChatSetup) -> None:
    with s.client() as c:
        res = c.post(
            "/v1/web/chat",
            json={"site": SITE, "session_id": "não válido!!", "message": "oi"},
            headers={"Origin": ORIGIN},
        )
    assert res.status_code == 400


def test_preflight_reflects_allowed_origin_only(s: WebChatSetup) -> None:
    with s.client() as c:
        ok = c.options(
            "/v1/web/chat",
            headers={
                "Origin": ORIGIN,
                "Access-Control-Request-Method": "POST",
            },
        )
        blocked = c.options(
            "/v1/web/chat",
            headers={
                "Origin": OTHER_ORIGIN,
                "Access-Control-Request-Method": "POST",
            },
        )
    assert ok.headers.get("access-control-allow-origin") == ORIGIN
    assert "access-control-allow-origin" not in blocked.headers


def test_mixed_fm_web_catalog_lists_prices_and_closes_without_invalid_model(
    s: WebChatSetup,
) -> None:
    for name, cents, slug in (
        ("AtendeVendeIA Essencial", 11100, "essencial"),
        ("AtendeVendeIA Profissional", 22200, "profissional"),
        ("AtendeVendeIA Escala", 33300, "escala"),
        ("Iron Fit Core", 44400, "iron"),
    ):
        s.env.sql(
            "INSERT INTO offers (tenant_id, name, price_cents, payment_url) "
            "VALUES (%s, %s, %s, %s)",
            (s.tid, name, cents, f"https://pay.cakto.com.br/synthetic-{slug}"),
        )
    model = SimulatedAiModel(forced=AiReply("R$ 1,00 https://invalid.example"))
    app = create_app(s.settings(), db=s.db, box=s.env.box, ai_model=model)

    def ask(client: TestClient, message: str) -> dict[str, object]:
        response = client.post(
            "/v1/web/chat",
            json={"site": SITE, "session_id": "fm-catalog-regression", "message": message},
            headers={"Origin": ORIGIN},
        )
        assert response.status_code == 200, response.text
        body: dict[str, object] = response.json()
        assert body["handoff"] is False
        return body

    with TestClient(app) as c:
        listing = str(ask(c, "Quais os planos e preços do AtendeVendeIA?")["reply"])
        assert all(price in listing for price in ("R$ 111,00", "R$ 222,00", "R$ 333,00"))
        assert "Iron Fit" not in listing and "https://" not in listing
        closing = str(
            ask(c, "Quero contratar AtendeVendeIA Essencial. Envie o link de pagamento.")["reply"]
        )
        assert "https://pay.cakto.com.br/synthetic-essencial" in closing
        assert "invalid.example" not in closing
    assert not model.calls
    assert s.env.sql(
        "SELECT status, handoff_reason FROM conversations WHERE tenant_id=%s",
        (s.tid,),
    ) == [("bot", None)]


@pytest.mark.parametrize(
    "provider_flag", ["ai_openai_fallback_enabled", "ai_openai_primary_enabled"]
)
def test_four_official_sites_keep_their_knowledge_and_reserve_scope(
    s: WebChatSetup, provider_flag: str
) -> None:
    sites = {
        "fm": ("FM Tecnologia", ORIGIN),
        "nfcore": ("NFCore", "https://nfcore.com.br"),
        "ironfit": ("Iron Fit Core", "https://ironfitcore.com.br"),
        "kordena": ("Kordena", "https://kordenaia.com.br"),
    }
    mapping = {"fm": s.tid}
    for slug, (name, _) in sites.items():
        if slug != "fm":
            mapping[slug] = s.env.tenant(name, unique_email("site"))
            s.env.sql(
                "INSERT INTO tenant_settings(tenant_id,ai_enabled) VALUES(%s,true) "
                "ON CONFLICT(tenant_id) DO UPDATE SET ai_enabled=true",
                (mapping[slug],),
            )
            s.env.sql(
                "INSERT INTO offers(tenant_id,name,price_cents,payment_url) "
                "VALUES(%s,'Plano local',1000,'https://example.test/plano')",
                (mapping[slug],),
            )
        s.env.sql(
            "INSERT INTO knowledge_items(tenant_id,question,answer) VALUES(%s,%s,%s)",
            (mapping[slug], f"O que é o {name}?", f"Conhecimento exclusivo {name}."),
        )
    cfg = s.settings().model_copy(
        update={
            "web_chat_tenants": ",".join(f"{k}:{v}" for k, v in mapping.items()),
            "web_chat_origins": ",".join(origin for _, origin in sites.values()),
            provider_flag: True,
        }
    )
    model = SimulatedAiModel(forced=AiReply("Resposta sintética."))
    app = create_app(cfg, db=s.db, box=s.env.box, ai_model=model)
    with TestClient(app) as client:
        for slug, (name, origin) in sites.items():
            body = {"site": slug, "session_id": str(uuid.uuid4()), "message": f"O que é o {name}?"}
            result = client.post("/v1/web/chat", json=body, headers={"Origin": origin})
            assert result.status_code == 200, result.text
            assert result.json()["reply"] == f"Conhecimento exclusivo {name}."
        assert not model.calls
        denied = client.post(
            "/v1/web/chat",
            json={"site": "nfcore", "session_id": str(uuid.uuid4()), "message": "Oi"},
            headers={"Origin": ORIGIN},
        )
        assert denied.status_code == 403
        result = client.post(
            "/v1/web/chat",
            json={
                "site": "nfcore",
                "session_id": str(uuid.uuid4()),
                "message": "Como funciona a integração?",
            },
            headers={"Origin": sites["nfcore"][1]},
        )
        assert result.status_code == 200
    assert len(model.calls) == 1 and model.calls[0].fm_managed_web
    assert not model.calls[0].fm_portfolio
