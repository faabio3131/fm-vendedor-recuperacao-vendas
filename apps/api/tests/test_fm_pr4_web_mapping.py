"""A02: actual application startup and PostgreSQL isolation, synthetic data only."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from pydantic import ValidationError

from fm_seller.ai.model import SimulatedAiModel
from fm_seller.channels.web import ingest_web_message
from fm_seller.config import Settings
from fm_seller.ops.fm_pr4_preflight import configuration_findings
from fm_seller.ops.fm_pr4_web_mapping import prepare_mapping
from tests.conftest import unique_email
from tests.test_fm_cognition import Server, ok
from tests.test_fm_operational import ORIGIN, Setup, s

# Reuse the canonical test fixture on its disposable PostgreSQL database.
__all__ = ["s"]


def _settings(base: Settings, **changes: Any) -> Settings:
    return Settings.model_validate({**base.model_dump(), **changes})


def test_mapping_plan_refuses_drift_alias_and_unreviewed_identity() -> None:
    legacy, target, other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    raw = f"fm:{legacy}, iron:{other}"
    cfg = Settings(
        env="test",
        web_chat_enabled=True,
        web_chat_origins=ORIGIN,
        web_chat_tenants=raw,
        pilot_greeting_tenant_id=str(target),
    )
    plan = prepare_mapping(cfg, legacy, target)
    assert plan.forward(raw) == f"fm:{target},iron:{other}"
    assert plan.rollback(plan.after) == raw
    with pytest.raises(ValueError, match="changed since review"):
        plan.forward(raw + ",")
    with pytest.raises(ValueError, match="changed since activation"):
        plan.rollback(raw)
    with pytest.raises(ValueError, match="legacy mapping differs"):
        prepare_mapping(cfg, other, target)
    with pytest.raises(ValueError, match="alias"):
        prepare_mapping(
            cfg.model_copy(update={"web_chat_tenants": f"fm:{legacy},iron:{target}"}),
            legacy,
            target,
        )
    with pytest.raises(ValueError, match="origin"):
        prepare_mapping(
            cfg.model_copy(update={"web_chat_origins": "https://wrong.example.test"}),
            legacy,
            target,
        )
    with pytest.raises(ValidationError, match="reconciled institutional web mapping"):
        _settings(cfg, institutional_cognition_v2_enabled=True)


def test_mapping_and_rollback_preserve_fourteen_legacy_conversations(s: Setup) -> None:
    legacy = uuid.UUID(s.env.tenant("Legacy synthetic", unique_email("fm-legacy")))
    others = {
        slug: s.env.tenant(slug + " synthetic", unique_email("fm-map"))
        for slug in ("iron", "nfcore", "kordena")
    }
    sessions = [str(uuid.uuid4()) for _ in range(14)]
    with s.db.tx(tenant_id=legacy) as conn:
        for session in sessions:
            _, counts = ingest_web_message(
                conn,
                legacy,
                session_id=session,
                text="Synthetic history",
                message_id=uuid.uuid4().hex,
            )
            assert counts["messages"] == 1

    def snapshot() -> list[tuple[Any, ...]]:
        return s.env.sql(
            "SELECT to_jsonb(c),to_jsonb(m),to_jsonb(cv),to_jsonb(ch) FROM conversations cv "
            "JOIN contacts c ON c.id=cv.contact_id AND c.tenant_id=cv.tenant_id "
            "JOIN contact_channels ch ON ch.contact_id=c.id AND ch.tenant_id=c.tenant_id "
            "JOIN messages m ON m.conversation_id=cv.id AND m.tenant_id=cv.tenant_id "
            "WHERE cv.tenant_id=%s AND cv.channel='web' ORDER BY cv.id,m.id",
            (legacy,),
        )

    original_rows = snapshot()
    assert len(original_rows) == 14
    raw = ",".join([f"fm:{legacy}", *(f"{k}:{v}" for k, v in others.items())])
    cfg = _settings(
        s.env.settings(),
        web_chat_enabled=True,
        web_chat_origins=ORIGIN,
        web_chat_tenants=raw,
        pilot_greeting_tenant_id=s.tid,
    )
    assert "institutional_web_mapping_unreconciled" in configuration_findings(cfg, s.tenant)
    plan = prepare_mapping(cfg, legacy, s.tenant)
    prepared = _settings(cfg, web_chat_tenants=plan.forward(cfg.web_chat_tenants))
    assert "institutional_web_mapping_unreconciled" not in configuration_findings(
        prepared, s.tenant
    )
    assert prepared.web_chat_tenant_map == {**others, "fm": s.tid}
    # Real API against real isolated PostgreSQL, with the existing mock Gemini adapter.
    server = Server(ok())
    body = {
        "site": "fm",
        "session_id": sessions[0],
        "request_id": str(uuid.uuid4()),
        "message": "Como funciona?",
    }
    with s.client(server.model(), prepared) as c:
        assert c.post("/v1/web/chat/v2", json=body, headers={"Origin": ORIGIN}).status_code == 409
    assert not server.requests
    active = _settings(prepared, institutional_cognition_v2_enabled=True)
    with s.client(server.model(), active) as c:
        response = c.post("/v1/web/chat/v2", json=body, headers={"Origin": ORIGIN})
        assert response.status_code == 200, response.text
        assert response.json()["protocol"] == "fm-web-v2"
        assert response.json()["request_id"] == body["request_id"]
        assert response.json()["reply_id"]
        for slug in others:
            assert (
                c.post(
                    "/v1/web/chat/v2", json={**body, "site": slug}, headers={"Origin": ORIGIN}
                ).status_code
                == 409
            )
    assert len(server.requests) == 1
    assert snapshot() == original_rows
    # The same opaque session has a different contact in each tenant.
    with s.db.tx(tenant_id=s.tenant) as conn:
        assert conn.execute(
            "SELECT count(*) AS n FROM conversations WHERE tenant_id=%s",
            (legacy,),
        ).fetchone() == {"n": 0}
        row = conn.execute(
            "SELECT count(*) AS n FROM contact_channels WHERE channel='web' AND external_id=%s",
            (sessions[0],),
        ).fetchone()
        assert row == {"n": 1}
    disabled = _settings(active, institutional_cognition_v2_enabled=False)
    restored = _settings(disabled, web_chat_tenants=plan.rollback(disabled.web_chat_tenants))
    assert restored.web_chat_tenants == raw
    assert restored.web_chat_tenant_map == {**others, "fm": str(legacy)}
    legacy_model = SimulatedAiModel()
    with s.client(legacy_model, restored) as c:
        assert c.post("/v1/web/chat/v2", json=body, headers={"Origin": ORIGIN}).status_code == 409
    assert not legacy_model.calls
    assert snapshot() == original_rows
