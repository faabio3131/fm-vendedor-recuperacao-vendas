"""Iron Fit Core Go-Live Block 2 (24/12/2026): official plans and 30-day trial.

Synthetic data only. The figures are the commercial policy locked by Fábio,
aligned with the Iron Fit Core Terms of Use 2026-11-28.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace

from fm_seller.ai import fm_knowledge, portfolio
from tests.test_fm_governance import DEFAULT, OFFERS, PLANS, govern

IRON = replace(
    DEFAULT,
    products_in_focus=("Iron Fit Core",),
    capability_ids=(),
    intent="plan_inquiry",
    commercial_action="list_iron_plans",
    reply_text="Estes são os planos do Iron Fit Core.",
)
TRIAL_LINE = (
    "Teste grátis: 30 dias, sem cartão de crédito, com até 15 alunos ativos, "
    "10 treinos gerados por IA e 20 assistências de IA por mês."
)


def test_published_iron_facts() -> None:
    assert portfolio.IRON_TIER_MAX_STUDENTS == (
        ("Start", 100),
        ("Growth", 300),
        ("Scale", 700),
        ("Enterprise", 1500),
    )
    assert portfolio.IRON_TIER_AI_WORKOUTS == (
        ("Start", 50),
        ("Growth", 200),
        ("Scale", 500),
        ("Enterprise", 750),
    )
    assert portfolio.iron_plan_facts_text().splitlines() == [
        "Iron Fit Start: até 100 alunos e 50 treinos gerados por IA por mês.",
        "Iron Fit Growth: até 300 alunos e 200 treinos gerados por IA por mês.",
        "Iron Fit Scale: até 700 alunos e 500 treinos gerados por IA por mês.",
        "Iron Fit Enterprise: até 1.500 alunos e 750 treinos gerados por IA por mês.",
        TRIAL_LINE,
    ]


def test_plan_table_carries_limits_and_trial_in_order() -> None:
    result = govern(IRON, ("Quais são os planos do Iron Fit?",))
    assert result.ok
    text = result.final_text
    assert TRIAL_LINE in text
    positions = [text.index(f"Iron Fit {tier}:") for tier in ("Start", "Growth", "Scale")]
    positions.append(text.index("Iron Fit Enterprise:"))
    assert positions == sorted(positions)
    assert not re.search(r"\b14\s*dias\b", text)
    assert "https://" not in text


def test_single_recommended_plan_shows_its_limits_only() -> None:
    result = govern(
        replace(IRON, reply_text="Para 280 alunos, o indicado é o Growth. Mensal ou anual?"),
        ("Tenho 280 alunos, qual plano?",),
    )
    assert result.ok
    assert "Iron Fit Growth: até 300 alunos e 200 treinos gerados por IA por mês." in (
        result.final_text
    )
    assert "Start" not in result.final_text and "Enterprise" not in result.final_text
    assert result.final_text.endswith("Mensal ou anual?")


def test_model_may_say_the_trial_in_words_but_not_invent_counts() -> None:
    words = replace(
        IRON,
        intent="product_explanation",
        commercial_action="none",
        reply_text="O Iron Fit Core tem teste grátis de 30 dias, sem cartão de crédito.",
    )
    assert govern(words, ("Tem teste grátis?",)).ok
    invented = replace(words, reply_text="No teste você cadastra até 15 alunos ativos.")
    assert not govern(invented, ("Tem teste grátis?",)).ok


def test_catalogue_summary_and_dossier_carry_the_official_policy() -> None:
    rows = json.loads(fm_knowledge.format_catalog_summary(OFFERS, PLANS))
    iron = {r["name"]: r for r in rows if r["product"] == "Iron Fit Core"}
    assert iron["Iron Fit Start (mensal)"]["ai_workouts_monthly"] == 50
    assert iron["Iron Fit Growth (anual)"]["ai_workouts_monthly"] == 200
    assert iron["Iron Fit Scale (mensal)"]["max_students"] == 700
    assert iron["Iron Fit Enterprise (anual)"]["ai_workouts_monthly"] == 750
    dossier = fm_knowledge.FM_INSTITUTIONAL_DOSSIER
    assert "teste grátis de 30 dias, sem cartão de crédito" in dossier
    assert "Start, Growth, Scale e Enterprise" in dossier
    assert not re.search(r"\b14\s*dias\b", dossier)
