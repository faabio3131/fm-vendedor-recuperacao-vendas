"""Prepare and apply a reviewed FM-only knowledge projection; never send messages."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import uuid
from typing import Any

import psycopg
from psycopg.rows import dict_row

from fm_seller.ai.portfolio import PREFIX, PRICE_QUESTION, checkout_allowed
from fm_seller.config import Settings
from fm_seller.db import Conn
from fm_seller.money import format_brl
from fm_seller.recovery.optout import normalize
from fm_seller.services import audit

SOURCES = {
    "FM": "FM Tecnologia - Site (canal web)",
    "Iron Fit Core": "Iron Fit",
    "NFCore": "NFCore",
    "Kordena": "Kordena",
}
EXPECTED = {
    "Iron Fit Core": {
        f"Iron Fit {tier} ({period})"
        for tier in ("Start", "Growth", "Scale", "Enterprise")
        for period in ("mensal", "anual")
    },
    "NFCore": {f"NFCore {tier}" for tier in ("Starter", "Pro", "Business", "Enterprise")},
    "Kordena": {"Kordena (mensal)", "Kordena (anual)"},
}
AV = {f"AtendeVendeIA {tier}" for tier in ("Essencial", "Profissional", "Escala")}
UNAVAILABLE = "A comercialização ainda não está liberada."
# Links in source FAQ prose are not authoritative checkout links.
_URL = re.compile(r"(?:https?://|www\.)\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.I)


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _offers(conn: Conn, tenant: uuid.UUID) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT name,brand,category,description,price_cents,currency,payment_url "
            "FROM offers WHERE tenant_id=%s AND active ORDER BY name",
            (tenant,),
        ).fetchall()
    ]


def _prices(rows: list[dict[str, Any]]) -> str:
    return "; ".join(
        f"{row['name']}: {format_brl(row['price_cents'])}"
        + ("/ano" if "(anual)" in row["name"] else "/mês")
        for row in rows
    )


def project_answer(label: str, question: str, answer: str, prices: str) -> str:
    """Preserve product facts; override only outdated acquisition instructions."""
    q = normalize(question)
    if label == "NFCore" and q == "o que e o nfcore":
        # Owner-directed institutional copy, reviewed 2026-12-07. Retain the
        # validated scope and no-guarantee caveats rather than regress to old copy.
        return (
            "O NFCore é uma plataforma de inteligência fiscal da FM Tecnologia IA, com "
            "Motor Fiscal Próprio para NF-e, NFC-e e NFS-e e arquitetura preparada para "
            "a Reforma Tributária (CBS, IBS e Imposto Seletivo, conforme o alcance "
            "validado). Seus diferenciais são o Motor Fiscal Próprio, o Core Cognitivo "
            "Fiscal e o Sentinela Normativo. A inteligência apoia a análise de operações, "
            "a identificação de potenciais incentivos, isenções e benefícios fiscais e "
            "oportunidades legais de economia tributária, sem garantir elegibilidade ou "
            "economia. O Sentinela monitora alterações normativas e evidências. Segurança, "
            "governança, auditoria e integração por APIs e webhooks, com validação humana "
            "aplicável."
        )
    if label == "Kordena":
        # Owner decision 10/12/2026: Kordena is for sale; checkout comes only from
        # the registered Cakto offer, never from FAQ prose.
        if q.startswith("quanto custa"):
            return prices + ". A contratação usa o checkout cadastrado do plano escolhido."
        if q.startswith("como falo com a equipe"):
            return "Você pode tirar suas dúvidas e contratar por aqui."
    if label == "NFCore":
        if q.startswith("quanto custa"):
            return prices + ". " + UNAVAILABLE
        if q in ("tem teste gratis", "como funciona o teste gratis da kordena"):
            return "As condições de teste serão confirmadas quando a venda for liberada."
        if q == "o nfcore e so para quem usa o kordena":
            return (
                "Não. O NFCore é uma infraestrutura fiscal independente, "
                "também destinada a ERPs, SaaS e escritórios por API e webhooks. " + UNAVAILABLE
            )
        if q == "o nfcore emite nota para qualquer municipio":
            return (
                "A cobertura de NFS-e depende da homologação de cada município. "
                "Não é possível garantir emissão para todo município."
            )
        if q.startswith("como falo com a equipe"):
            return "Você pode tirar suas dúvidas aqui. " + UNAVAILABLE
    if label == "FM" and q == "quanto custam os produtos da fm":
        return (
            "Consulte os planos do produto desejado. AtendeVendeIA e Iron Fit Core "
            "AtendeVendeIA, Iron Fit Core e Kordena têm contratação pela Cakto; "
            "o NFCore é informativo. "
            "Não há desconto de lançamento confirmado neste atendimento."
        )
    if label == "Iron Fit Core" and q == "quais sao os planos e precos do iron fit":
        return prices + ". A contratação usa o checkout cadastrado do plano escolhido."
    return _URL.sub("", answer).strip()


def build_plan(conn: Conn, target: uuid.UUID, sources: dict[str, uuid.UUID]) -> dict[str, Any]:
    _require(set(sources) == set(SOURCES), "invalid source labels")
    _require(len({target, *sources.values()}) == 5, "tenant identities must be distinct")
    for tid, name in [(target, "FM Tecnologia"), *((sources[k], v) for k, v in SOURCES.items())]:
        row = conn.execute("SELECT name FROM tenants WHERE id=%s", (tid,)).fetchone()
        _require(
            row is not None and normalize(row["name"]) == normalize(name),
            "tenant identity mismatch",
        )
    connected = conn.execute(
        "SELECT DISTINCT tenant_id FROM connections "
        "WHERE provider='evolution' AND status='connected' AND tenant_id=%s",
        (target,),
    ).fetchall()
    _require(len(connected) == 1, "target WhatsApp not connected")
    target_rows = _offers(conn, target)
    av = [o for o in target_rows if o["name"] in AV]
    _require(len(av) == 3 and {o["name"] for o in av} == AV, "invalid AV catalogue")
    _require(all(checkout_allowed(o) and o["currency"] == "BRL" for o in av), "invalid AV link")
    knowledge: list[dict[str, str]] = []
    offers: list[dict[str, Any]] = []
    for label, tid in sources.items():
        rows = _offers(conn, tid) if label != "FM" else []
        if label in EXPECTED:
            _require(
                len(rows) == len(EXPECTED[label])
                and {row["name"] for row in rows} == EXPECTED[label],
                "source catalogue changed: " + label,
            )
            _require(
                all(row["currency"] == "BRL" and row["price_cents"] > 0 for row in rows),
                "invalid source prices",
            )
        prices = _prices(rows)
        if label == "Iron Fit Core":
            for row in rows:
                row["category"] = PREFIX + label
                _require(checkout_allowed(row), "non-Cakto Iron Fit checkout")
                offers.append(row)
        elif label == "Kordena":
            # Copy only offers that already have an approved Cakto checkout. Until
            # the Cakto product exists, Kordena stays sellable but without a link.
            for row in rows:
                if checkout_allowed({**row, "category": PREFIX + label}):
                    row["category"] = PREFIX + label
                    offers.append(row)
        elif label == "NFCore":
            knowledge.append(
                {
                    "question": f"{PREFIX}{label} | {PRICE_QUESTION}",
                    "answer": prices,
                }
            )
        faqs = conn.execute(
            "SELECT question,answer FROM knowledge_items "
            "WHERE tenant_id=%s AND active ORDER BY question,answer",
            (tid,),
        ).fetchall()
        _require(bool(faqs), "missing source knowledge: " + label)
        for faq in faqs:
            question = f"{PREFIX}{label} | {faq['question']}"
            answer = project_answer(label, faq["question"], faq["answer"], prices)
            _require(len(question) <= 200 and 0 < len(answer) <= 700, "FAQ length")
            knowledge.append({"question": question, "answer": answer})
    _require(
        len({item["question"] for item in knowledge}) == len(knowledge),
        "duplicate source questions",
    )
    return {
        "target": str(target),
        "sources": {label: str(tid) for label, tid in sources.items()},
        "existing_av": av,
        "offers": offers,
        "knowledge": knowledge,
    }


def digest(plan: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(plan, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def apply_plan(conn: Conn, target: uuid.UUID, plan: dict[str, Any], approved: str) -> int:
    _require(plan["target"] == str(target) and digest(plan) == approved, "approval mismatch")
    inserted = 0
    for item in plan["knowledge"]:
        existing = conn.execute(
            "SELECT answer,active FROM knowledge_items WHERE tenant_id=%s AND question=%s",
            (target, item["question"]),
        ).fetchall()
        if existing:
            _require(
                len(existing) == 1
                and existing[0]["active"]
                and existing[0]["answer"] == item["answer"],
                "existing FAQ differs; manual reconciliation required",
            )
            continue
        conn.execute(
            "INSERT INTO knowledge_items (tenant_id,question,answer) VALUES (%s,%s,%s)",
            (target, item["question"], item["answer"]),
        )
        inserted += 1
    for offer in plan["offers"]:
        _require(checkout_allowed(offer), "unapproved checkout")
        existing_offers = conn.execute(
            "SELECT name,brand,category,description,price_cents,currency,payment_url,active "
            "FROM offers WHERE tenant_id=%s AND name=%s",
            (target, offer["name"]),
        ).fetchall()
        if existing_offers:
            _require(
                len(existing_offers) == 1 and dict(existing_offers[0]) == {**offer, "active": True},
                "existing offer differs; manual reconciliation required",
            )
            continue
        conn.execute(
            "INSERT INTO offers "
            "(tenant_id,name,brand,category,description,price_cents,currency,payment_url) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                target,
                offer["name"],
                offer["brand"],
                offer["category"],
                offer["description"],
                offer["price_cents"],
                offer["currency"],
                offer["payment_url"],
            ),
        )
        inserted += 1
    if inserted:
        audit(
            conn,
            tenant_id=target,
            actor=None,
            action="fm.portfolio.import",
            target=approved,
            detail={"inserted": inserted},
        )
    return inserted


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, type=uuid.UUID)
    for key in ("fm", "iron", "nfcore", "kordena"):
        parser.add_argument("--" + key, required=True, type=uuid.UUID)
    parser.add_argument("--apply-digest", help="Only after backup, isolated restore and review")
    args = parser.parse_args()
    settings = Settings()
    _require(str(args.target) == settings.pilot_greeting_tenant_id, "not configured FM identity")
    sources = dict(zip(SOURCES, (args.fm, args.iron, args.nfcore, args.kordena), strict=True))
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        if args.apply_digest:
            conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        else:
            conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE, READ ONLY")
        conn.execute("SELECT set_config('app.system','on',true)")
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"fm:portfolio:import:{args.target}",),
        )
        plan = build_plan(conn, args.target, sources)
        if args.apply_digest:
            count = apply_plan(conn, args.target, plan, args.apply_digest)
            result: dict[str, Any] = {"inserted": count, "digest": args.apply_digest}
        else:
            result = {"digest": digest(plan), "plan": plan}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
