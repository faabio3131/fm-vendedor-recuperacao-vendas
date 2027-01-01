"""Institutional FM knowledge. No database reads, no cross-tenant access."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from fm_seller.ai import portfolio
from fm_seller.ai.abbreviations import expand_abbreviations
from fm_seller.ai.commercial_authority import CAPABILITIES, Capability, State
from fm_seller.ai.fm_governance import _verified_fm_av_plans, commercial_content_violation
from fm_seller.money import format_brl
from fm_seller.recovery.optout import normalize

FM_INSTITUTIONAL_DOSSIER = (
    "A FM Tecnologia IA LTDA desenvolve plataformas SaaS com inteligência artificial "
    "e soluções sob medida sujeitas a avaliação técnica. AnaClara é sua assistente "
    "virtual institucional. A FM fabrica software, não produtos físicos nem "
    "serviços de terceiros. Portfólio: AtendeVendeIA — software de atendimento "
    "configurável para vários setores, do primeiro contato até a cobrança e, "
    "com o pagamento integrado e configurado, o recebimento confirmado pela "
    "fonte autorizada; relacionamento, vendas e recuperação de oportunidades "
    "conforme configuração; apresentação de "
    "serviços/procedimentos cadastrados é reativa durante atendimento e retomada "
    "consentida de conversas, não disparo de campanhas em massa. Iron Fit Core — "
    "gestão de academias e negócios fitness, com planos Start, Growth, Scale e "
    "Enterprise e teste grátis de 30 dias, sem cartão de crédito. NFCore — "
    "plataforma fiscal independente "
    "com Motor Fiscal Próprio, Reforma Tributária, Core Cognitivo Fiscal e Sentinela; "
    "não garante economia, elegibilidade nem cobertura universal. Kordena — gestão "
    "inteligente de restaurantes e estabelecimentos de alimentação, concebida como "
    "gerente geral inteligente. AtendeVendeIA, Iron Fit Core e Kordena: venda somente "
    "com oferta e checkout aprovados. NFCore: esclarecimento comercial, sem "
    "contratação por este canal. Capacidades e condições dependem da matriz e do "
    "catálogo fornecidos. Projetos personalizados: avaliar com a equipe mediante "
    "consentimento, sem promessa de prazo, preço ou viabilidade."
)
_LABELS = {
    State.AVAILABLE_CONDITIONAL: "DISPONÍVEL",
    State.INTERNAL_EVIDENCE: "EM CONFIRMAÇÃO DE LIBERAÇÃO",
    State.IN_VALIDATION: "EM VALIDAÇÃO",
    State.NOT_VERIFIED: "NÃO COBERTO",
}
_STOP = frozenset(
    [
        "que",
        "qual",
        "quais",
        "como",
        "sobre",
        "para",
        "pelo",
        "pela",
        "uma",
        "um",
        "com",
        "por",
        "dos",
        "das",
        "tem",
        "quero",
        "preciso",
        "gostaria",
        "saber",
        "voce",
        "voces",
        "isso",
        "essa",
        "esse",
        "estes",
        "estas",
        "tambem",
    ]
)


def format_capability_matrix(capabilities: Sequence[Capability] = CAPABILITIES) -> str:
    return "\n".join(
        f"{cap.key} | {cap.product} | {_LABELS[cap.state]} | {cap.fact} | Limite: {cap.boundary}"
        for cap in capabilities
    )


def format_catalog_summary(
    offers: Sequence[Mapping[str, Any]],
    av_plans: Sequence[Mapping[str, Any]],
) -> str:
    """Only structured identities and verified quota; never raw checkout or descriptions."""
    verified = _verified_fm_av_plans(
        [
            o
            for o in offers
            if portfolio.offer_product(o) == "AtendeVendeIA" and o.get("active") is not False
        ],
        av_plans,
    )
    av_keys = ("av-essencial", "av-profissional", "av-escala")
    rows: list[dict[str, object]] = []
    for product in portfolio.PRODUCTS:
        if product in portfolio.INFORMATION_ONLY:
            rows.append({"product": product, "sellable": False, "checkout_ready": False})
            continue
        if product == "Iron Fit Core" and portfolio.iron_catalog_text(offers) is None:
            continue
        if product == "Kordena" and portfolio.kordena_catalog_text(offers) is None:
            continue
        for offer in offers:
            if portfolio.offer_product(offer) != product or not portfolio.checkout_allowed(offer):
                continue
            if offer.get("active") is False:
                continue
            name = str(offer.get("name") or "")
            if commercial_content_violation(name):
                continue
            oid = str(offer.get("id") or "")
            if not oid or len(oid) > 100 or commercial_content_violation(oid):
                continue
            row: dict[str, object] = {
                "product": product,
                "offer_id": oid,
                "name": name,
                "period": "anual" if "anual" in normalize(name).split() else "mensal",
                "sellable": True,
                "checkout_ready": True,
            }
            cents = offer.get("price_cents")
            if (
                product != "AtendeVendeIA"
                and isinstance(cents, int)
                and not isinstance(cents, bool)
                and cents > 0
                and offer.get("currency") == "BRL"
            ):
                # 20/12/2026: the AI can quote and add registered prices; the
                # backend checks every amount it writes against this catalogue.
                row["price"] = format_brl(cents)
            if product == "Iron Fit Core":
                # 20/12/2026: the AI recommends the tier from the student count
                # itself; ceilings are the published plan facts.
                words = set(normalize(name).split())
                ceiling = next(
                    (
                        top
                        for tier, top in portfolio.IRON_TIER_MAX_STUDENTS
                        if normalize(tier) in words
                    ),
                    None,
                )
                if ceiling is not None:
                    row["max_students"] = ceiling
                workouts = next(
                    (
                        top
                        for tier, top in portfolio.IRON_TIER_AI_WORKOUTS
                        if normalize(tier) in words
                    ),
                    None,
                )
                if workouts is not None:
                    row["ai_workouts_monthly"] = workouts
            if product == "AtendeVendeIA":
                match = next(
                    (
                        (key, quota)
                        for key, (label, _, quota) in zip(av_keys, verified or (), strict=False)
                        if normalize(label) == normalize(name)
                    ),
                    None,
                )
                if match is None:
                    continue
                row["plan_key"], row["monthly_ai_replies"] = match
                av_cents = next(
                    (c for label, c, _ in verified or () if normalize(label) == normalize(name)),
                    None,
                )
                if av_cents is not None:
                    row["price"] = format_brl(av_cents)
            rows.append(row)
    return json.dumps(rows, ensure_ascii=False, separators=(",", ":"))


def _tokens(text: str) -> set[str]:
    normalized = normalize(expand_abbreviations(text))
    words = ["agenda" if w == "agrnda" else w for w in normalized.split()]
    return {
        w[:-1] if len(w) > 5 and w.endswith("s") else w
        for w in words
        if len(w) >= 3 and w not in _STOP
    }


# Reviewed original AV questions in the institutional tenant. Preserve their
# registered answers, not a second copy of the knowledge. New cross-product
# facts must use the explicit FMPORTFOLIO label.
_LEGACY_AV_QUESTIONS = frozenset(
    normalize(question)
    for question in (
        "O que é o AtendeVendeIA e o que ele faz?",
        "Como funciona o atendimento?",
        "A IA pode inventar preço ou condição?",
        "Qual a diferença entre os planos?",
        "O que conta como resposta de IA?",
        "O que acontece quando acaba a franquia do mês?",
        "Funciona com qual WhatsApp?",
        "Quando a IA chama uma pessoa da equipe?",
        "Como a recuperação de vendas funciona?",
        "Como cadastro minhas ofertas?",
        "Como respeita quem não quer receber mensagens?",
        "Meus dados estão seguros?",
        "Tem aplicativo para o celular?",
        "Como faço para contratar?",
    )
)


def exact_registered_answer(question: str, items: Sequence[tuple[str, str]]) -> str | None:
    """An unambiguous registered FAQ can answer even a short product-name question."""
    phrase = " ".join(normalize(question).split())
    if len(phrase.split()) < 2 or commercial_content_violation(question, faq_question=True):
        return None
    answers = {
        answer.strip() for title, answer in items if " ".join(normalize(title).split()) == phrase
    }
    if len(answers) != 1:
        return None
    answer = next(iter(answers))
    if not 0 < len(answer) <= 700 or commercial_content_violation(answer):
        return None
    return answer


def labelled_faqs(items: Sequence[tuple[str, str]]) -> tuple[tuple[str, str, str], ...]:
    """Read local, explicitly attributed facts and the reviewed legacy AV questions."""
    result: list[tuple[str, str, str]] = []
    for question, answer in items:
        if question.startswith(portfolio.PREFIX):
            label, sep, title = question.removeprefix(portfolio.PREFIX).partition(" | ")
            if not sep or label not in (*portfolio.PRODUCTS, "FM"):
                continue
        elif normalize(question) in _LEGACY_AV_QUESTIONS:
            label, title = "AtendeVendeIA", question
        else:
            continue
        result.append((label, title, answer))
    return tuple(result)


def select_relevant_knowledge(
    items: Sequence[tuple[str, str]],
    recent_customer_texts: Sequence[str],
    products_in_focus: Sequence[str],
    *,
    limit: int = 12,
) -> tuple[tuple[str, str], ...]:
    """Keep institutional facts and rank locally projected, labeled product FAQs.

    Retain product attribution; do not include raw links or dynamic price prose in
    model context. Official price FAQs stay available separately to the renderer.
    """
    limit = min(max(limit, 0), 12)
    if not limit:
        return ()
    words = _tokens(" ".join(recent_customer_texts[-4:]))
    current_focus = (
        portfolio.mentioned(recent_customer_texts[-1]) if recent_customer_texts else set()
    )
    focus = current_focus or (set(products_in_focus) & set(portfolio.PRODUCTS))
    institutional: list[tuple[str, str]] = []
    candidates: list[tuple[int, str, str, str]] = []
    for label, title, answer in labelled_faqs(items):
        question = f"{portfolio.PREFIX}{label} | {title}"
        if (
            commercial_content_violation(title, faq_question=True)
            or commercial_content_violation(answer)
            or title == portfolio.PRICE_QUESTION
        ):
            continue
        if label == "FM":
            institutional.append((question, answer))
            continue
        score = 4 * len(words & _tokens(title)) + len(words & _tokens(answer))
        score += 5 if label in focus else 0
        candidates.append((score, label, question, answer))
    result = sorted(set(institutional))[: min(4, limit)]
    # At equal score, balance product coverage instead of exhausting alphabetic FAQs.
    # Keep relevance strictly primary and use deterministic order for reproducibility.
    for score in sorted({row[0] for row in candidates}, reverse=True):
        buckets = {
            label: sorted({(q, a) for n, p, q, a in candidates if n == score and p == label})
            for label in portfolio.PRODUCTS
        }
        for index in range(max((len(rows) for rows in buckets.values()), default=0)):
            for label in portfolio.PRODUCTS:
                if len(result) >= limit:
                    return tuple(result)
                if index < len(buckets[label]) and buckets[label][index] not in result:
                    result.append(buckets[label][index])
    # The permanent dossier is available even when all projected rows are absent.
    if not result:
        result.append(("FMPORTFOLIO:FM | Quem somos?", FM_INSTITUTIONAL_DOSSIER))
    return tuple(result)
