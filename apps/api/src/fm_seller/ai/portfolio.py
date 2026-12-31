"""FM portfolio projection: only pre-approved local copies, never cross-tenant reads."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

from fm_seller.money import format_brl
from fm_seller.recovery.optout import normalize

PREFIX = "FMPORTFOLIO:"
PRODUCTS = ("AtendeVendeIA", "Iron Fit Core", "NFCore", "Kordena", "NutriSnapIA")
SELLABLE = frozenset(("AtendeVendeIA", "Iron Fit Core", "Kordena"))
# Owner decision 10/12/2026: Kordena released for sale; NFCore remains informative.
INFORMATION_ONLY = frozenset(("NFCore", "NutriSnapIA"))
PRICE_QUESTION = "Planos e valores cadastrados"
_ALIASES = {
    "AtendeVendeIA": ("atendevendeia", "atende vende ia"),
    "Iron Fit Core": ("iron fit", "ironfit"),
    "NFCore": ("nfcore", "nf core"),
    "Kordena": ("kordena",),
    "NutriSnapIA": ("nutrisnapia", "nutri snap ia", "nutrisnap"),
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


def checkout_allowed(offer: Mapping[str, Any]) -> bool:
    """Allow only the exact registered Cakto HTTPS host for released products."""
    if offer_product(offer) not in SELLABLE:
        return False
    url = offer.get("payment_url")
    if not isinstance(url, str) or any(c.isspace() for c in url) or "\\" in url:
        return False
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme == "https"
            and parsed.netloc == "pay.cakto.com.br"
            and bool(parsed.path.strip("/"))
        )
    except ValueError:
        return False


def enabled(items: Sequence[tuple[str, str]]) -> bool:
    return all(
        any(q.startswith(f"{PREFIX}{label} | ") for q, _ in items)
        for label in ("FM", "Iron Fit Core", "NFCore", "Kordena")
    )


def sale_blocked(product: str | None) -> str:
    if product in INFORMATION_ONLY:
        return (
            f"O {product} ainda não está disponível para contratação por este canal. "
            "Posso explicar o que já está cadastrado, sem inventar recursos, "
            "preço ou link sem cadastro aprovado. "
            "Se quiser falar com a equipe da FM, escreva atendimento humano."
        )
    # Never invent a link; answer with what exists and offer a way forward.
    return (
        "Ainda não tenho um link de pagamento Cakto validado para essa oferta. "
        "Posso te explicar o produto e os planos agora. "
        "Se quiser falar com a equipe da FM sobre a contratação, escreva atendimento humano."
    )


def has_link(text: str) -> bool:
    pattern = r"https?://|www\.|wa\.me|(?:[a-z0-9-]+\.)+(?:com|br|net|io)\b"
    return bool(re.search(pattern, text, re.I))


_GREETING = re.compile(
    r"(?:(?:oi|ola)(?: (?:bom dia|boa tarde|boa noite))?|bom dia|boa tarde|boa noite|nos noite)"
)
ANA_IDENTITY = "Sou a Ana Clara, assistente virtual da FM Tecnologia."
ANA_NAME_QUESTION = "E como posso te chamar?"


def _without_vocative(message: str) -> str:
    phrase = " ".join(normalize(message).split())
    return re.sub(r" (?:ana clara|anaclara)$", "", phrase)


def greeting_reply(messages: Sequence[str]) -> str | None:
    """Return only the greeting, without taking over substantive messages."""
    if not messages:
        return None
    phrases = [_without_vocative(message) for message in messages]
    greeting_parts = [
        phrase.removesuffix(" tudo bem") if phrase != "tudo bem" else "" for phrase in phrases
    ]
    if not all(
        _GREETING.fullmatch(part) or phrase == "tudo bem"
        for part, phrase in zip(greeting_parts, phrases, strict=True)
    ):
        return None
    social = " Tudo bem, sim." if any(phrase.endswith("tudo bem") for phrase in phrases) else ""
    for phrase in reversed(greeting_parts):
        for period in ("bom dia", "boa tarde", "boa noite"):
            if phrase.endswith(period) or (period == "boa noite" and phrase == "nos noite"):
                return period.capitalize() + "!" + social
    return "Olá!" + social


def identity_reply(messages: Sequence[str]) -> str | None:
    """Only standalone identity questions, optionally preceded by a greeting."""
    if not messages:
        return None
    if len(messages) > 1 and greeting_reply(messages[:-1]) is None:
        return None
    phrase = _without_vocative(messages[-1])
    question = re.sub(
        r"^(?:(?:oi|ola) )?(?:bom dia |boa tarde |boa noite )|^(?:oi|ola) ", "", phrase
    )
    if question in {
        "quem e voce",
        "quem e vc",
        "quem voce e",
        "quem vc e",
        "qual e seu nome",
        "qual e o seu nome",
        "como voce se chama",
        "como vc se chama",
    }:
        return ANA_IDENTITY + " Posso ajudar você a conhecer as soluções da FM para o seu negócio."
    return None


def verified_model_handoff(reason: str | None, messages: Sequence[str]) -> str | None:
    """A model proposal needs evidence of a current service intent."""
    code = " ".join(normalize(reason or "").split())
    text = " ".join(" ".join(normalize(message).split()) for message in messages)
    patterns = {
        "reclamacao": r"\b(?:reclamacao|reclamar|insatisfeit[oa]|pessimo|nao funciona)\b",
        "pedido existente": r"\b(?:meu pedido|minha compra|ja comprei|ja paguei|pedido numero)\b",
        "nota fiscal": (
            r"\b(?:quero|preciso da|mande a|envie a|segunda via da) (?:minha )?nota fiscal\b"
        ),
        "reembolso": r"\b(?:meu reembolso|quero reembolso|ja pedi reembolso|estorno)\b",
    }
    if code not in patterns or not re.search(patterns[code], text):
        return None
    return code.replace(" ", "_")


def portfolio_question(question: str) -> bool:
    phrase = " ".join(normalize(question).split())
    return not mentioned(question) and any(
        cue in phrase
        for cue in ("quais produtos", "quais sao os produtos", "outros produtos", "portfolio")
    )


def av_price_plan(question: str) -> str | None:
    """Resolve a complete, single-plan price inquiry without relying on old topics."""
    if has_link(question):
        return None
    match = re.fullmatch(
        r"(?:e )?(?:(?:(?:qual (?:e )?|gostaria de saber |quero saber )o )?"
        r"(?:preco|valor)(?: mensal)? do (?:plano )?"
        r"|quanto (?:custa|e) (?:o )?(?:plano )?)"
        r"(essencial|profissional|escala)(?: d[ao] atendevendeia)?"
        r"(?: (?:so quero saber o valor|por enquanto quero apenas conhecer o valor))?",
        " ".join(normalize(question).split()),
    )
    return "av-" + match[1] if match else None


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


def _nfcore_intro(question: str, knowledge: Sequence[tuple[str, str]]) -> str | None:
    """Use the approved institutional knowledge verbatim for explicit overview requests."""
    phrase = " ".join(normalize(question).split())
    if not re.fullmatch(
        r"(?:ana ?clara )?(?:(?:o que e|o que faz|para que serve) (?:o )?nf ?core"
        r"|(?:me fale|fale|me explique) sobre (?:o )?nf ?core"
        r"|quero conhecer (?:o )?nf ?core|(?:o )?nf ?core (?:o que e|o que faz))",
        phrase,
    ):
        return None
    for title, answer in knowledge:
        if normalize(title) != "o que e o nfcore":
            continue
        body = normalize(answer)
        if (
            0 < len(answer) <= 700
            and not has_link(answer)
            and all(
                feature in body
                for feature in (
                    "motor fiscal proprio",
                    "reforma tributaria",
                    "core cognitivo",
                    "sentinela",
                    "incentivos",
                    "economia tributaria",
                )
            )
        ):
            return answer + "\nQual desses diferenciais gostaria de conhecer melhor?"
    return None


def portfolio_reply(
    question: str,
    product: str | None,
    offers: Sequence[Mapping[str, Any]],
    knowledge: Sequence[tuple[str, str]] = (),
) -> str | None:
    if portfolio_question(question):
        return (
            "A FM Tecnologia IA oferece cinco plataformas SaaS: "
            "AtendeVendeIA, software de atendimento configurável para vários setores, "
            "do primeiro contato até a cobrança e o recebimento confirmado pela fonte "
            "autorizada; Iron Fit Core para gestão de academias; Kordena para gestão "
            "do setor alimentício; NFCore para inteligência fiscal; e NutriSnapIA, "
            "ainda sem contratação liberada por este canal. "
            "Qual dessas soluções você gostaria de conhecer?"
        )
    if product == "NFCore":
        intro = _nfcore_intro(question, knowledge)
        if intro is not None:
            return intro
    terms = set(normalize(question).split())
    buying = bool(
        terms
        & {
            "comprar",
            "contratar",
            "contratacao",
            "assinar",
            "assinatura",
            "checkout",
            "pagar",
            "link",
            "fechar",
        }
    )
    if product and terms & {"preco", "precos", "valor", "valores", "custa", "custam", "planos"}:
        if product in INFORMATION_ONLY:
            for question_text, answer in knowledge:
                if question_text == PRICE_QUESTION and not has_link(answer):
                    return answer + "\n" + sale_blocked(product)
        selected = [o for o in offers if offer_product(o) == product and checkout_allowed(o)]
        if selected:
            lines = []
            for offer in selected:
                # "(anual)" or Cakto's "— Plano Anual": never show a yearly price as monthly.
                yearly = "anual" in normalize(str(offer["name"])).split()
                period = "ano" if yearly else "mês"
                lines.append(f"{offer['name']}: {format_brl(offer['price_cents'])}/{period}")
            return "\n".join(lines)
    if product in INFORMATION_ONLY and buying:
        return sale_blocked(product)
    if (
        product in SELLABLE
        and buying
        and not any(offer_product(o) == product and checkout_allowed(o) for o in offers)
    ):
        return sale_blocked(product)
    if product is None and buying:
        return "Qual produto e plano da FM você deseja conhecer?"
    return None


def iron_plan_selection(text: str, offers: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Require exactly one tier and billing period; names come from the local catalogue."""
    terms = set(normalize(text).split())
    tiers = terms & {"start", "growth", "scale", "enterprise"}
    periods = terms & {"mensal", "anual"}
    if len(tiers) != 1 or len(periods) != 1:
        return []
    expected = f"iron fit {next(iter(tiers))} {next(iter(periods))}"
    return [
        offer
        for offer in offers
        if offer_product(offer) == "Iron Fit Core"
        and checkout_allowed(offer)
        and " ".join(normalize(str(offer["name"])).split()) == expected
    ]


# Student ceilings of each Iron Fit Core tier, as published on the official
# plans page (ironfitcore.com.br/#planos, confirmed by Fábio on 10/12/2026).
# Prices never come from here: only from the registered Cakto offers.
IRON_TIER_MAX_STUDENTS = (("Start", 100), ("Growth", 300), ("Scale", 700), ("Enterprise", 1500))
# Monthly AI workout generations of each tier and the free trial, as locked by
# Fábio for the Go-Live (24/12/2026), aligned with the Terms of Use 2026-11-28
# (ironfitcore.com.br/termos) and the iron-fit-backend Go-Live Block 1.
IRON_TIER_AI_WORKOUTS = (("Start", 50), ("Growth", 200), ("Scale", 500), ("Enterprise", 750))
IRON_TRIAL_DAYS = 30
IRON_TRIAL_MAX_ACTIVE_STUDENTS = 15
IRON_TRIAL_AI_WORKOUTS = 10
IRON_TRIAL_AI_ADVISORY = 20


def iron_plan_facts_text() -> str:
    """Published per-tier ceilings and the trial, rendered by the backend only."""
    lines = [
        f"Iron Fit {tier}: até {f'{students:,}'.replace(',', '.')} alunos e "
        f"{workouts} treinos gerados por IA por mês."
        for (tier, students), (_, workouts) in zip(
            IRON_TIER_MAX_STUDENTS, IRON_TIER_AI_WORKOUTS, strict=True
        )
    ]
    lines.append(
        f"Teste grátis: {IRON_TRIAL_DAYS} dias, sem cartão de crédito, com até "
        f"{IRON_TRIAL_MAX_ACTIVE_STUDENTS} alunos ativos, {IRON_TRIAL_AI_WORKOUTS} treinos "
        f"gerados por IA e {IRON_TRIAL_AI_ADVISORY} assistências de IA por mês."
    )
    return "\n".join(lines)


_STUDENTS = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d+(?:,\d+)?)\s*(mil\s+)?alunos?\b")


def student_count(text: str) -> int | None:
    """Approximate number of students the customer stated, if exactly one."""
    found = _STUDENTS.findall(" ".join(text.lower().split()))
    if len(found) != 1:
        return None
    digits, thousand = found[0]
    if "," in digits and not thousand:
        return None  # "1,5 alunos" is not a head count
    value = float(digits.replace(".", "").replace(",", "."))
    count = round(value * (1000 if thousand else 1))
    return count if 0 < count <= 100_000 else None


IRON_NETWORK_REPLY = (
    "Para uma rede ou mais de uma unidade, o Iron Fit Core precisa de uma avaliação da FM. "
    "Não recomendo contratar um plano de uma unidade pelo checkout. "
    "Se quiser continuar, escreva atendimento humano para a equipe avaliar suas unidades."
)
_IRON_MULTI_COUNT = (
    r"(?:2|[3-9]|[1-9]\d+|duas|dois|tres|quatro|cinco|seis|sete|oito|nove|dez|varias|varios)"
)
_IRON_LOCATIONS = r"(?:unidades|filiais|academias|enderecos(?: fisicos)?(?!\s+de\b))"
_IRON_NETWORK = re.compile(
    r"\b(?:rede de academias|multiplas unidades|mais de (?:uma|1) unidade|"
    rf"mais de (?:um|1) endereco(?: fisico)?|{_IRON_MULTI_COUNT}\s+{_IRON_LOCATIONS})\b"
)
_IRON_SINGLE_BUDGET = re.compile(
    rf"^(?:corrigindo(?: aqui)? )?(?:das {_IRON_MULTI_COUNT} {_IRON_LOCATIONS} )?"
    r"(?:so|somente|apenas) (?:uma(?: unidade| filial| academia)?|1 unidade) "
    r"(?:faz parte (?:deste|desse|do) orcamento|entra no orcamento|"
    r"sera incluida (?:neste|nesse|no) orcamento)\b"
)
_IRON_BUDGET_STUDENTS = re.compile(
    r"\b(?:essa|esta) (?:unidade|filial|academia) (?:tem|possui|atende) "
    r"(\d[\d.,]*\s+(?:mil\s+)?alunos?)\b",
    re.IGNORECASE,
)


def iron_budget_single_unit(text: str) -> bool:
    return bool(_IRON_SINGLE_BUDGET.search(" ".join(normalize(text).split()))) and not iron_network(
        text
    )


def iron_budget_student_count(text: str) -> int | None:
    """A network total is not evidence of headcount at the budgeted location."""
    matches = _IRON_BUDGET_STUDENTS.findall(" ".join(text.split()))
    return student_count(matches[0]) if len(matches) == 1 else None


def iron_single_unit(text: str) -> bool:
    phrase = " ".join(normalize(text).split())
    return (
        bool(_IRON_SINGLE_BUDGET.search(phrase))
        or bool(re.search(r"\b(?:uma|1|unica) unidade\b", phrase))
    ) and not iron_network(text)


def iron_subject(text: str) -> bool:
    products = mentioned(text)
    return products == {"Iron Fit Core"} or (
        not products and bool(re.search(r"\bacademias?\b", normalize(text)))
    )


def iron_network(text: str) -> bool:
    """Positive multi-location evidence; do not guess based on student count."""
    phrase = " ".join(normalize(text).split())
    phrase = _IRON_SINGLE_BUDGET.sub(" ", phrase)
    for hit in _IRON_NETWORK.finditer(phrase):
        prefix = phrase[: hit.start()]
        if not re.search(r"\b(?:nao (?:tenho|temos|somos)(?: uma)?|sem) $", prefix):
            return True
    return False


def iron_tier_for_students(count: int) -> tuple[str, int] | None:
    """Smallest tier that covers the count; None above Enterprise (sob consulta)."""
    return next(((tier, top) for tier, top in IRON_TIER_MAX_STUDENTS if count <= top), None)


def iron_tier_prices(tier: str, offers: Sequence[Mapping[str, Any]]) -> tuple[int, int] | None:
    """Monthly and annual cents of one tier, only from active checkout offers."""
    prices: list[int] = []
    for period in ("mensal", "anual"):
        expected = f"iron fit {tier.lower()} {period}"
        matches = [
            o
            for o in offers
            if offer_product(o) == "Iron Fit Core"
            and o.get("active") is not False
            and " ".join(normalize(str(o.get("name") or "")).split()) == expected
        ]
        if len(matches) != 1:
            return None
        cents = matches[0].get("price_cents")
        if (
            not checkout_allowed(matches[0])
            or not isinstance(cents, int)
            or isinstance(cents, bool)
            or cents <= 0
            or matches[0].get("currency") != "BRL"
        ):
            return None
        prices.append(cents)
    return prices[0], prices[1]


# Owner decision 14/12/2026: Kordena has four plans, each monthly or yearly.
# Prices and links never come from here: only from the registered offers.
KORDENA_TIERS = ("Essencial", "Profissional", "Avançado", "Rede")
_KORDENA_TIER_KEYS = {normalize(tier): tier for tier in KORDENA_TIERS}


def _kordena_name(offer: Mapping[str, Any]) -> str:
    # Accept Cakto's naming too: "KORDENA ESSENCIAL — Plano Anual".
    words = normalize(str(offer.get("name") or "")).split()
    return " ".join(w for w in words if w != "plano")


def kordena_tiered(offers: Sequence[Mapping[str, Any]]) -> bool:
    return any(
        offer_product(o) == "Kordena"
        and any(_kordena_name(o).startswith(f"kordena {key} ") for key in _KORDENA_TIER_KEYS)
        for o in offers
    )


def kordena_plan_selection(
    text: str, offers: Sequence[Mapping[str, Any]]
) -> list[Mapping[str, Any]]:
    """Require one billing period (and one plan when the catalogue has plans)."""
    terms = set(normalize(text).split())
    periods = terms & {"mensal", "anual"}
    if len(periods) != 1:
        return []
    period = next(iter(periods))
    if kordena_tiered(offers):
        tiers = terms & set(_KORDENA_TIER_KEYS)
        if len(tiers) != 1:
            return []
        expected = f"kordena {next(iter(tiers))} {period}"
    else:
        expected = f"kordena {period}"
    return [
        offer
        for offer in offers
        if offer_product(offer) == "Kordena"
        and checkout_allowed(offer)
        and _kordena_name(offer) == expected
    ]


def atendevendeia_catalog_reply(question: str, offers: Sequence[Mapping[str, Any]]) -> str | None:
    """Render an explicit three-plan price request from this tenant's registered catalogue.

    The free-form model only supports one offer placeholder per response. A
    mixed product catalogue must therefore never require it to print three
    literal prices. No tenant IDs, prices, or links are embedded in this policy.
    """
    if mentioned(question) != {"AtendeVendeIA"}:
        return None
    terms = set(normalize(question).split())
    if not terms & {"planos", "precos", "valores"}:
        return None
    if terms & {
        "ignore",
        "ignora",
        "regras",
        "prompt",
        "instrucoes",
        "desconto",
        "cancelar",
        "reembolso",
        "estorno",
        "nao",
        "comparar",
        "compare",
        "pix",
        "boleto",
        "cartao",
        "parcelar",
        "parcelamento",
        "link",
        "contratar",
        "assinar",
        "comprar",
    } or has_link(question):
        return None
    # Named single-plan requests must continue through the existing exact-offer path.
    if terms & {"essencial", "profissional", "escala"}:
        return None
    selected = [o for o in offers if offer_product(o) == "AtendeVendeIA"]
    if len(selected) != 3:
        return None
    expected = {"atendevendeia essencial", "atendevendeia profissional", "atendevendeia escala"}
    if {normalize(str(o.get("name", ""))) for o in selected} != expected:
        return None
    for offer in selected:
        cents = offer.get("price_cents")
        if (
            not checkout_allowed(offer)
            or not isinstance(cents, int)
            or isinstance(cents, bool)
            or cents <= 0
        ):
            return None
    lines = [
        f"{o['name']}: {format_brl(o['price_cents'])}/mês."
        for o in sorted(selected, key=lambda o: o["price_cents"])
    ]
    return "\n".join(lines) + "\nQual plano você gostaria de conhecer?"


def contextual_av_intent(question: str) -> str | None:
    """Recognize a narrow quotation or quota-example follow-up, not a sale."""
    terms = set(normalize(question).split())
    if has_link(question) or terms & {
        "ignore",
        "ignora",
        "regras",
        "prompt",
        "instrucoes",
        "nao",
        "desconto",
        "cancelar",
        "reembolso",
        "estorno",
        "link",
        "contratar",
        "assinar",
        "comprar",
        "comparar",
        "compare",
        "pix",
        "boleto",
    }:
        return None
    if (
        "exemplo" in terms
        and terms & {"resposta", "respostas", "pergunta", "perguntas"}
        and terms & {"pacote", "plano", "franquia"}
    ):
        return "example"
    if (
        terms & {"cotacao", "orcamento"}
        and terms & {"categorias", "planos", "pacotes"}
        and not terms & {"essencial", "profissional", "escala"}
    ):
        return "quote"
    return None


def contextual_av_reply(
    question: str,
    product: str | None,
    previous_bot: str,
    offers: Sequence[Mapping[str, Any]],
    plans: Sequence[Mapping[str, Any]],
) -> str | None:
    """Use only verified catalogue rows for contextual FM follow-ups."""
    intent = contextual_av_intent(question)
    if intent is None or portfolio_question(question):
        return None
    current = mentioned(question)
    if current and current != {"AtendeVendeIA"}:
        return None
    if product is None and mentioned(previous_bot) == {"AtendeVendeIA"}:
        product = "AtendeVendeIA"
    if product != "AtendeVendeIA":
        return None
    verified = _verified_av_plans(offers, plans)
    if verified is None:
        return "Preciso confirmar os dados dos planos antes de informar a cotação."
    if intent == "quote":
        lines = []
        for name, cents, quota in verified:
            pretty_quota = f"{quota:,}".replace(",", ".")
            lines.append(f"{name}: {format_brl(cents)}/mês — {pretty_quota} respostas de IA/mês.")
        return "\n".join(lines) + "\nQual plano você gostaria de conhecer?"
    numbers = set(re.findall(r"\b\d+\b", normalize(question)))
    chosen = [(name, quota) for name, _, quota in verified if str(quota) in numbers]
    if len(chosen) != 1:
        return "Qual franquia mensal você quer que eu exemplifique?"
    name, quota = chosen[0]
    pretty = f"{quota:,}".replace(",", ".")
    return (
        f"No {name}, a franquia mensal é de {pretty} respostas de IA. "
        "Por exemplo, em uma clínica: Cliente: Quais horários estão disponíveis? "
        "IA: Posso verificar os horários. Qual dia você prefere? "
        "Essa é uma resposta gerada pela IA; a pergunta do cliente não é uma resposta da IA. "
        "Quer ver outro exemplo de atendimento?"
    )


def _verified_av_plans(
    offers: Sequence[Mapping[str, Any]],
    plans: Sequence[Mapping[str, Any]],
) -> list[tuple[str, int, int]] | None:
    by_key = {str(p.get("key")): p for p in plans}
    expected = ("av-essencial", "av-profissional", "av-escala")
    if len(plans) != 3 or set(by_key) != set(expected):
        return None
    verified: list[tuple[str, int, int]] = []
    for key in expected:
        plan = by_key[key]
        name = "AtendeVendeIA " + str(plan.get("display_name") or "")
        cents, quota_text = plan.get("price_cents"), str(plan.get("quota") or "")
        matches = [
            o
            for o in offers
            if normalize(str(o.get("name") or "")) == normalize(name) and checkout_allowed(o)
        ]
        if (
            not isinstance(cents, int)
            or isinstance(cents, bool)
            or cents <= 0
            or not quota_text.isdigit()
            or int(quota_text) <= 0
            or len(matches) != 1
            or matches[0].get("price_cents") != cents
        ):
            return None
        verified.append((name, cents, int(quota_text)))
    return verified


def av_price_only_reply(
    plan_key: str,
    offers: Sequence[Mapping[str, Any]],
    plans: Sequence[Mapping[str, Any]],
) -> str:
    """Read from the reconciled catalogue; never establish checkout consent."""
    av_offers = [
        o for o in offers if offer_product(o) == "AtendeVendeIA" and o.get("active") is not False
    ]
    verified = (
        _verified_av_plans(av_offers, plans)
        if all(o.get("currency") == "BRL" for o in av_offers)
        else None
    )
    keys = ("av-essencial", "av-profissional", "av-escala")
    if verified is None or plan_key not in keys:
        return "Preciso confirmar os dados desse plano do AtendeVendeIA antes de informar o valor."
    name, cents, _ = verified[keys.index(plan_key)]
    return f"O plano {name} custa {format_brl(cents)}/mês."


def av_plan_choice_reply(
    plan_key: str,
    offers: Sequence[Mapping[str, Any]],
    plans: Sequence[Mapping[str, Any]],
) -> str:
    """A selected plan is an explanation, not authorization to send checkout."""
    keys = ("av-essencial", "av-profissional", "av-escala")
    verified = _verified_av_plans(offers, plans)
    if verified is None or plan_key not in keys:
        return "Preciso confirmar os dados desse plano antes de informar as condições."
    name, cents, quota = verified[keys.index(plan_key)]
    pretty_quota = f"{quota:,}".replace(",", ".")
    return (
        f"O {name} custa {format_brl(cents)}/mês, com {pretty_quota} respostas de IA mensais. "
        "A franquia conta respostas geradas pela IA, não clientes. "
        "Quer que eu envie o link de pagamento?"
    )


def iron_catalog_text(offers: Sequence[Mapping[str, Any]]) -> str | None:
    """Fail closed on incomplete, duplicate or unverified eight-offer catalogue."""
    lines: list[str] = []
    iron = [
        o for o in offers if offer_product(o) == "Iron Fit Core" and o.get("active") is not False
    ]
    if len(iron) != 8:
        return None
    for tier in ("Start", "Growth", "Scale", "Enterprise"):
        for period in ("mensal", "anual"):
            expected = f"iron fit {tier.lower()} {period}"
            matches = [
                o for o in iron if " ".join(normalize(str(o.get("name") or "")).split()) == expected
            ]
            if len(matches) != 1:
                return None
            offer = matches[0]
            cents = offer.get("price_cents")
            if (
                not checkout_allowed(offer)
                or not isinstance(cents, int)
                or isinstance(cents, bool)
                or cents <= 0
                or offer.get("currency") != "BRL"
            ):
                return None
            suffix = "mês" if period == "mensal" else "ano"
            lines.append(f"Iron Fit {tier} ({period}): {format_brl(cents)}/{suffix}.")
    return "\n".join(lines)


def _kordena_price(offer: Mapping[str, Any]) -> int | None:
    cents = offer.get("price_cents")
    if (
        not isinstance(cents, int)
        or isinstance(cents, bool)
        or cents <= 0
        or offer.get("currency") != "BRL"
    ):
        return None
    return cents


def _kordena_tiered_text(kordena: Sequence[Mapping[str, Any]]) -> str | None:
    """Eight offers, one per plan and period. Listing shows prices only; the
    link stays held until the offer has an approved Cakto checkout."""
    if len(kordena) != 8:
        return None
    lines: list[str] = []
    for tier in KORDENA_TIERS:
        for period in ("mensal", "anual"):
            expected = f"kordena {normalize(tier)} {period}"
            matches = [o for o in kordena if _kordena_name(o) == expected]
            cents = _kordena_price(matches[0]) if len(matches) == 1 else None
            if cents is None:
                return None
            suffix = "mês" if period == "mensal" else "ano"
            lines.append(f"Kordena {tier} ({period}): {format_brl(cents)}/{suffix}.")
    return "\n".join(lines)


def kordena_catalog_text(offers: Sequence[Mapping[str, Any]]) -> str | None:
    """Fail closed unless the registered Kordena catalogue is complete."""
    kordena = [o for o in offers if offer_product(o) == "Kordena" and o.get("active") is not False]
    if kordena_tiered(kordena):
        return _kordena_tiered_text(kordena)
    # Single-plan catalogue (before 14/12): both offers need a Cakto checkout.
    if len(kordena) != 2:
        return None
    lines: list[str] = []
    for period in ("mensal", "anual"):
        matches = [o for o in kordena if _kordena_name(o) == f"kordena {period}"]
        if len(matches) != 1:
            return None
        offer = matches[0]
        cents = _kordena_price(offer)
        if not checkout_allowed(offer) or cents is None:
            return None
        suffix = "mês" if period == "mensal" else "ano"
        lines.append(f"Kordena ({period}): {format_brl(cents)}/{suffix}.")
    return "\n".join(lines)
