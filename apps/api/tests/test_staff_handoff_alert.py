"""Real PostgreSQL handoff with a simulated, non-networking staff sender."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from fm_seller.ai.model import SimulatedAiModel
from fm_seller.ai.seller import run_ai_replies
from fm_seller.channels.inbound import record_inbound
from fm_seller.channels.outbox import _send_one, flush_outbox
from fm_seller.channels.whatsapp import upsert_conversation
from fm_seller.db import Database
from fm_seller.security import restricted
from tests.conftest import Env, login
from tests.test_fm_operational import Setup, SyntheticEvolutionSender


@pytest.fixture
def setup(env: Env, db: Database) -> Setup:
    return Setup(env, db)


def _staff(s: Setup, tenant: uuid.UUID | None = None) -> tuple[str, uuid.UUID]:
    tenant = tenant or s.tenant
    phone = "55119" + str(uuid.uuid4().int % 100000000).zfill(8)
    with s.db.tx(tenant_id=tenant) as conn:
        _, conversation = upsert_conversation(conn, tenant, phone, "")
        conn.execute(
            "UPDATE conversations SET last_inbound_at=%s WHERE id=%s",
            (datetime.now(UTC), conversation),
        )
    return phone, conversation


def _configure(s: Setup, phone: str, conversation: uuid.UUID) -> None:
    s.env.sql(
        "INSERT INTO staff_handoff_settings(tenant_id,conversation_id,recipient_phone_sha256) "
        "VALUES (%s,%s,%s)",
        (s.tenant, conversation, hashlib.sha256(phone.encode("ascii")).hexdigest()),
    )


@pytest.mark.parametrize(
    "scenario", ["authorized", "revoked", "expired", "opted_out", "changed_phone"]
)
def test_staff_whatsapp_alert_outbox(setup: Setup, scenario: str) -> None:
    s = setup
    recipient, conversation = _staff(s)
    _configure(s, recipient, conversation)
    cfg = s.cfg(web_origin="https://app.example.test")
    s.incoming("atendimento humano")
    assert s.process(SimulatedAiModel(), cfg) == "handoffs"
    assert s.process(SimulatedAiModel(), cfg) == "ignored"
    assert s.env.sql("SELECT status,handoff_reason FROM conversations WHERE id=%s", (s.conv,)) == [
        ("human", "pediu_atendente")
    ]
    assert s.env.sql(
        "SELECT count(*) FROM messages WHERE tenant_id=%s AND staff_alert", (s.tenant,)
    ) == [(1,)]
    assert s.env.sql(
        "SELECT count(*) FROM messages WHERE conversation_id=%s AND staff_alert", (s.conv,)
    ) == [(0,)]
    s.env.sql(
        "UPDATE connections SET config_encrypted=%s WHERE tenant_id=%s AND provider='evolution'",
        (
            s.env.box.encrypt(
                {"instance_name": "synthetic"}, tenant_id=s.tid, provider="evolution"
            ),
            s.tid,
        ),
    )
    if scenario == "revoked":
        s.env.sql("DELETE FROM staff_handoff_settings WHERE tenant_id=%s", (s.tenant,))
    if scenario == "changed_phone":
        s.env.sql(
            "UPDATE contacts SET phone=%s WHERE tenant_id=%s AND phone=%s",
            ("5511990000000", s.tenant, recipient),
        )
    if scenario == "opted_out":
        s.env.sql(
            "INSERT INTO suppressions(tenant_id,identity,reason) VALUES(%s,%s,'opt_out')",
            (
                s.tenant,
                recipient,
            ),
        )
    sender = SyntheticEvolutionSender()
    with s.db.tx(tenant_id=s.tenant) as conn:
        row = conn.execute(
            "UPDATE messages SET status='sending' WHERE conversation_id=%s AND staff_alert "
            "RETURNING *",
            (conversation,),
        ).fetchone()
        assert row is not None
    now = datetime.now(UTC)
    if scenario == "expired":
        now += timedelta(hours=25)
    sent = _send_one(
        s.db,
        s.env.box,
        {"whatsapp": sender},
        row,
        now,
    )
    assert sent is (scenario == "authorized")
    if scenario == "authorized":
        assert sender.texts == [
            (
                recipient,
                "Aviso automático: há um atendimento aguardando a equipe. "
                "Abra a fila de conversas: https://app.example.test/inbox",
            )
        ]
    else:
        assert sender.texts == []


@pytest.mark.parametrize("scenario", ["disabled", "own_conversation", "private", "closed_window"])
def test_staff_destination_must_be_separate_authorized_contact(setup: Setup, scenario: str) -> None:
    s = setup
    if scenario in ("private", "closed_window"):
        phone, destination = _staff(s)
        _configure(s, phone, destination)
        if scenario == "private":
            s.env.sql("UPDATE conversations SET personal_contact=true WHERE id=%s", (destination,))
        else:
            s.env.sql(
                "UPDATE conversations SET last_inbound_at=%s WHERE id=%s",
                (datetime.now(UTC) - timedelta(hours=25), destination),
            )
    elif scenario == "own_conversation":
        _configure(s, s.phone, s.conv)
    s.incoming("atendimento humano")
    expected = "ignored" if scenario == "own_conversation" else "handoffs"
    assert s.process(SimulatedAiModel(), s.cfg(web_origin="https://app.example.test")) == expected
    assert s.env.sql(
        "SELECT count(*) FROM messages WHERE tenant_id=%s AND staff_alert", (s.tenant,)
    ) == [(0,)]
    if scenario == "closed_window":
        assert s.env.sql(
            "SELECT detail FROM audit_log WHERE tenant_id=%s "
            "AND action='fm.staff_handoff.not_queued'",
            (s.tenant,),
        ) == [({"reason": "staff_whatsapp_window_closed"},)]


def test_staff_alert_does_not_expand_dedicated_pilot(setup: Setup) -> None:
    s = setup
    recipient, destination = _staff(s)
    _configure(s, recipient, destination)
    s.incoming("atendimento humano")
    assert (
        s.process(
            SimulatedAiModel(),
            s.cfg(web_origin="https://app.example.test"),
        )
        == "handoffs"
    )

    class OnlyPilotSender(SyntheticEvolutionSender):
        pilot_only = True
        pilot_tenant_id = s.tenant
        pilot_phone = s.phone

    sender = OnlyPilotSender()
    flush_outbox(s.db, s.env.box, sender)
    assert s.env.sql(
        "SELECT status FROM messages WHERE tenant_id=%s AND conversation_id=%s AND staff_alert",
        (s.tenant, destination),
    ) == [("queued",)]
    assert all(to != recipient for to, _ in sender.texts)


def test_staff_settings_require_owner_grant_and_consent_and_never_send(
    setup: Setup,
    client: TestClient,
) -> None:
    s = setup
    uri = "/v1/connections/staff-handoff"
    assert login(client, s.email).status_code == 200
    phone, destination = _staff(s)
    payload = {"phone": "+" + phone, "consent_confirmed": True}
    assert client.get(uri).status_code == 403
    assert client.put(uri, json=payload).status_code == 403
    user = s.env.sql("SELECT id FROM users WHERE email=%s", (s.email,))[0][0]
    password = "synthetic-staff-settings-passphrase"
    restricted.provision(s.db, s.tenant, user, password)
    assert client.post("/v1/auth/restricted/unlock", json={"password": password}).status_code == 200
    off = {"configured": False, "enabled": False, "masked_phone": None, "window_open": False}
    assert client.get(uri).json() == off
    response = client.put(uri, json={**payload, "consent_confirmed": False})
    assert response.status_code == 400 and phone not in response.text
    response = client.put(uri, json={"phone": {"private": phone}, "consent_confirmed": True})
    assert response.status_code == 400 and phone not in response.text
    other = uuid.UUID(s.env.tenant("Other synthetic", f"{uuid.uuid4()}@example.test"))
    other_phone, _ = _staff(s, other)
    response = client.put(uri, json={**payload, "phone": other_phone})
    assert response.status_code == 200 and other_phone not in response.text
    assert response.json()["window_open"] is False  # Never reads another tenant's inbound.
    assert client.put(uri, json={"phone": None, "consent_confirmed": False}).json() == off
    assert s.env.sql(
        "SELECT count(*) FROM staff_handoff_settings WHERE tenant_id=%s", (s.tenant,)
    ) == [(0,)]
    mask = "•••• " + phone[-4:]
    on = {
        "configured": True,
        "enabled": True,
        "masked_phone": mask,
        "window_open": True,
    }
    response = client.put(uri, json=payload)
    assert response.status_code == 200 and response.json() == on and phone not in response.text
    assert client.get(uri).json() == on
    assert s.env.sql(
        "SELECT count(*) FROM messages WHERE tenant_id=%s AND staff_alert", (s.tenant,)
    ) == [(0,)]
    assert s.env.sql(
        "SELECT detail FROM audit_log WHERE tenant_id=%s AND action='fm.staff_handoff.enabled'",
        (s.tenant,),
    ) == [({},), ({},)]
    s.env.sql(
        "UPDATE conversations SET last_inbound_at=now()-interval '25 hours' WHERE id=%s",
        (destination,),
    )
    assert client.get(uri).json() == {**on, "window_open": False}
    s.env.sql("UPDATE conversations SET personal_contact=true WHERE id=%s", (destination,))
    response = client.get(uri)
    assert response.json() == {**on, "window_open": False}
    assert phone not in response.text
    assert s.env.sql(
        "SELECT count(*) FROM messages WHERE tenant_id=%s AND staff_alert", (s.tenant,)
    ) == [(0,)]
    assert client.put(uri, json={"phone": None, "consent_confirmed": False}).json() == off
    assert client.get(uri).json() == off


@pytest.mark.parametrize("private", [False, True], ids=["ordinary", "personal"])
def test_configure_staff_then_open_window_without_customer_handoff(
    setup: Setup, client: TestClient, private: bool
) -> None:
    s = setup
    uri = "/v1/connections/staff-handoff"
    assert login(client, s.email).status_code == 200
    user = s.env.sql("SELECT id FROM users WHERE email=%s", (s.email,))[0][0]
    password = "synthetic-staff-only-passphrase"
    restricted.provision(s.db, s.tenant, user, password)
    assert client.post("/v1/auth/restricted/unlock", json={"password": password}).status_code == 200
    phone = "5511900000199"
    if private:
        with s.db.tx(tenant_id=s.tenant) as conn:
            _, conv = upsert_conversation(conn, s.tenant, phone, "")
            conn.execute(
                "UPDATE conversations SET personal_contact=true,status='human' WHERE id=%s",
                (conv,),
            )
    response = client.put(uri, json={"phone": "+" + phone, "consent_confirmed": True})
    assert response.status_code == 200
    pending = {
        "configured": True,
        "enabled": True,
        "masked_phone": "•••• 0199",
        "window_open": False,
    }
    assert response.json() == pending
    assert client.get(uri).json() == pending
    destination, contact = s.env.sql(
        "SELECT cv.id, cv.contact_id FROM conversations cv JOIN staff_handoff_settings sh "
        "ON cv.id=sh.conversation_id WHERE sh.tenant_id=%s",
        (s.tenant,),
    )[0]
    counts = {"messages": 0, "opt_outs": 0, "duplicates": 0}
    with s.db.tx(tenant_id=s.tenant) as conn:
        for message_id, text, media in (
            ("synthetic-staff-voice", "ativar avisos", "evo:synthetic-audio"),
            ("synthetic-staff-other", "preciso de atendimento humano", None),
        ):
            record_inbound(
                conn,
                s.tenant,
                contact_id=contact,
                conv_id=destination,
                identity=phone,
                text=text,
                message_id=message_id,
                counts=counts,
                media_id=media,
            )
    assert client.get(uri).json() == pending
    assert s.env.sql("SELECT count(*) FROM messages WHERE conversation_id=%s", (destination,)) == [
        (0,)
    ]
    for _ in range(2):
        with s.db.tx(tenant_id=s.tenant) as conn:
            record_inbound(
                conn,
                s.tenant,
                contact_id=contact,
                conv_id=destination,
                identity=phone,
                text="ativar avisos",
                message_id="synthetic-staff-activation",
                counts=counts,
            )
    assert counts == {"messages": 0, "opt_outs": 0, "duplicates": 1}
    assert client.get(uri).json() == {**pending, "window_open": True}
    assert s.env.sql(
        "SELECT status,handoff_reason FROM conversations WHERE id=%s", (destination,)
    ) == [("human" if private else "bot", None)]
    assert s.env.sql(
        "SELECT direction,author,body,handled FROM messages WHERE conversation_id=%s",
        (destination,),
    ) == [("in", "system", "", True)]
    if private:
        assert s.env.sql(
            "SELECT personal_contact,last_inbound_at FROM conversations WHERE id=%s",
            (destination,),
        ) == [(True, None)]
        (receipt,) = s.env.sql(
            "SELECT provider_message_id FROM messages WHERE conversation_id=%s",
            (destination,),
        )[0]
        assert receipt.startswith("staff-private-activation:")
        assert "synthetic-staff-activation" not in receipt
    inbox = client.get("/v1/inbox")
    assert inbox.status_code == 200 and str(destination) not in inbox.text
    assert client.get(f"/v1/inbox/{destination}").status_code == 404
    assert client.post(f"/v1/inbox/{destination}/reply", json={"body": "teste"}).status_code == 404
    s.incoming("quero falar com um humano")
    assert s.process(SimulatedAiModel(), s.cfg(web_origin="https://app.example.test")) == "handoffs"
    assert s.env.sql(
        "SELECT conversation_id FROM messages WHERE tenant_id=%s AND staff_alert", (s.tenant,)
    ) == [(destination,)]
    if private:
        s.env.sql(
            "UPDATE connections SET config_encrypted=%s WHERE tenant_id=%s "
            "AND provider='evolution'",
            (
                s.env.box.encrypt(
                    {"instance_name": "synthetic"}, tenant_id=s.tid, provider="evolution"
                ),
                s.tid,
            ),
        )
        sender = SyntheticEvolutionSender()
        with s.db.tx(tenant_id=s.tenant) as conn:
            staff_row = conn.execute(
                "UPDATE messages SET status='sending' WHERE conversation_id=%s AND staff_alert "
                "RETURNING *",
                (destination,),
            ).fetchone()
            assert staff_row is not None
            ordinary_row = conn.execute(
                "INSERT INTO messages(tenant_id,conversation_id,direction,author,body,status) "
                "VALUES (%s,%s,'out','human','synthetic ordinary reply','sending') RETURNING *",
                (s.tenant, destination),
            ).fetchone()
            assert ordinary_row is not None
        assert not _send_one(s.db, s.env.box, {"whatsapp": sender}, ordinary_row, datetime.now(UTC))
        assert _send_one(s.db, s.env.box, {"whatsapp": sender}, staff_row, datetime.now(UTC))
        assert sender.texts == [
            (
                phone,
                "Aviso automático: há um atendimento aguardando a equipe. "
                "Abra a fila de conversas: https://app.example.test/inbox",
            )
        ]
    with s.db.tx(tenant_id=s.tenant) as conn:
        record_inbound(
            conn,
            s.tenant,
            contact_id=contact,
            conv_id=destination,
            identity=phone,
            text="SAIR",
            message_id="synthetic-staff-optout",
            counts=counts,
        )
    assert counts["opt_outs"] == 1
    assert client.get(uri).json() == {
        "configured": True,
        "enabled": False,
        "masked_phone": None,
        "window_open": False,
    }
    response = client.put(uri, json={"phone": "+" + phone, "consent_confirmed": True})
    assert response.status_code == 400 and phone not in response.text


def test_configuring_staff_retires_pending_sales_and_voice(
    setup: Setup, client: TestClient
) -> None:
    s = setup
    assert login(client, s.email).status_code == 200
    user = s.env.sql("SELECT id FROM users WHERE email=%s", (s.email,))[0][0]
    password = "synthetic-staff-pending-passphrase"
    restricted.provision(s.db, s.tenant, user, password)
    assert client.post("/v1/auth/restricted/unlock", json={"password": password}).status_code == 200

    s.incoming("quero falar com um humano", provider="synthetic-before-staff")
    with s.db.tx(tenant_id=s.tenant) as conn:
        record_inbound(
            conn,
            s.tenant,
            contact_id=s.contact,
            conv_id=s.conv,
            identity=s.phone,
            text="[áudio]",
            message_id="synthetic-voice-before-staff",
            media_id="evo:synthetic-pending-media",
            counts={"messages": 0, "duplicates": 0, "opt_outs": 0},
        )
    uri = "/v1/connections/staff-handoff"
    response = client.put(uri, json={"phone": s.phone, "consent_confirmed": True})
    assert response.status_code == 200
    assert s.env.sql(
        "SELECT handled,media_id,media_status FROM messages WHERE conversation_id=%s "
        "ORDER BY provider_message_id",
        (s.conv,),
    ) == [(True, None, None), (True, None, "failed")]

    # Disabling alerts must not replay text or audio left over from before assignment.
    assert client.put(uri, json={"phone": None, "consent_confirmed": False}).status_code == 200
    model = SimulatedAiModel()
    assert s.process(model) == "ignored"
    assert not model.calls and not s.replies()
    assert s.env.sql("SELECT status,handoff_reason FROM conversations WHERE id=%s", (s.conv,)) == [
        ("bot", None)
    ]


def test_existing_staff_assignment_blocks_pending_worker_and_locked_handler(setup: Setup) -> None:
    s = setup
    s.incoming("quero falar com um humano", provider="synthetic-legacy-pending")
    # A setting saved by the prior version can coexist with an old queued message.
    _configure(s, s.phone, s.conv)
    model = SimulatedAiModel()
    run_ai_replies(s.db, model, pilot_settings=s.cfg(), box=s.env.box)
    assert s.env.sql("SELECT handled FROM messages WHERE conversation_id=%s", (s.conv,)) == [
        (False,)
    ]  # The worker did not claim this conversation.
    assert s.process(model) == "ignored"  # Recheck covers previously selected work too.
    assert not s.replies()
    assert s.env.sql("SELECT status,handoff_reason FROM conversations WHERE id=%s", (s.conv,)) == [
        ("bot", None)
    ]
    assert s.env.sql("SELECT handled FROM messages WHERE conversation_id=%s", (s.conv,)) == [
        (True,)
    ]
