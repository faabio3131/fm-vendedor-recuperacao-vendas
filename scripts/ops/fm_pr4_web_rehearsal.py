"""Local isolated Web rehearsal. Never use production credentials or a network model."""

import json
import logging
import uuid
from pathlib import Path

import httpx
import psycopg
from fastapi.testclient import TestClient

from fm_seller.ai.gemini import GeminiModel
from fm_seller.api.app import create_app
from fm_seller.config import Settings
from fm_seller.migrate import apply_migrations
from fm_seller.ops.fm_pr4_web_mapping import prepare_mapping
from fm_seller.security.crypto import SecretBox

ADMIN = "postgresql://fm_owner:lab-owner-only@127.0.0.1:5432/restore_test_fm"
APP = "postgresql://fm_app:lab-app-only@127.0.0.1:5432/restore_test_fm"
PATH = "/v1/web/chat/v2"


def main():
    config = json.loads(Path("/lab-config.json").read_text())
    cfg = Settings(
        **config,
        env="test",
        database_url=APP,
        database_admin_url=ADMIN,
        secrets_keys=SecretBox.generate_key_spec("lab"),
        rate_limit_enabled=False,
    )
    legacy = uuid.UUID(cfg.web_chat_tenant_map["fm"])
    target = uuid.UUID(cfg.pilot_greeting_tenant_id)
    mapping = prepare_mapping(cfg, legacy, target)
    origin = next(o for o in cfg.web_chat_allowed_origins if o in (
        "https://fmtecnologiaia.com.br", "https://www.fmtecnologiaia.com.br"
    ))

    def snapshot():
        # Compare all existing rows for the legacy tenant, not just counts.
        # The new correlation field is deliberately ignored for migration comparison.
        with psycopg.connect(ADMIN) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SELECT set_config('app.system','on',true)")
            result = {}
            for table in ("contacts", "contact_channels", "conversations", "messages"):
                # Table names are a fixed local allowlist, not operator input.
                result[table] = conn.execute(
                    f"SELECT (to_jsonb(t)-'fm_response_id')::text FROM {table} t "
                    "WHERE tenant_id=%s ORDER BY 1", (legacy,)
                ).fetchall()
            n = conn.execute(
                "SELECT count(*) FROM conversations WHERE tenant_id=%s AND channel='web'",
                (legacy,),
            ).fetchone()[0]
            return n, result

    with psycopg.connect(ADMIN) as conn:
        assert conn.execute("SELECT current_database()").fetchone() == ("restore_test_fm",)
        assert conn.execute(
            "SELECT count(*) FROM tenants WHERE id IN (%s,%s)", (legacy, target)
        ).fetchone() == (2,)
    before = snapshot()
    assert before[0] > 0
    print("LEGACY_WEB_CONVERSATIONS:", before[0], flush=True)
    applied = apply_migrations(ADMIN)
    assert snapshot() == before
    print("MIGRATIONS_ISOLATED:", len(applied), flush=True)

    with psycopg.connect(APP) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        assert conn.execute(
            "SELECT current_database(), current_user, rolsuper, rolbypassrls "
            "FROM pg_roles WHERE rolname=current_user"
        ).fetchone() == ("restore_test_fm", "fm_app", False, False)
        conn.execute("SELECT set_config('app.tenant_id',%s,true)", (str(target),))
        assert conn.execute(
            "SELECT count(*) FROM conversations WHERE tenant_id=%s", (legacy,)
        ).fetchone() == (0,)
    print("RLS_ISOLATION: PASS", flush=True)

    def settings(base, **changes):
        return Settings.model_validate({**base.model_dump(), **changes})

    prepared = settings(cfg, web_chat_tenants=mapping.forward(cfg.web_chat_tenants))
    assert prepared.web_chat_tenant_map == {**cfg.web_chat_tenant_map, "fm": str(target)}
    active = settings(prepared, institutional_cognition_v2_enabled=True)
    requests = []
    proposal = {
        "reply_text": "Posso explicar como o AtendeVendeIA apoia seu atendimento.",
        "intent": "product_explanation",
        "products_in_focus": ["AtendeVendeIA"],
        "capability_ids": ["av.attendance"],
        "commercial_action": "none",
        "topic_switched": False,
    }

    def mock(request):
        requests.append(True)
        return httpx.Response(200, json={
            "candidates": [{"finishReason": "STOP", "content": {
                "parts": [{"text": json.dumps(proposal)}]
            }}],
            "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 7},
        })

    model = GeminiModel("synthetic-only", transport=httpx.MockTransport(mock), retries=0)
    body = {
        "site": "fm", "session_id": str(uuid.uuid4()),
        "request_id": str(uuid.uuid4()), "message": "Como funciona o AtendeVendeIA?",
    }
    headers = {"Origin": origin}
    with TestClient(create_app(prepared, ai_model=model)) as client:
        assert client.post(PATH, json=body, headers=headers).status_code == 409
    assert not requests
    with TestClient(create_app(active, ai_model=model)) as client:
        response = client.post(PATH, json=body, headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["protocol"] == "fm-web-v2" and data["request_id"] == body["request_id"]
        assert data["reply_id"] and data["reply"] and not data["handoff"]
        assert "https://" not in data["reply"]
        assert len(requests) == 1
        retry = client.post(PATH, json=body, headers=headers)
        assert retry.status_code == 200 and retry.json()["reply_id"] == data["reply_id"]
        assert len(requests) == 1
        for slug in prepared.web_chat_tenant_map:
            if slug != "fm":
                assert client.post(PATH, json={**body, "site": slug}, headers=headers).status_code == 409
    with psycopg.connect(APP) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SELECT set_config('app.tenant_id',%s,true)", (str(target),))
        assert conn.execute(
            "SELECT count(*) FROM contact_channels WHERE tenant_id=%s AND channel='web' "
            "AND external_id=%s", (target, body["session_id"])
        ).fetchone() == (1,)
    assert snapshot() == before
    print("FORWARD_AND_HISTORY: PASS", flush=True)
    disabled = settings(active, institutional_cognition_v2_enabled=False)
    restored = settings(disabled, web_chat_tenants=mapping.rollback(disabled.web_chat_tenants))
    assert restored.web_chat_tenants == cfg.web_chat_tenants
    assert restored.web_chat_tenant_map == cfg.web_chat_tenant_map
    with TestClient(create_app(restored, ai_model=model)) as client:
        assert client.post(PATH, json=body, headers=headers).status_code == 409
    assert len(requests) == 1 and snapshot() == before
    print("ROLLBACK_AND_HISTORY: PASS", flush=True)


if __name__ == "__main__":
    # Never emit database values, provider payloads or exception messages.
    logging.disable(logging.CRITICAL)
    try:
        main()
    except Exception as exc:
        print("WEB_REHEARSAL_FAIL:", type(exc).__name__, flush=True)
        raise SystemExit(1) from None
