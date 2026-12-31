from __future__ import annotations

import uuid
from typing import Any

import pytest

from fm_seller.ai import portfolio
from fm_seller.config import Settings
from fm_seller.db import Conn
from fm_seller.ops import fm_pr4_preflight as preflight
from fm_seller.ops.fm_portfolio_import import project_answer
from tests.conftest import Env, unique_email


def offer(name: str, product: str) -> dict[str, Any]:
    return {
        "name": name,
        "category": "FMPORTFOLIO:" + product,
        "brand": "",
        "description": "Synthetic",
        "price_cents": 100,
        "currency": "BRL",
        "payment_url": "https://pay.cakto.com.br/synthetic",
    }


def test_catalogue_requires_exact_projection_and_no_informational_checkout() -> None:
    av = offer("AtendeVendeIA Essencial", "AtendeVendeIA")
    iron = offer("Iron Fit Start (mensal)", "Iron Fit Core")
    knowledge = [
        ("FMPORTFOLIO:FM | Quem somos?", "Exemplo"),
        ("FMPORTFOLIO:Iron Fit Core | O que faz?", "Exemplo"),
        ("FMPORTFOLIO:NFCore | Planos e valores cadastrados", "R$ 10,00"),
        ("FMPORTFOLIO:Kordena | Planos e valores cadastrados", "R$ 10,00"),
        ("FMPORTFOLIO:NutriSnapIA | Planos e valores cadastrados", "Sem contratação liberada"),
    ]
    plan = {
        "existing_av": [av],
        "offers": [iron],
        "knowledge": [{"question": q, "answer": a} for q, a in knowledge],
    }
    assert preflight.catalogue_findings(plan, [av, iron], knowledge) == []
    assert "active_offer_content_mismatch" in preflight.catalogue_findings(
        plan, [av, {**iron, "price_cents": 101}], knowledge
    )
    assert "active_offer_not_authorized" in preflight.catalogue_findings(
        plan, [av, iron, offer("NFCore Starter", "NFCore")], knowledge
    )
    assert "projected_knowledge_mismatch" in preflight.catalogue_findings(
        plan, [av, iron], [*knowledge, knowledge[0]]
    )
    linked = [
        (q, "https://example.test" if q.startswith("FMPORTFOLIO:NFCore") else a)
        for q, a in knowledge
    ]
    assert "informational_pricing_missing_or_linked" in preflight.catalogue_findings(
        plan, [av, iron], linked
    )


def test_config_preserves_gate_and_detects_old_slug_mapping() -> None:
    target = uuid.uuid4()
    cfg = Settings().model_copy(
        update={
            "pilot_greeting_tenant_id": str(target),
            "web_chat_enabled": True,
            "web_chat_tenants": f"fm:{uuid.uuid4()}",
            "web_chat_origins": "https://fmtecnologiaia.com.br",
        }
    )
    assert "institutional_web_mapping_unreconciled" in preflight.configuration_findings(cfg, target)
    assert "v2_flag_must_remain_off" in preflight.configuration_findings(
        cfg.model_copy(update={"institutional_cognition_v2_enabled": True}), target
    )
    assert preflight.inspect(cfg, uuid.uuid4(), {})["database_connection_confirmed"] is False


def test_database_inspection_is_read_only_and_never_releases_gate(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = uuid.UUID(env.tenant("FM synthetic", unique_email("pr4-gate")))
    cfg = env.settings().model_copy(update={"pilot_greeting_tenant_id": str(target)})
    observed: list[bool] = []

    def probe(conn: Conn, _target: uuid.UUID, _sources: dict[str, uuid.UUID]) -> dict[str, Any]:
        row = conn.execute("SHOW transaction_read_only").fetchone()
        assert row is not None
        observed.append(row["transaction_read_only"] == "on")
        raise ValueError("synthetic private data must not appear")

    monkeypatch.setattr(preflight, "build_plan", probe)
    result = preflight.inspect(cfg, target, {})
    assert observed == [True]
    assert result["gate_0"] == "NO-GO"
    assert result["database_connection_confirmed"] is True
    assert "source_projection_unreconciled" in result["findings"]
    assert "synthetic private data" not in str(result)
    assert result["external_required"]


def test_nfcore_projection_preserves_reviewed_fiscal_knowledge() -> None:
    updated = project_answer("NFCore", "O que e o NFCore?", "Old overview", "")
    assert len(updated) <= 700
    assert "Motor Fiscal Próprio" in updated
    assert "Sentinela Normativo" in updated
    assert "Reforma Tributária" in updated
    assert "sem garantir elegibilidade ou economia" in updated
    assert not portfolio.has_link(updated)
    assert project_answer("Kordena", "O que e o NFCore?", "Other FAQ", "") == "Other FAQ"
    assert project_answer("NFCore", "Other FAQ", "Other answer", "") == "Other answer"
