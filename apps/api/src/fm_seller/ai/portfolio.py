"""FM portfolio projection: only pre-approved local copies, never cross-tenant reads."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from fm_seller.money import format_brl
from fm_seller.recovery.optout import normalize

PREFIX = "FMPORTFOLIO:"
PRODUCTS = ("AtendeVendeIA", "Iron Fit Core", "NFCore", "Kordena")
_ALIASES = {
    "AtendeVendeIA": ("atendevendeia", "atende vende ia"),
    "Iron Fit Core": ("iron fit", "ironfit"),
    "NFCore": ("nfcore", "nf core"),
    "Kordena": ("kordena",),
}


def mentioned(text: str) -> set[str]:
    phrase = " ".join(normalize(text).split())
    return {
        product
        for product, aliases in _ALIASES.items()
        if any(re.search(r"\b" + re.escape(alias) + r"\b", phrase) for alias in aliases)
    }


def offer_product(offer: Mapping[str, Any]) -> str | None:
    category = str(offer.get("category") or "")
    if category.startswith(PREFIX):
        product = category.removeprefix(PREFIX)
        return product if product in PRODUCTS else None
    if normalize(str(offer.get("name") or "")).startswith("atendevendeia "):
        return "AtendeVendeIA"
    return None


def enabled(offers: Sequence[Mapping[str, Any]]) -> bool:
    return all(any(offer_product(o) == product for o in offers) for product in PRODUCTS)


def portfolio_question(question: str) -> bool:
    phrase = " ".join(normalize(question).split())
    return not mentioned(question) and any(
        cue in phrase
        for cue in ("quais produtos", "quais sao os produtos", "outros produtos", "portfolio")
    )


def select_product(question: str, previous_customer: Sequence[str]) -> str | None:
    if portfolio_question(question):
        return None
    current = mentioned(question)
    if current:
        return next(iter(current)) if len(current) == 1 else None
    for message in previous_customer:
        hits = mentioned(message)
        if hits or portfolio_question(message):
            return next(iter(hits)) if len(hits) == 1 else None
    return None


def select_knowledge(
    items: Sequence[tuple[str, str]], product: str | None
) -> tuple[tuple[str, str], ...]:
    result = []
    for question, answer in items:
        if question.startswith(PREFIX):
            label, sep, original = question.removeprefix(PREFIX).partition(" | ")
            if sep and label in (product, "FM"):
                result.append((original, answer))
        elif product == "AtendeVendeIA":
            result.append((question, answer))
    return tuple(result)


def portfolio_reply(
    question: str, product: str | None, offers: Sequence[Mapping[str, Any]]
) -> str | None:
    if portfolio_question(question):
        return (
            "A FM Tecnologia IA oferece AtendeVendeIA, Iron Fit Core, NFCore e Kordena. "
            "Qual deles você gostaria de conhecer?"
        )
    terms = set(normalize(question).split())
    if product and terms & {"preco", "precos", "valor", "valores", "custa", "custam", "planos"}:
        selected = [o for o in offers if offer_product(o) == product]
        if selected:
            lines = []
            for offer in selected:
                period = "ano" if "(anual)" in str(offer["name"]) else "mês"
                lines.append(f"{offer['name']}: {format_brl(offer['price_cents'])}/{period}")
            return "\n".join(lines)
    if product in ("NFCore", "Kordena") and terms & {
        "comprar", "contratar", "assinar", "checkout", "pagar", "link",
    }:
        return (
            f"A contratação do {product} é assistida pela equipe da FM Tecnologia IA. "
            "Não há checkout direto cadastrado para esse produto. "
            "Posso esclarecer os planos e os próximos passos."
        )
    if product is None and terms & {"comprar", "contratar", "assinar", "checkout", "pagar", "link"}:
        return "Qual produto e plano da FM você deseja contratar?"
    return None
