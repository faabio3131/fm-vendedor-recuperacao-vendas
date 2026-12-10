from __future__ import annotations

import uuid
from typing import Any

import pytest

from fm_seller.db import Database
from fm_seller.ops.fm_portfolio_import import apply_plan, digest, project_answer
from tests.conftest import Env, unique_email


def test_project_preserves_facts_and_overrides_unreleased_sales() -> None:
    assert "ainda não" in project_answer("NFCore", "Quanto custa o NFCore?", "old", "R$ 1")
    kordena = project_answer("Kordena", "Quanto custa a Kordena?", "old", "R$ 2")
    assert "ainda não" not in kordena and "checkout cadastrado" in kordena
    assert project_answer("NFCore", "O que faz?", "Emite documentos.", "") == "Emite documentos."
    assert "https://" not in project_answer("Iron Fit Core", "Teste?", "Veja https://x.test", "")


def test_projection_is_idempotent_and_rejects_changed_digest(env: Env, db: Database) -> None:
    target = uuid.UUID(env.tenant("FM synthetic", unique_email("fm-projection")))
    plan: dict[str, Any] = {
        "target": str(target),
        "knowledge": [{"question": "FMPORTFOLIO:FM | Quem somos?", "answer": "Exemplo"}],
        "offers": [],
    }
    approved = digest(plan)
    with db.tx(tenant_id=target) as conn:
        with pytest.raises(ValueError, match="approval mismatch"):
            apply_plan(conn, target, plan, "invalid")
        assert apply_plan(conn, target, plan, approved) == 1
        assert apply_plan(conn, target, plan, approved) == 0
    changed = {**plan, "knowledge": [{"question": plan["knowledge"][0]["question"], "answer": "X"}]}
    with (
        db.tx(tenant_id=target) as conn,
        pytest.raises(ValueError, match="existing FAQ differs"),
    ):
        apply_plan(conn, target, changed, digest(changed))
