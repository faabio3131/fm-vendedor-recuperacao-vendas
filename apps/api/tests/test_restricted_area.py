from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from fm_seller.db import Database
from fm_seller.security import restricted
from tests.conftest import Env, login, unique_email

PASSWORD = "synthetic-test-passphrase-2026"


def test_scrypt_digest_matches_database_contract() -> None:
    salt = b"0123456789abcdef"
    digest = restricted.derive(PASSWORD, salt)
    assert len(digest) == 32
    assert digest == restricted.derive(PASSWORD, salt)
    assert digest != restricted.derive(PASSWORD + "-wrong", salt)
    assert digest != restricted.derive(PASSWORD, b"fedcba9876543210")


def test_restricted_owner_requires_separate_password_session_and_tenant(
    client: TestClient, env: Env, db: Database
) -> None:
    email = unique_email("owner")
    tid = env.tenant("Área restrita sintética", email, plan="fase-2")
    assert login(client, email).status_code == 200
    uid = env.sql("SELECT id FROM users WHERE email=%s", (email,))[0][0]
    assert client.get("/v1/connections").status_code == 403
    assert client.get("/v1/merchant/account").status_code == 403
    assert client.get("/v1/merchant/payment-readiness").json() == {"verified": False}
    assert client.get("/v1/connections/evolution/qr").status_code == 403
    assert client.get("/v1/captures").status_code == 403
    assert client.post("/v1/auth/restricted/unlock", json={"password": PASSWORD}).status_code == 403
    restricted.provision(db, uuid.UUID(tid), uid, PASSWORD)
    assert (
        client.post(
            "/v1/auth/restricted/unlock", json={"password": "wrong-test-passphrase"}
        ).status_code
        == 403
    )
    assert client.get("/v1/connections").status_code == 403
    response = client.post("/v1/auth/restricted/unlock", json={"password": PASSWORD})
    assert response.status_code == 200 and response.json() == {"expires_in": 300}
    assert "HttpOnly" in response.headers["set-cookie"]
    assert client.get("/v1/connections").status_code == 200
    assert client.get("/v1/merchant/account").status_code == 200
    second = env.tenant("Outro tenant sintético", email, plan="fase-2")
    # Accept the second invitation without carrying access into another tenant.
    grant = client.cookies.get(restricted.COOKIE)
    assert grant
    assert login(client, email).status_code == 200
    client.cookies.set(restricted.COOKIE, grant, path="/v1")
    assert client.get("/v1/connections", headers={"X-Tenant-Id": tid}).status_code == 403
    assert client.get("/v1/connections", headers={"X-Tenant-Id": second}).status_code == 403
    assert (
        client.post(
            "/v1/auth/restricted/unlock", json={"password": PASSWORD}, headers={"X-Tenant-Id": tid}
        ).status_code
        == 200
    )
    env.sql(
        "UPDATE restricted_owner_access SET grant_expires_at=now()-interval '1 second' "
        "WHERE tenant_id=%s AND user_id=%s",
        (tid, uid),
    )
    assert client.get("/v1/connections", headers={"X-Tenant-Id": tid}).status_code == 403


def test_admin_and_agent_never_unlock_and_owner_can_lock(
    client: TestClient, env: Env, db: Database
) -> None:
    email = unique_email("owner")
    tid = env.tenant("Loja protegida", email, plan="fase-2")
    assert login(client, email).status_code == 200
    uid = env.sql("SELECT id FROM users WHERE email=%s", (email,))[0][0]
    restricted.provision(db, uuid.UUID(tid), uid, PASSWORD)
    assert client.post("/v1/auth/restricted/unlock", json={"password": PASSWORD}).status_code == 200
    assert client.post("/v1/auth/restricted/lock").status_code == 200
    assert client.get("/v1/connections").status_code == 403
    for role in ("admin", "agent"):
        member = unique_email(role)
        env.invite(tid, member, role)
        client.post("/v1/auth/logout")
        assert login(client, member).status_code == 200
        assert client.get("/v1/connections").status_code == 403
        assert client.get("/v1/merchant/account").status_code == 403
        assert client.get("/v1/merchant/payment-readiness").json() == {"verified": False}
        assert (
            client.post("/v1/auth/restricted/unlock", json={"password": PASSWORD}).status_code
            == 403
        )
