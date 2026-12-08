"""Read-only PR 4 reconciliation. Never enables v2 or sends provider traffic."""

from __future__ import annotations

import argparse
import json
import uuid
from collections import Counter
from collections.abc import Sequence
from typing import Any

import psycopg
from psycopg.rows import dict_row
from pydantic import ValidationError

from fm_seller.ai import portfolio
from fm_seller.ai.fm_operational import FM_ORIGINS, FM_SITE
from fm_seller.channels.reply_policy import connected_whatsapp_provider
from fm_seller.config import Settings
from fm_seller.ops.fm_portfolio_import import SOURCES, _offers, build_plan, digest
from fm_seller.provisioning import trial
from fm_seller.recovery.optout import normalize

EXTERNAL_REQUIRED = (
    "widget_browser_receipts",
    "official_catalog_and_cakto_review",
    "evolution_instance_and_delivery",
    "real_gemini_governed_journeys",
    "controlled_whatsapp_journeys",
    "independent_review_and_director_approval",
)


def catalogue_findings(
    plan: dict[str, Any],
    offers: Sequence[dict[str, Any]],
    knowledge: Sequence[tuple[str, str]],
) -> list[str]:
    """Compare the reviewed projection against the target without disclosing commercial data."""
    problems: list[str] = []
    expected = plan["existing_av"] + plan["offers"]
    names = Counter(str(row["name"]) for row in offers)
    expected_names = Counter(str(row["name"]) for row in expected)
    if names != expected_names or any(count != 1 for count in names.values()):
        problems.append("active_offer_inventory_mismatch")
    if any(
        not portfolio.checkout_allowed(row)
        or row["currency"] != "BRL"
        or row["price_cents"] <= 0
        for row in offers
    ):
        problems.append("active_offer_not_authorized")
    actual = {row["name"]: row for row in offers}
    if any(actual.get(row["name"]) != row for row in expected):
        problems.append("active_offer_content_mismatch")
    questions = Counter(q for q, _ in knowledge)
    actual_faq = dict(knowledge)
    if any(
        questions[item["question"]] != 1 or actual_faq.get(item["question"]) != item["answer"]
        for item in plan["knowledge"]
    ):
        problems.append("projected_knowledge_mismatch")
    if not portfolio.enabled(knowledge):
        problems.append("portfolio_knowledge_incomplete")
    for product in sorted(portfolio.INFORMATION_ONLY):
        answer = actual_faq.get(f"{portfolio.PREFIX}{product} | {portfolio.PRICE_QUESTION}")
        if not answer or portfolio.has_link(answer):
            problems.append("informational_pricing_missing_or_linked")
            break
    return problems


def configuration_findings(settings: Settings, target: uuid.UUID) -> list[str]:
    findings: list[str] = []
    if not target.int or settings.pilot_greeting_tenant_id != str(target):
        findings.append("institutional_identity_mismatch")
    if settings.institutional_cognition_v2_enabled:
        findings.append("v2_flag_must_remain_off")
    try:
        mapping = settings.web_chat_tenant_map
        origins = set(settings.web_chat_allowed_origins)
    except ValueError:
        mapping, origins = {}, set()
    if (
        not settings.web_chat_enabled
        or mapping.get(FM_SITE) != str(target)
        or any(slug != FM_SITE and mapped == str(target) for slug, mapped in mapping.items())
    ):
        findings.append("institutional_web_mapping_unreconciled")
    if not FM_ORIGINS & origins:
        findings.append("institutional_web_origin_missing")
    if (
        not settings.evolution_enabled
        or not settings.evolution_api_base_url.strip()
        or not settings.evolution_api_key.get_secret_value()
        or not settings.evolution_webhook_key.get_secret_value()
        or settings.whatsapp_live
    ):
        findings.append("evolution_configuration_unreconciled")
    if not settings.ai_api_key.get_secret_value() or not settings.ai_model.strip():
        findings.append("gemini_configuration_missing")
    return findings


def inspect(
    settings: Settings, target: uuid.UUID, sources: dict[str, uuid.UUID]
) -> dict[str, Any]:
    findings = configuration_findings(settings, target)
    report: dict[str, Any] = {
        "gate_0": "NO-GO",
        "mode": "read_only",
        "findings": findings,
        "external_required": list(EXTERNAL_REQUIRED),
        "projection_digest": None,
        "active_offers": None,
        "active_knowledge": None,
        "database_connection_confirmed": False,
    }
    # Do not query a different tenant even for diagnostic purposes.
    if "institutional_identity_mismatch" in findings:
        return report
    try:
        with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            # Same explicitly scoped operational authority as the portfolio importer.
            conn.execute("SELECT set_config('app.system','on',true)")
            report["database_connection_confirmed"] = True
            state = conn.execute(
                "SELECT t.status AS tenant_status,tp.status AS plan_status,"
                "COALESCE(s.ai_enabled,false) AS ai_enabled,s.ai_persona "
                "FROM tenants t LEFT JOIN tenant_plans tp ON tp.tenant_id=t.id "
                "LEFT JOIN tenant_settings s ON s.tenant_id=t.id WHERE t.id=%s",
                (target,),
            ).fetchone()
            if (
                state is None
                or state["tenant_status"] != "active"
                or state["plan_status"] != "active"
                or not state["ai_enabled"]
                or trial.snapshot(conn, target) is not None
            ):
                findings.append("institutional_service_unreconciled")
            if state is None or "anaclara" not in normalize(state["ai_persona"] or "").replace(
                " ", ""
            ):
                findings.append("institutional_persona_unreconciled")
            if connected_whatsapp_provider(conn, target) != "evolution":
                findings.append("evolution_connection_not_unique")
            actual_offers = _offers(conn, target)
            knowledge = [
                (str(row["question"]), str(row["answer"]))
                for row in conn.execute(
                    "SELECT question,answer FROM knowledge_items WHERE tenant_id=%s AND active",
                    (target,),
                ).fetchall()
            ]
            report["active_offers"] = len(actual_offers)
            report["active_knowledge"] = len(knowledge)
            try:
                plan = build_plan(conn, target, sources)
            except ValueError:
                # Do not print raw values or exception payloads from the database.
                findings.append("source_projection_unreconciled")
            else:
                report["projection_digest"] = digest(plan)
                findings.extend(catalogue_findings(plan, actual_offers, knowledge))
    except psycopg.Error:
        findings.append("database_read_only_inspection_failed")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, type=uuid.UUID)
    for key in ("fm", "iron", "nfcore", "kordena"):
        parser.add_argument("--" + key, required=True, type=uuid.UUID)
    args = parser.parse_args()
    try:
        settings = Settings()
    except (ValueError, ValidationError):
        print(json.dumps({"gate_0": "NO-GO", "findings": ["invalid_configuration"]}))
        return 2
    sources = dict(zip(SOURCES, (args.fm, args.iron, args.nfcore, args.kordena), strict=True))
    report = inspect(settings, args.target, sources)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    # Zero means the read-only subset passed, never authorization to enable v2.
    return 2 if report["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
