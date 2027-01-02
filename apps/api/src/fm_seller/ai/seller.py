"""Vendedor IA: responde quem escreveu, dentro de limites que o modelo não consegue contornar.

Regras:
- preço, nome da oferta e link de pagamento só entram a partir do cadastro (placeholders);
  texto do modelo com URL ou valor em reais é recusado e a conversa vai para uma pessoa;
- pedido explícito de falar com pessoa, conversa sem ofertas ativas, IA desligada/indisponível
  ou excesso de respostas por hora transferem para uma pessoa;
- quem pediu para não ser contatado nunca recebe resposta;
- a resposta é enfileirada na mesma transação que marca a mensagem como tratada: no máximo uma.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg.types.json import Jsonb

from fm_seller.ai import commercial_authority as commercial
from fm_seller.ai import fm_knowledge, portfolio, usage
from fm_seller.ai.abbreviations import expand_abbreviations
from fm_seller.ai.fm_cognition import FmTurn, first_contact_greeting, resolve_registered_knowledge
from fm_seller.ai.fm_governance import booking_claim_without_receipt
from fm_seller.ai.fm_operational import (
    handle_fm_turn,
    institutional_scope,
    institutional_tenant,
    managed_web_site,
)
from fm_seller.ai.model import AiContext, AiModel, AiReply, InstitutionalPrimaryAiModel, OfferView
from fm_seller.ai.sales_quality import fm_consultative_reply, needs_contextual_answer
from fm_seller.ai.tenant_ai import PanelKeyFirstModel, saved_openai
from fm_seller.channels.manual_attendance import resume_expired
from fm_seller.channels.outbound import HANDOFF_MESSAGE, enqueue_photo, enqueue_text
from fm_seller.channels.pilot_greeting import (
    DEMO_PAGE,
    DEMO_VOLUME_QUESTION,
    demo_plan_listing_requested,
    demo_recommendation_requested,
    demo_requested_volume,
    greeting_only,
    pilot_contact,
)
from fm_seller.channels.social import identity_of
from fm_seller.channels.staff_handoff import enqueue_staff_handoff, retire_staff_inbound
from fm_seller.config import Settings
from fm_seller.contact_names import clean_name, first_name
from fm_seller.db import Conn, Database
from fm_seller.merchant.chat import handle_cart
from fm_seller.money import format_brl
from fm_seller.provisioning import trial
from fm_seller.provisioning.lifecycle import blocks_service
from fm_seller.recovery.optout import normalize
from fm_seller.security.crypto import SecretBox
from fm_seller.seller.photos import photo_reply
from fm_seller.services import audit

log = logging.getLogger("fm_seller.seller")
MAX_BOT_REPLIES_PER_HOUR = 10
# A real FM sales conversation easily passes 10 replies/hour (test 10/12/2026).
FM_INSTITUTIONAL_REPLIES_PER_HOUR = 40
# Only the single tenant/contact authorized for the FM pilot gets a longer consultative
# exchange. General SaaS tenants retain the original strict anti-abuse ceiling.
MAX_PILOT_DEMO_REPLIES_PER_HOUR = 40
HISTORY = 16  # preserve plan/link and recovery context across follow-up turns
_HUMAN_TARGET = (
    r"(?:(?:um|uma|o|a) )?(?:atendente(?: humano)?"
    r"(?! virtual| de ia| automatico| automatizada)|humano|humana|"
    r"pessoa(?: real)?|alguem(?: da equipe)?|gerente|responsavel)"
)
_HUMAN_REQUEST = re.compile(
    r"(?<!nao )\b(?:quero|gostaria|preciso|prefiro|desejo|posso) "
    r"(?:de )?(?:(?:falar|conversar|ser atendid[oa]) (?:com|por) )?" + _HUMAN_TARGET + r"\b"
)
_HUMAN_COMMAND = re.compile(
    r"^(?:(?:oi|ola|bom dia|boa tarde|boa noite|por favor) )*"
    r"(?:(?:falar|conversar) com |(?:pode )?(?:me )?"
    r"(?:passar|passe|passa|transferir|transfira|transfere|encaminhar|encaminhe|"
    r"chamar|chame) (?:(?:para|pra|com) )?)" + _HUMAN_TARGET + r"\b"
)
# A short confirmation still has to name human assistance. A bare "sim",
# product questions and refusals must never turn into a transfer.
_HUMAN_SHORT = re.compile(
    r"^(?:(?:sim|pode ser|por favor) )*"
    r"(?:(?:(?:quero|preciso de|gostaria de|prefiro) )?"
    r"(?:atendimento humano|atendimento com "
    + _HUMAN_TARGET
    + r")|"
    + _HUMAN_TARGET
    + r"|(?:pode|podem) me colocar com "
    + _HUMAN_TARGET
    + r")"
    r"(?: por favor)?$"
)
MODEL_RETRY_MESSAGE = "Só um instante, já te respondo."
KORDENA_PERIOD_QUESTION = "Qual periodicidade do Kordena você prefere: mensal ou anual?"
KORDENA_PLAN_QUESTION = (
    "Qual plano do Kordena você deseja (Essencial, Profissional, Avançado ou Rede) "
    "e qual periodicidade (mensal ou anual)?"
)
_KORDENA_PERIOD_QUESTION_NORM = normalize(KORDENA_PERIOD_QUESTION).strip("?!., ")
FM_TECHNICAL_FALLBACK = (
    "Não consegui consultar essa informação agora. "
    "Pode tentar novamente ou pedir atendimento humano?"
)
FM_CLARIFY_FALLBACK = "Estou aqui para ajudar. Pode me dizer um pouco mais sobre sua dúvida?"
_FORBIDDEN = re.compile(r"https?://|www\.|r\$|\breais\b|\bpix\b.*\bchave\b", re.IGNORECASE)
_PLACEHOLDER = re.compile(r"\{(oferta|preco|link)\}")
_LINK_IN_QUESTION = re.compile(
    r"(?:\b(?:enviar|mandar|passar)\s+(?:te\s+)?(?:o|este|esse)\s+\{link\}"
    r"|\b(?:posso|quer)\b[^.!?\n]{0,30}\{link\}|\{link\}\s*\?)",
    re.IGNORECASE,
)
_LINK_PROMISE = re.compile(
    r"\b(?:vou|irei|vamos)\s+(?:te\s+)?(?:enviar|mandar|passar)\s+o\s+link\b|\bte\s+(?:envio|mando|passo)\s+o\s+link\b",
    re.IGNORECASE,
)
# Qualquer oferta de envio de link ("posso te enviar o link", "quer que eu envie o link?").
_LINK_OFFER = re.compile(
    r"\b(?:enviar|envie|envio|mandar|mande|mando|passar|passe|passo)\s+(?:te\s+)?"
    r"(?:o\s+)?link\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"[^.!?\n]+")
_PERIOD_WORDS = {
    "mensal": re.compile(r"\b(?:anual|anuais|por ano|ao ano)\b|/\s*ano\b", re.IGNORECASE),
    "anual": re.compile(r"\b(?:mensal|mensais|por m[eê]s|ao m[eê]s)\b|/\s*m[eê]s\b", re.IGNORECASE),
}
_OFFER_PERIOD = re.compile(r"\((mensal|anual)\)", re.IGNORECASE)


def _https(url: object) -> bool:
    return isinstance(url, str) and url.strip().startswith("https://")


def _price_misattributed(raw: str, offer_name: str) -> bool:
    """True quando {preco} aparece mais de uma vez ou na mesma frase do outro período.

    Cada resposta carrega um único offer_id, então um segundo {preco} (por exemplo,
    "R$ 297/mês ou a anual por {preco}") repetiria o valor do plano errado.
    """
    if raw.count("{preco}") > 1:
        return True
    period = _OFFER_PERIOD.search(offer_name)
    if period is None:
        return False
    other = _PERIOD_WORDS[period.group(1).lower()]
    return any(
        "{preco}" in sentence and other.search(sentence) for sentence in _SENTENCE.findall(raw)
    )


@dataclass
class SellerStats:
    conversations: int = 0
    replied: int = 0
    handoffs: int = 0
    ignored: int = 0


def asks_for_human(text: str) -> bool:
    norm = " ".join(normalize(text).split())
    return bool(
        _HUMAN_SHORT.fullmatch(norm) or _HUMAN_REQUEST.search(norm) or _HUMAN_COMMAND.match(norm)
    )


_STOP = frozenset(
    [
        "como",
        "qual",
        "quais",
        "para",
        "pelo",
        "pela",
        "pelos",
        "pelas",
        "isso",
        "essa",
        "esse",
        "esta",
        "este",
        "aqui",
        "sobre",
        "quero",
        "preciso",
        "gostaria",
        "saber",
        "posso",
        "pode",
        "podem",
        "fazer",
        "voces",
        "voce",
        "seu",
        "sua",
        "meu",
        "minha",
        "tem",
        "tenho",
        "ter",
        "uma",
        "uns",
        "umas",
        "dos",
        "das",
        "nos",
        "nas",
        "que",
        "com",
        "por",
        "mais",
        "muito",
        "ola",
        "bom",
        "dia",
        "tarde",
        "noite",
    ]
)


# Como o cliente se refere ao produto ("o que ela faz?", "o que o sistema faz?"): todas as
# formas contam como a mesma palavra de conteúdo, senão a pergunta cadastrada não casa.
_PRODUCT_ALIASES = frozenset(
    ["ela", "ele", "atendevendeia", "anaclara", "sistema", "ferramenta", "plataforma", "produto"]
)
_SHORT_CONTENT = frozenset(["faz"])


def _content_words(text: str) -> set[str]:
    words: set[str] = set()
    for w in normalize(text).split():
        if w in _PRODUCT_ALIASES:
            words.add("produto")
        elif (len(w) >= 4 or w in _SHORT_CONTENT) and w not in _STOP:
            words.add(w)
    return words


DEMO_MESSAGES_CLARIFICATION = (
    "Entendi. A franquia dos planos conta respostas de IA, não "
    "mensagens recebidas. Aproximadamente quantas dessas mensagens "
    "você gostaria que a IA respondesse por mês?"
)
# "Todas", "todas elas", "sim"...: o cliente confirma que quer a IA respondendo o volume que
# ele mesmo já informou antes.
_ALL_OF_THEM = frozenset(
    [
        "todas",
        "todos",
        "tudo",
        "todas elas",
        "todos eles",
        "todas essas",
        "todas as mensagens",
        "sim",
        "sim todas",
        "isso",
        "isso mesmo",
        "exatamente",
        "pode ser",
    ]
)


def asked_for_volume(previous_bot: str) -> bool:
    """A mensagem anterior do bot terminou pedindo o volume mensal de respostas de IA.

    O modelo também faz essa pergunta (com outras palavras) ao explicar os planos; um "1500"
    em seguida é a resposta, não uma conversa nova.
    """
    if previous_bot in (DEMO_VOLUME_QUESTION, DEMO_MESSAGES_CLARIFICATION):
        return True
    tail = normalize(previous_bot)[-90:]
    return bool(re.search(r"quantas respostas de ia .{0,40}por mes$", tail))


def knowledge_reply(question: str, items: Sequence[tuple[str, str]]) -> str | None:
    """Resposta sem modelo quando a pergunta do cliente é praticamente uma pergunta cadastrada.

    Exige que ao menos 2 palavras de conteúdo coincidam e que a maior parte das palavras da
    pergunta cadastrada apareça na do cliente. Se houver dúvida ou empate, devolve None e o
    modelo (que também recebe a base) decide. O texto vem do cadastro do cliente.
    """
    exact = fm_knowledge.exact_registered_answer(question, items)
    if exact is not None:
        return exact
    asked = _content_words(question)
    if len(asked) < 2:
        return None
    scored: list[tuple[float, int, str]] = []
    for stored_q, answer in items:
        words = _content_words(stored_q)
        shared = len(words & asked)
        if len(words) < 2 or shared < 2 or not answer.strip():
            continue
        coverage = shared / len(words)
        if coverage >= 0.7:
            scored.append((coverage, shared, answer.strip()))
    if not scored:
        return None
    scored.sort(reverse=True)
    if len(scored) > 1 and scored[0][:2] == scored[1][:2] and scored[0][2] != scored[1][2]:
        return None  # empate entre respostas diferentes: deixa o modelo decidir
    return scored[0][2] if len(scored[0][2]) <= 700 else None


def render_reply(reply: AiReply, offers: dict[str, tuple[str, str, str]]) -> str | None:
    """Preenche os placeholders com dados do cadastro. None = resposta inválida (recusada)."""
    raw = reply.text.strip()
    if not raw or len(raw) > 1000 or _FORBIDDEN.search(raw):
        return None
    if _LINK_IN_QUESTION.search(raw):
        return None  # {link} no meio de uma pergunta ("Posso te enviar o <url>?"): frase quebrada
    if _LINK_PROMISE.search(raw) and "{link}" not in raw:
        return None  # prometeu enviar o link sem anexá-lo: nunca vai para o cliente
    if "{" in _PLACEHOLDER.sub("", raw) or "}" in _PLACEHOLDER.sub("", raw):
        return None  # marcador desconhecido ou chave solta: nunca vai para o cliente
    if _LINK_OFFER.search(_PLACEHOLDER.sub("", raw)) and not (
        _https(offers[reply.offer_id][2])
        if reply.offer_id in offers
        else any(_https(entry[2]) for entry in offers.values())
    ):
        return None  # ofereceu link sem link de pagamento cadastrado: promessa vazia
    if _PLACEHOLDER.search(raw):
        if reply.offer_id is None or reply.offer_id not in offers:
            return None
        name, price, link = offers[reply.offer_id]
        if "{link}" in raw and not _https(link):
            return None
        if _price_misattributed(raw, name):
            return None
        values = {"oferta": name, "preco": price, "link": f"\n{link}\n"}
        raw = _PLACEHOLDER.sub(lambda m: values[m.group(1)], raw)
        # Link sempre sozinho na linha: pontuação colada a ele quebra o toque no WhatsApp.
        raw = re.sub(r"\n[ \t]*[!.,;:)]+[ \t]*(?=\n|$)", "", raw)
        raw = re.sub(r"[ \t]*\n[ \t]*", "\n", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw).strip()
    return raw


def catalog_offer_reply(
    question: str, offer_rows: Sequence[Mapping[str, Any]], *, demo: bool
) -> str | None:
    """Zero-model answer only for one unambiguous named, registered offer.

    The customer's text selects intent, never a price or URL. Ambiguous, unsupported
    or invalid catalogue data falls through to the governed model.
    """
    phrase = normalize(question)
    terms = set(phrase.split())
    price = bool(terms & {"preco", "precos", "valor", "valores", "custa", "custam"})
    details = bool(terms & {"link", "pagina", "site"})
    if not (price or details):
        return None
    matched = [
        offer
        for offer in offer_rows
        if isinstance(offer["name"], str)
        and len(name := normalize(offer["name"])) >= 4
        and re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", phrase)
    ]
    if len(matched) != 1:
        return None
    offer = matched[0]
    name, cents, url = offer["name"], offer["price_cents"], offer["payment_url"]
    if not isinstance(cents, int) or isinstance(cents, bool) or cents < 0:
        return None
    if price:
        answer = (
            f"{name} custa {format_brl(cents)} por mês. Posso explicar os detalhes."
            if demo
            else f"{name} custa {format_brl(cents)}. Quer que eu envie o link?"
        )
    else:
        if not isinstance(url, str) or not url.startswith("https://"):
            return None
        answer = (
            f"Detalhes e demonstração de {name}: {url}"
            if demo
            else f"Aqui está o link cadastrado para {name}: {url}"
        )
    return answer if len(answer) <= (850 if demo else 1000) else None


def _demo_recommendation_line(offer: Mapping[str, Any]) -> str | None:
    """Reconstruct the exact recommendation using only the approved plan row."""
    quota = str(offer.get("quota") or "")
    name, cents = offer.get("name"), offer.get("price_cents")
    if (
        not quota.isdigit()
        or int(quota) <= 0
        or not isinstance(name, str)
        or not name.strip()
        or not isinstance(cents, int)
        or isinstance(cents, bool)
        or cents <= 0
    ):
        return None
    formatted_quota = f"{int(quota):,}".replace(",", ".")
    return (
        f"Pelo volume informado, recomendo {name}: {format_brl(cents)}/mês, "
        f"com até {formatted_quota} respostas de IA mensais. "
        "Quer conhecer os detalhes ou já posso te enviar o link de pagamento?"
    )


def demo_plan_details_reply(
    question: str, previous_bot: str, offer_rows: Sequence[Mapping[str, Any]]
) -> str | None:
    """Continue the *same* approved commercial conversation without model speculation.

    A short "Quero" is not a new purchase instruction; it is contextual only
    after our exact plan recommendation or catalogue price explanation.
    """
    phrase = normalize(question).strip("?!., ")
    affirmative = phrase in {
        "quero",
        "sim",
        "sim quero",
        "quero sim",
        "quero conhecer",
        "quero entender",
        "entender",
        "sim quero conhecer",
        "quero saber mais",
        "sim quero saber mais",
        "pode explicar",
        "me explica",
        "me explique",
        "pode",
        "claro",
        "gostaria",
    }
    terms = set(phrase.split())
    informational = bool(
        terms
        & {
            "funciona",
            "funcionalidades",
            "recursos",
            "beneficios",
            "detalhes",
            "explicar",
            "faz",
            "inclui",
            "franquia",
            "consumo",
            "limite",
            "limites",
            "contratar",
            "contratacao",
            "contabiliza",
            "contabilizado",
        }
    )
    if not affirmative and not informational:
        return None
    matching_previous: list[Mapping[str, Any]] = []
    for offer in offer_rows:
        recommended = _demo_recommendation_line(offer)
        cents, name = offer.get("price_cents"), offer.get("name")
        earlier_price = (
            f"{name} custa {format_brl(cents)} por mês. Posso explicar os detalhes."
            if isinstance(name, str) and isinstance(cents, int) and not isinstance(cents, bool)
            else None
        )
        quota = str(offer.get("quota") or "")
        if recommended and (
            previous_bot in (recommended, earlier_price)
            or (
                quota.isdigit()
                and previous_bot
                in {
                    _demo_detail_text(offer, kind)
                    for kind in ("overview", "features", "usage", "limits", "contract")
                }
            )
        ):
            matching_previous.append(offer)
    named = [
        offer
        for offer in offer_rows
        if isinstance(offer.get("name"), str)
        and re.search(rf"(?<![a-z0-9]){re.escape(normalize(offer['name']))}(?![a-z0-9])", phrase)
    ]
    if affirmative:
        if len(matching_previous) != 1:
            return None
        selected = matching_previous[0]
    elif len(named) == 1:
        selected = named[0]
    elif len(matching_previous) == 1:
        selected = matching_previous[0]
    else:
        return None
    if not _demo_recommendation_line(selected):
        return None
    category = "overview"
    if "nao" in terms and terms & {"faz", "inclui", "oferece", "permite"}:
        category = "limits"
    elif terms & {"consumo", "franquia", "contabiliza", "contabilizado", "limite", "limites"}:
        category = "usage"
    elif terms & {"contratar", "contratacao"}:
        category = "contract"
    elif "entender" in terms and not terms & {"faz", "inclui", "funcionalidades", "recursos"}:
        category = "usage"
    elif terms & {"faz", "inclui", "funcionalidades", "recursos", "funciona", "beneficios"}:
        category = "features"
    return _demo_detail_text(selected, category)


def _demo_detail_text(offer: Mapping[str, Any], category: str) -> str:
    """Only claims supported by the existing product modules and catalogue."""
    name = str(offer["name"])
    quota = f"{int(offer['quota']):,}".replace(",", ".")
    price = format_brl(offer["price_cents"])
    if category == "limits":
        return (
            f"O {name} não oferece respostas de IA ilimitadas: a franquia é de "
            f"{quota} por mês, compartilhada entre canais. "
            "Integrações dependem da configuração das conexões. "
            "O pagamento é feito por um link seguro e a equipe confirma a ativação da "
            f"sua conta. {_checkout_cta(name)}"
        )
    if category == "usage":
        return (
            f"No {name}, a franquia é de {quota} respostas de IA por mês, "
            "compartilhada entre canais. Não é ilimitada e os três planos "
            f"oferecem as mesmas funcionalidades. O valor é {price}/mês. "
            f"{_checkout_cta(name)}"
        )
    if category == "contract":
        return (
            f"O {name} custa {price}/mês para {quota} respostas de IA mensais. "
            f"{_checkout_cta(name)}"
        )
    if category == "features":
        return (
            "O AtendeVendeIA reúne Vendedor IA para responder clientes, "
            "painel de Conversas e recursos de Recuperação e Relatórios, "
            "conforme as conexões configuradas. Os três planos têm as mesmas "
            f"funcionalidades; no {name}, são {quota} respostas de IA/mês, "
            f"por {price}/mês. Quer entender a franquia ou já posso te enviar o "
            "link de pagamento?"
        )
    return (
        f"Claro! O {name} oferece Vendedor IA para atendimento, painel de "
        "Conversas e recursos de Recuperação e Relatórios, conforme as conexões "
        f"configuradas. Inclui {quota} respostas de IA por mês, compartilhadas "
        f"entre canais, por {price}/mês. Não são respostas ilimitadas. "
        "Para contratar, o pagamento é feito por um link seguro e a equipe confirma a "
        f"ativação da sua conta. Detalhes: {DEMO_PAGE}. O que gostaria de saber primeiro?"
    )


DEMO_SAFE_FALLBACK = (
    "Posso te ajudar a escolher o plano e já te envio o link de pagamento. "
    "Quantas respostas de IA você espera usar por mês, ou qual plano prefere: "
    "Essencial, Profissional ou Escala?"
)


def _checkout_cta(name: str) -> str:
    return f"Posso te enviar o link de pagamento do {name}?"


def _demo_checkout_text(offer: Mapping[str, Any]) -> str | None:
    """Fechamento: plano, preço e o link de pagamento cadastrado para ele (nunca do modelo)."""
    url = offer.get("checkout_url")
    quota = str(offer.get("quota") or "")
    name, cents = offer.get("name"), offer.get("price_cents")
    if (
        not isinstance(url, str)
        or not url.startswith("https://")
        or not quota.isdigit()
        or not isinstance(name, str)
        or not isinstance(cents, int)
        or isinstance(cents, bool)
    ):
        return None
    formatted_quota = f"{int(quota):,}".replace(",", ".")
    return (
        f"Perfeito! O {name} custa {format_brl(cents)}/mês, com {formatted_quota} respostas "
        f"de IA por mês. Para contratar, faça o pagamento neste link seguro:\n{url}\n\n"
        "Quando o pagamento for confirmado, a equipe da FM Tecnologia IA ativa a sua conta. "
        "Se preferir outro plano, é só me dizer."
    )


_BUY_VERBS = frozenset(
    ["contratar", "assinar", "fechar", "comprar", "adquirir", "pagar", "contrato", "assino", "pago"]
)
_BUY_SUBJECTS = frozenset(
    ["quero", "vou", "gostaria", "queria", "desejo", "preciso", "posso", "como", "bora", "topo"]
)
_LIKED_WORDS = frozenset(
    ["gostei", "curti", "interessei", "interessante", "adorei", "amei", "legal", "show"]
)
_SEND_VERBS = frozenset(["manda", "mande", "mandar", "envia", "envie", "enviar", "passa", "passe"])
_CHOOSE_PLAN = frozenset(
    [
        "pode ser esse",
        "pode ser",
        "esse",
        "esse mesmo",
        "quero esse",
        "vou levar",
        "fechado",
        "pode ser esse mesmo",
        "esse ai",
        "beleza",
        "vamos nesse",
        "bora",
    ]
)
_CHECKOUT_YES = frozenset(
    [
        "sim",
        "quero",
        "pode",
        "pode sim",
        "pode mandar",
        "manda",
        "mande",
        "claro",
        "bora",
        "ok",
        "isso",
        "fechado",
        "sim pode",
        "sim quero",
        "quero sim",
    ]
)


def demo_close_sale_reply(
    question: str, previous_bot: str, offer_rows: Sequence[Mapping[str, Any]]
) -> str | None:
    """Leva a conversa até o link de pagamento do plano escolhido, sem modelo e sem pessoa.

    Dispara com intenção de compra ("quero contratar o Escala", "manda o link"), ou com um
    "sim" logo depois de a AnaClara oferecer o link. O plano vem do que o cliente citou ou do
    plano de que a AnaClara vinha falando; sem plano definido, ela pergunta qual.
    """
    phrase = normalize(question).strip()
    words = set(phrase.split())
    wants = bool(
        (words & _BUY_VERBS and words & _BUY_SUBJECTS) or (words & _SEND_VERBS and "link" in words)
    )
    prev_norm = normalize(previous_bot)
    offered_link = "enviar o link" in prev_norm
    recommended = any(k in prev_norm for k in ("recomendo", "e o ideal", "plano ideal"))
    short = phrase.strip("?!., ")
    said_yes = (offered_link and short in _CHECKOUT_YES) or (
        (offered_link or recommended) and short in _CHOOSE_PLAN
    )

    def mentioned(text: str) -> list[Mapping[str, Any]]:
        return [
            o
            for o in offer_rows
            if isinstance(o.get("name"), str)
            and re.search(rf"(?<![a-z0-9]){re.escape(normalize(o['name']))}(?![a-z0-9])", text)
        ]

    if not wants and not said_yes:
        liked = mentioned(phrase) if words & _LIKED_WORDS else []
        if len(liked) == 1 and "?" not in question:
            o = liked[0]
            quota = str(o.get("quota") or "")
            cents = o.get("price_cents")
            if quota.isdigit() and isinstance(cents, int) and not isinstance(cents, bool):
                pretty = f"{int(quota):,}".replace(",", ".")
                return (
                    f"Que bom que gostou! O {o['name']} custa {format_brl(cents)}/mês, com "
                    f"{pretty} respostas de IA por mês. " + _checkout_cta(str(o["name"]))
                )
        return None

    chosen = mentioned(phrase)
    if len(chosen) != 1:
        chosen = mentioned(prev_norm)
    if len(chosen) == 1:
        return _demo_checkout_text(chosen[0])
    names = [str(o["name"]) for o in offer_rows if isinstance(o.get("name"), str)]
    if len(names) == 3:
        return (
            f"Ótimo! Qual plano você prefere: {names[0]}, {names[1]} ou {names[2]}? "
            "Se quiser, me diga quantas respostas de IA espera por mês que eu indico o ideal."
        )
    return None


_CHOOSE_OFFER = frozenset(
    [
        "pode ser esse",
        "pode ser",
        "esse",
        "esse mesmo",
        "quero esse",
        "vou levar",
        "fechado",
        "bora",
    ]
)
_NAME_STOPWORDS = frozenset(
    ["de", "do", "da", "dos", "das", "o", "a", "os", "as", "e", "com", "para", "mensal", "plano"]
)
_NOT_A_CLOSE = frozenset(
    [
        "desconto",
        "descontos",
        "parcelar",
        "parcela",
        "parcelas",
        "frete",
        "prazo",
        "troca",
        "trocar",
        "garantia",
        "cupom",
        "negociar",
        "barato",
        "caro",
        "devolucao",
        "reembolso",
    ]
)


def _name_tokens(name: str) -> set[str]:
    return {w for w in normalize(name).split() if len(w) >= 3 and w not in _NAME_STOPWORDS}


_ASKS_TOTAL = re.compile(r"\b(valor total|total|quanto (?:fica|da|ficam)|fica quanto|quanto sai)\b")
_QUANTITY = re.compile(r"\b(\d{1,2})\s*(?:x\b|un\b|unidades?|kits?|vasos?|pecas?|itens?|produtos?)")
_QUANTITY_WORD = re.compile(r"\b(?:quero|vou querer|preciso de|levar|comprar)\s+(\d{1,2})\b")


def quantity_total_reply(
    question: str,
    customer_texts: Sequence[str],
    previous_bot: str,
    offer_rows: Sequence[Mapping[str, Any]],
) -> str | None:
    """Cliente comum: "valor total" de uma quantidade já dita, calculado do preço cadastrado.

    A conta sai só de preço do cadastro vezes a quantidade que o cliente escreveu. O link
    cadastrado é de uma unidade; por isso a resposta não promete que o link cobre o total.
    """
    phrase = normalize(question)
    if not _ASKS_TOTAL.search(phrase) or "http" in phrase:
        return None
    qty = 0
    for text in [question, *reversed(customer_texts)]:
        t = normalize(text)
        m = _QUANTITY.search(t) or _QUANTITY_WORD.search(t)
        if m and 2 <= int(m.group(1)) <= 99:
            qty = int(m.group(1))
            break
    if not qty:
        return None
    prev = normalize(previous_bot)
    named = [
        o
        for o in offer_rows
        if isinstance(o.get("name"), str)
        and isinstance(o.get("price_cents"), int)
        and not isinstance(o.get("price_cents"), bool)
        and (
            normalize(str(o["name"])) in prev
            or any(normalize(str(o["name"])) in normalize(t) for t in customer_texts)
            or _name_tokens(str(o["name"]))
            & set(normalize(" ".join([question, *customer_texts])).split())
        )
    ]
    if len(named) != 1:
        return None
    o = named[0]
    unit = int(o["price_cents"])
    return (
        f"{qty} x {o['name']} ({format_brl(unit)} cada) dá {format_brl(unit * qty)} no total. "
        "O link de pagamento que tenho é de 1 unidade; se quiser pagar tudo de uma vez, "
        "me diga e eu aviso a equipe para gerar o valor total."
    )


def close_sale_reply(
    question: str,
    previous_bot: str,
    offer_rows: Sequence[Mapping[str, Any]],
    *,
    strict_iron: bool = False,
    strict_kordena: bool = False,
) -> str | None:
    """Cliente comum: intenção clara de compra leva ao link cadastrado da oferta, sem modelo.

    A oferta vem do que o cliente citou (nome ou palavra do nome), da que a atendente acabou de
    mencionar ou da única cadastrada. Preço e link saem só do cadastro. Em dúvida (várias ofertas,
    pergunta sobre desconto, prazo, troca etc.) devolve None e o modelo conduz a conversa.
    """
    phrase = normalize(question).strip()
    words = set(phrase.split())
    if words & _NOT_A_CLOSE or words & {"ignore", "ignora", "regras", "instrucoes", "prompt"}:
        return None
    if "http" in phrase or "www" in phrase:
        return None
    prev = normalize(previous_bot)
    short = phrase.strip("?!., ")
    wants = bool(
        (words & _BUY_VERBS and words & _BUY_SUBJECTS)
        or (words & _SEND_VERBS and "link" in words)
        or "vou levar" in phrase
        or "quero esse" in phrase
        or ((strict_iron or strict_kordena) and "link" in words)
    )
    offered = "enviar o link" in prev or "envie o link" in prev
    # Bare period answer to the delivered Kordena checkout clarification.
    kordena_period = (
        strict_kordena
        and _KORDENA_PERIOD_QUESTION_NORM in prev
        and short in {"mensal", "anual", "o mensal", "o anual", "plano mensal", "plano anual"}
    )
    if kordena_period:
        wants = True
    if not wants and not (offered and short in _CHECKOUT_YES | _CHOOSE_OFFER):
        return None
    usable = [
        o
        for o in offer_rows
        if isinstance(o.get("name"), str)
        and isinstance(o.get("payment_url"), str)
        and str(o["payment_url"]).startswith("https://")
        and isinstance(o.get("price_cents"), int)
        and not isinstance(o.get("price_cents"), bool)
    ]

    def pick(text: str) -> list[Mapping[str, Any]]:
        toks = set(text.split())
        exact = [o for o in usable if normalize(str(o["name"])) in text]
        if len(exact) == 1:
            return exact
        return [o for o in usable if _name_tokens(str(o["name"])) & toks]

    if strict_iron:
        usable = [o for o in usable if portfolio.checkout_allowed(o)]
        chosen = portfolio.iron_plan_selection(phrase, usable)
        if (
            not words & {"start", "growth", "scale", "enterprise", "mensal", "anual"}
            and offered
            and short in _CHECKOUT_YES | _CHOOSE_OFFER
        ):
            chosen = portfolio.iron_plan_selection(prev, usable)
    elif strict_kordena:
        usable = [o for o in usable if portfolio.checkout_allowed(o)]
        chosen = portfolio.kordena_plan_selection(phrase, usable)
        if not words & {"mensal", "anual"} and offered and short in _CHECKOUT_YES | _CHOOSE_OFFER:
            chosen = portfolio.kordena_plan_selection(prev, usable)
    else:
        chosen = pick(phrase)
        if len(chosen) != 1:
            chosen = pick(prev)
        if len(chosen) != 1 and len(usable) == 1:
            chosen = usable
    if len(chosen) == 1:
        o = chosen[0]
        return (
            f"Perfeito! {o['name']} custa {format_brl(o['price_cents'])}. "
            f"Para finalizar, use este link seguro:\n{o['payment_url']}\n\n"
            "Qualquer dúvida antes de pagar, é só me chamar."
        )
    if strict_iron:
        return (
            "Qual plano do Iron Fit você deseja (Start, Growth, Scale ou Enterprise) "
            "e qual periodicidade (mensal ou anual)?"
        )
    if strict_kordena:
        if not usable:
            return portfolio.sale_blocked("Kordena")
        if portfolio.kordena_tiered(usable):
            return KORDENA_PLAN_QUESTION
        return KORDENA_PERIOD_QUESTION
    names = [str(o["name"]) for o in usable]
    if len(names) >= 2:
        return "Ótimo! Qual você quer levar: " + ", ".join(names[:-1]) + f" ou {names[-1]}?"
    return None


def demo_verified_commercial_reply(question: str) -> str | None:
    """Answer narrow product/purchase intents from proven capabilities, never from model guesses.

    This is available only inside the authenticated single-contact FM demo path,
    after tenant, opt-out, subscription, trial, and reply-rate checks.
    """
    phrase = normalize(question)
    words = set(phrase.split())
    checkout_terms = {"link", "links", "pagamento", "pagamentos", "checkout", "pix", "cobranca"}
    sales_terms = {
        "vende",
        "vender",
        "venda",
        "vendas",
        "produto",
        "produtos",
        "oferta",
        "ofertas",
        "atende",
        "atender",
        "atendimento",
    }
    channel_terms = {"whatsapp", "facebook", "instagram", "messenger", "canais"}
    buying = (
        "vou fechar" in phrase
        or "quero fechar" in phrase
        or "quero contratar" in phrase
        or "quero assinar" in phrase
        or "vou pagar" in phrase
        or (
            bool(words & {"manda", "mande", "envia", "enviar", "passe", "passa"})
            and bool(words & {"link", "checkout"})
        )
    )
    if buying:
        return (
            "Entendi que você quer contratar o AtendeVendeIA! Me diga qual plano você "
            "prefere (Essencial, Profissional ou Escala) que eu te envio o link de "
            f"pagamento. Informações oficiais: {DEMO_PAGE}"
        )
    # O piloto bloqueia mensagens de saída que mencionam certos identificadores
    # financeiros, inclusive quando o modelo os usa em frases negativas. Responda
    # perguntas sobre essa modalidade com texto comercial aprovado e compatível
    # com o mesmo filtro, sem permitir que o LLM improvise dados de cobrança.
    if "pix" in words or (
        bool(words & {"pagamento", "pagamentos", "cobranca", "cobrancas", "checkout"})
        and bool(words & {"como", "funciona", "funcionar", "via", "aceita", "receber"})
    ):
        return (
            "Sim: o AtendeVendeIA conduz o atendimento do seu negócio até a "
            "cobrança configurada, inclusive por transferência instantânea "
            "quando essa modalidade estiver integrada. Com o pagamento "
            "integrado e configurado, ele confirma o recebimento pela fonte "
            "autorizada, nunca pela afirmação do cliente; sem integração, "
            "não há confirmação automática para prometer. Quer que eu "
            "explique como essa cobrança entra no seu fluxo?"
        )
    payment_question = bool(words & checkout_terms) and bool(
        words & (sales_terms | {"gera", "gerar", "cria", "criar", "receber", "pagar"})
    )
    feature_question = bool(words & (sales_terms | channel_terms)) and bool(
        words
        & {
            "faz",
            "fazer",
            "funciona",
            "funcionalidade",
            "funcionalidades",
            "oferece",
            "permite",
            "consegue",
            "pode",
            "vai",
            "gera",
            "gerar",
            "vender",
            "vende",
            "venda",
            "vendas",
            "atende",
            "atender",
            "alem",
            "cadastrados",
            "cadastrar",
            "cadastro",
            "produto",
            "produtos",
            "facebook",
            "instagram",
            "messenger",
            "canais",
        }
    )
    if payment_question:
        return (
            "Sim. O AtendeVendeIA atende seus clientes, apresenta as ofertas "
            "cadastradas e conduz a conversa até a cobrança configurada, "
            "com links de pagamento cadastrados das ofertas configuradas. "
            "Com o pagamento integrado e configurado, ele confirma o recebimento pela fonte "
            "autorizada; sem integração, o pagamento fica pendente de "
            "conferência, sem confirmação automática prometida. O "
            "atendimento por WhatsApp, Messenger e Instagram depende das "
            "conexões habilitadas. Quer saber como cadastrar suas ofertas?"
        )
    if feature_question:
        return (
            "O AtendeVendeIA é o software de atendimento da FM, configurável "
            "para vários setores: atende dúvidas, apresenta produtos e "
            "ofertas cadastrados e conduz a conversa até a cobrança "
            "configurada e, com o pagamento integrado, o recebimento "
            "confirmado pela fonte autorizada. Também oferece Conversas, "
            "Recuperação e Relatórios. WhatsApp, Messenger do Facebook e "
            "Instagram dependem de conexão e configuração. Quer conhecer o "
            "fluxo de venda?"
        )
    return None


@dataclass(frozen=True)
class Proposal:
    """O que o vendedor faria com a conversa, sem efeito colateral (nada é gravado nem enviado).

    `failed` = o modelo não respondeu (rede, cota, formato); `kind` é "reply" ou "handoff".
    Usada pelo vendedor de verdade, pela avaliação (`ai-eval`) e pela tela "Testar conversa".
    """

    kind: str
    text: str = ""
    reason: str | None = None
    failed: bool = False
    tokens_in: int = 0
    tokens_out: int = 0


def propose(model: AiModel, ctx: AiContext, registry: dict[str, tuple[str, str, str]]) -> Proposal:
    """Chama o modelo e aplica as travas do sistema: só texto sem URL/valor livre, com os dados da
    oferta vindos do cadastro (`registry`: id -> nome, preço formatado, link)."""
    try:
        reply = model.reply(ctx)
    except Exception as exc:
        # Sem isto a transação voltaria e a mesma mensagem seria tentada para sempre, sem resposta.
        log.warning(
            "modelo falhou", extra={"ctx": {"erro": type(exc).__name__, "motivo": str(exc)[:120]}}
        )
        return Proposal("handoff", reason="erro_do_modelo", failed=True)
    if reply.handoff:
        return Proposal(
            "handoff",
            reason=reply.handoff_reason or "modelo_pediu",
            tokens_in=reply.tokens_in,
            tokens_out=reply.tokens_out,
        )

    def guarded_render(candidate: AiReply) -> str | None:
        if ctx.assisted_sale and "{link}" in candidate.text:
            return None
        if (ctx.fm_portfolio or ctx.fm_managed_web) and (
            booking_claim_without_receipt(candidate.text)
            or commercial.journey_denial(candidate.text)
            or commercial.sector_denial(candidate.text)
        ):
            return None
        if ctx.fm_portfolio and portfolio.has_link(candidate.text):
            return None
        return render_reply(candidate, registry)

    text = guarded_render(reply)
    tokens_in, tokens_out = reply.tokens_in, reply.tokens_out
    if text is None:
        # Uma segunda tentativa antes de entregar a conversa a uma pessoa: o texto barrado
        # costuma ser só um valor ou link escrito à mão pelo modelo.
        try:
            reply = model.reply(ctx)
        except Exception:
            return Proposal("handoff", reason="resposta_invalida", failed=False)
        tokens_in += reply.tokens_in
        tokens_out += reply.tokens_out
        text = None if reply.handoff else guarded_render(reply)
    if text is None:
        return Proposal(
            "handoff",
            reason="resposta_invalida",
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )
    return Proposal("reply", text=text, tokens_in=tokens_in, tokens_out=tokens_out)


def _handoff(
    conn: Conn, tenant_id: uuid.UUID, conv_id: uuid.UUID, reason: str, notify: bool
) -> None:
    conn.execute(
        "UPDATE conversations SET status = 'human', manual_pause_until=NULL, "
        "handoff_reason = %s WHERE id = %s",
        (reason, conv_id),
    )
    if notify:
        enqueue_text(conn, tenant_id, conv_id, "bot", HANDOFF_MESSAGE)


def run_ai_replies(
    db: Database,
    model: AiModel,
    *,
    now: datetime | None = None,
    limit: int = 50,
    pilot_settings: Settings | None = None,
    box: SecretBox | None = None,
) -> SellerStats:
    now = now or datetime.now(UTC)
    stats = SellerStats()
    resume_expired(db, now, limit)
    canonical = institutional_tenant(pilot_settings)
    with db.tx(system=True) as conn:
        pending = conn.execute(
            "SELECT DISTINCT m.tenant_id, m.conversation_id FROM messages m "
            "JOIN conversations cv ON cv.id = m.conversation_id "
            "WHERE m.direction = 'in' AND NOT m.handled AND cv.status = 'bot' "
            "AND NOT cv.personal_contact "
            "AND NOT EXISTS (SELECT 1 FROM staff_handoff_settings sh "
            "WHERE sh.tenant_id=cv.tenant_id AND sh.conversation_id=cv.id) "
            "AND NOT (cv.channel='web' AND cv.tenant_id IS NOT DISTINCT FROM %s::uuid) LIMIT %s",
            (canonical, limit),
        ).fetchall()
    for row in pending:
        try:
            with db.tx(tenant_id=row["tenant_id"]) as conn:
                outcome = _handle_conversation(
                    conn,
                    model,
                    row["tenant_id"],
                    row["conversation_id"],
                    now,
                    pilot_settings=pilot_settings,
                    box=box,
                )
        except Exception:
            log.exception(
                "erro no vendedor IA", extra={"ctx": {"conv": str(row["conversation_id"])}}
            )
            continue
        stats.conversations += 1
        setattr(stats, outcome, getattr(stats, outcome) + 1)
    return stats


def handle_conversation_now(
    db: Database,
    model: AiModel,
    tenant_id: uuid.UUID,
    conv_id: uuid.UUID,
    *,
    now: datetime | None = None,
    pilot_settings: Settings | None = None,
) -> str:
    """Processa UMA conversa já na hora, fora do ciclo do worker: usada pelo canal "web", que
    precisa devolver a resposta na própria requisição HTTP, não por fila. Mesma trava de linha
    (`FOR UPDATE SKIP LOCKED`) da `_handle_conversation`, então não corre com o worker nem com
    outra chamada concorrente desta função para a mesma conversa; se outro processo já pegou a
    linha, devolve "ignored" em vez de esperar."""
    with db.tx(tenant_id=tenant_id) as conn:
        return _handle_conversation(
            conn, model, tenant_id, conv_id, now or datetime.now(UTC), pilot_settings=pilot_settings
        )


def handle_institutional_web_now(
    conn: Conn, model: AiModel, cfg: Settings, tenant_id: uuid.UUID, conv_id: uuid.UUID
) -> str:
    """Web owns its transaction; never race the async seller or return an old reply."""
    if not institutional_scope(cfg, tenant_id, "web"):
        raise ValueError("institutional web scope required")
    return _handle_conversation(
        conn, model, tenant_id, conv_id, datetime.now(UTC), pilot_settings=cfg
    )


# Match complete turns only. Provider IDs change on every bot-to-bot exchange,
# and a repeated price question is still a valid customer request.
_FAREWELL = re.compile(
    r"(?:(?:muito )?obrigad[oa] |valeu )?"
    r"(?:ate mais(?: tarde)?|ate logo|ate breve|ate a proxima|tchau(?: tchau)?|adeus)"
    r"(?: (?:obrigad[oa]|valeu))?"
)
_AVAILABILITY = (
    r"(?:(?:quando|se) precisar(?: de ajuda)?(?: com o iron fit core)? )?"
    r"(?:estou|estamos|estarei|estaremos) (?:a disposicao|por aqui)"
    r"(?: para ajudar)?(?: com o iron fit core)?"
)
_SERVICE_GREETING = re.compile(
    r"(?:(?:oi|ola|bom dia|boa tarde|boa noite) )?"
    r"(?:como|em que) (?:posso|podemos) (?:te |lhe |o |a )?ajudar(?: hoje)?"
)
_COURTESY = re.compile(
    r"(?:muito )?obrigad[oa](?: pelo contato)?|agradecemos (?:o|seu|o seu) contato"
    r"|de nada|por nada|igualmente|valeu|" + _AVAILABILITY
)
_AWAY = re.compile(
    r"(?:no momento )?estamos (?:ausentes|fora do (?:nosso )?horario (?:de atendimento|comercial))"
    r"(?: (?:em breve retornaremos|retornaremos em breve|retornaremos assim que possivel))?"
)
_MENU = re.compile(
    r"(?:digite|tecle|pressione) \d{1,2} para (?:vendas|suporte|financeiro|atendimento)"
    r"(?: (?:ou )?(?:(?:digite|tecle|pressione) )?\d{1,2} para "
    r"(?:vendas|suporte|financeiro|atendimento)){1,8}"
)
_REACTIONS = re.compile(r"(?:[👍👋🙏😊🙂👏🤝❤✅][🏻-🏿]?\ufe0f?\s*){1,6}")
_NOT_NAMES = frozenset(
    [
        "preco",
        "valor",
        "pix",
        "link",
        "plano",
        "planos",
        "ajuda",
        "suporte",
        "orcamento",
        "contato",
        "sim",
        "nao",
        "quero",
        "horario",
        "desconto",
        "atendente",
        "humano",
        "cancelar",
        "vendas",
        "atendimento",
        "telefone",
        "mensalidade",
        "pagamento",
        "boleto",
        "compra",
        "comprar",
        "agendar",
        "teste",
        "demo",
        "duvida",
        "valores",
        "quanto",
        "quando",
        "como",
        "onde",
        "qual",
    ]
)


def _farewell_only(text: str) -> bool:
    """A closing, optionally addressed to one person, never a question."""
    if len(text) > 200 or "?" in text or "\uff1f" in text or asks_for_human(text):
        return False
    phrase = " ".join(normalize(text).split())
    if _FAREWELL.fullmatch(phrase):
        return True
    closing, comma, tail = text.partition(",")
    if comma and _FAREWELL.fullmatch(" ".join(normalize(closing).split())):
        name = tail.strip(" \t.!👋😊🙂🙏")
        if name.isalpha() and normalize(name) not in _NOT_NAMES:
            return True
    return bool(re.fullmatch(_FAREWELL.pattern + " " + _AVAILABILITY, phrase))


def _silent_whatsapp_turn(text: str) -> bool:
    if len(text) > 240 or asks_for_human(text):
        return False
    if _REACTIONS.fullmatch(text.strip()):
        return True
    phrase = " ".join(normalize(text).split())
    # Normalization strips symbols. Never mistake a price, a link or an extra
    # question for punctuation on an otherwise automatic message.
    if any(mark in text for mark in ("$", "@", "://", "¿")):
        return False
    if _SERVICE_GREETING.fullmatch(phrase):
        return True
    if "?" in text or "\uff1f" in text:
        return False
    return _farewell_only(text) or any(
        pattern.fullmatch(phrase) for pattern in (_COURTESY, _AWAY, _MENU)
    )


def merchant_cognition(cfg: Settings | None, tenant_id: uuid.UUID) -> bool:
    """Conta de cliente ligada no atendimento conversacional. A conta canônica da FM nunca entra, e
    "*" também deixa de fora as contas dos sites institucionais (Ana Clara fica como está)."""
    if cfg is None:
        return False
    raw = cfg.merchant_cognition_tenants.strip().lower()
    if not raw or str(tenant_id) == cfg.pilot_greeting_tenant_id:
        return False
    if raw == "*":
        return str(tenant_id) not in cfg.web_chat_tenant_map.values()
    return str(tenant_id) in {part.strip() for part in raw.split(",")}


def _handle_conversation(
    conn: Conn,
    model: AiModel,
    tenant_id: uuid.UUID,
    conv_id: uuid.UUID,
    now: datetime,
    *,
    pilot_settings: Settings | None = None,
    box: SecretBox | None = None,
) -> str:
    locked = conn.execute(
        "SELECT cv.status, EXISTS (SELECT 1 FROM conversations pv "
        "WHERE pv.tenant_id=cv.tenant_id AND pv.contact_id=cv.contact_id "
        "AND pv.personal_contact) AS personal_contact, cv.contact_id, cv.channel, "
        "ct.name, ct.phone, cc.external_id, cv.fm_commercial_context, "
        "cv.last_inbound_at, cv.manual_pause_until "
        "FROM conversations cv JOIN contacts ct ON ct.id = cv.contact_id "
        "LEFT JOIN contact_channels cc ON cc.contact_id = ct.id AND cc.channel = cv.channel "
        "WHERE cv.tenant_id = %s AND cv.id = %s FOR UPDATE OF cv SKIP LOCKED",
        (tenant_id, conv_id),
    ).fetchone()
    if locked is None or locked["status"] != "bot" or locked["personal_contact"]:
        return "ignored"
    # A recipient may have been assigned after the async worker selected this row.
    # Read the current assignment only after acquiring the conversation lock.
    if (
        locked["channel"] == "whatsapp"
        and conn.execute(
            "SELECT 1 FROM staff_handoff_settings WHERE tenant_id=%s AND conversation_id=%s",
            (tenant_id, conv_id),
        ).fetchone()
    ):
        retire_staff_inbound(conn, tenant_id, conv_id)
        return "ignored"
    identity = (
        locked["phone"]
        if locked["channel"] == "whatsapp"
        else identity_of(locked["channel"], locked["external_id"] or "")
    )
    inbound = conn.execute(
        "UPDATE messages SET handled = true WHERE tenant_id = %s AND conversation_id = %s "
        "AND direction = 'in' AND NOT handled RETURNING id, body, created_at",
        (tenant_id, conv_id),
    ).fetchall()
    # SQL UPDATE ... RETURNING has no row-order guarantee. The latest customer
    # request determines the reply when several incoming messages accumulated.
    inbound.sort(key=lambda row: (row["created_at"], str(row["id"])))
    if not inbound:
        return "ignored"
    pilot = locked["channel"] == "whatsapp" and pilot_contact(
        pilot_settings, tenant_id, locked["phone"]
    )
    demo = bool(pilot and pilot_settings and pilot_settings.pilot_demo_enabled)
    v2_scope = not pilot and institutional_scope(pilot_settings, tenant_id, locked["channel"])
    # Institutional identity comes from server configuration only: the
    # canonical FM tenant on WhatsApp, or the tenant the operator mapped to
    # the FM site ("fm:<tenant>") on the web chat. The legacy web tenant may
    # differ from the canonical tenant until the v2 mapping is reconciled;
    # either way AnaClara must not fall into the generic merchant seller,
    # whose buy-intent menu and free-form model denied the product journey
    # in the 01/01/2027 new-customer test.
    fm_web_site = bool(
        locked["channel"] == "web"
        and pilot_settings is not None
        and pilot_settings.web_chat_enabled
        and pilot_settings.web_chat_tenant_map.get("fm") == str(tenant_id)
    )
    fm_identity = bool(
        not demo
        and not pilot
        and pilot_settings is not None
        and (
            (
                locked["channel"] == "whatsapp"
                and str(tenant_id) == pilot_settings.pilot_greeting_tenant_id
            )
            or fm_web_site
        )
    )
    # Cliente do SaaS em modo conversacional: pula os atalhos por palavra abaixo. Opt-out, pedido
    # de atendente, limites, cadastro como única fonte de preço/link e isolamento seguem iguais.
    conversational = bool(
        not pilot
        and not demo
        and not fm_identity
        and not v2_scope
        and merchant_cognition(pilot_settings, tenant_id)
    )
    # The rows are already claimed under the conversation lock. Filter per message
    # so an automatic reply never hides another request or pauses the contact.
    if fm_identity or (v2_scope and locked["channel"] == "whatsapp"):
        inbound = [row for row in inbound if not _silent_whatsapp_turn(row["body"])]
        if not inbound:
            return "ignored"
    raw_inbound = tuple(dict(message) for message in inbound)
    # "vc", "msg", "q"...: as camadas sem modelo casam palavras exatas, então leem o texto com
    # as abreviações expandidas. A mensagem original segue guardada e é a que o modelo lê.
    for message in inbound:
        message["body"] = expand_abbreviations(message["body"])
    if pilot and not demo and (len(inbound) != 1 or not greeting_only(inbound[0]["body"])):
        _handoff(conn, tenant_id, conv_id, "piloto_somente_saudacao", notify=False)
        return "handoffs"
    if conn.execute(
        "SELECT 1 FROM suppressions WHERE tenant_id = %s AND identity = %s",
        (tenant_id, identity),
    ).fetchone():
        return "ignored"

    # Transaction lock serializes IA quota checks across workers for this tenant.
    # Unlike SELECT FOR UPDATE, it does not depend on UPDATE RLS of tenant_plans.
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
        (f"fmav:ai:quota:{tenant_id}",),
    )
    plan = conn.execute(
        "SELECT status FROM tenant_plans WHERE tenant_id = %s",
        (tenant_id,),
    ).fetchone()
    if plan is None or blocks_service(plan["status"]):
        _handoff(conn, tenant_id, conv_id, "assinatura_inativa", notify=False)
        return "handoffs"
    if trial.blocked(conn, tenant_id, now=now):
        _handoff(conn, tenant_id, conv_id, "trial_limit_or_expired", notify=False)
        return "handoffs"

    settings = conn.execute(
        "SELECT ai_enabled, ai_persona, timezone FROM tenant_settings WHERE tenant_id = %s",
        (tenant_id,),
    ).fetchone()
    if settings is None or (not settings["ai_enabled"] and not pilot):
        _handoff(conn, tenant_id, conv_id, "ia_desligada", notify=False)
        return "handoffs"
    portfolio_items = (
        tuple(
            (k["question"], k["answer"])
            for k in conn.execute(
                "SELECT question, answer FROM knowledge_items "
                "WHERE tenant_id = %s AND active ORDER BY created_at",
                (tenant_id,),
            ).fetchall()
        )
        if fm_identity or v2_scope
        else ()
    )
    if v2_scope:
        assert pilot_settings is not None
        panel = saved_openai(conn, box, tenant_id, pilot_settings)
        return handle_fm_turn(
            conn,
            PanelKeyFirstModel(panel, model) if panel is not None else model,
            pilot_settings,
            tenant_id,
            conv_id,
            locked,
            raw_inbound,
            portfolio_items,
            now=now,
            timezone=settings["timezone"],
            explicit_human=any(
                asks_for_human(row["body"]) and not commercial.product_staffing_request(row["body"])
                for row in inbound
            ),
            hourly_limit=FM_INSTITUTIONAL_REPLIES_PER_HOUR,
        )
    fm_portfolio = fm_identity and portfolio.enabled(portfolio_items)
    if any(
        asks_for_human(r["body"]) and not commercial.product_staffing_request(r["body"])
        for r in inbound
    ):
        _handoff(conn, tenant_id, conv_id, "pediu_atendente", notify=True)
        if pilot_settings is not None:
            enqueue_staff_handoff(conn, pilot_settings, tenant_id, conv_id, now)
        return "handoffs"
    recent = conn.execute(
        "SELECT count(*) AS c FROM messages WHERE conversation_id = %s AND direction = 'out' "
        "AND author = 'bot' AND status <> 'failed' AND created_at > %s",
        (conv_id, now - timedelta(hours=1)),
    ).fetchone()
    assert recent is not None
    hourly_ceiling = (
        MAX_PILOT_DEMO_REPLIES_PER_HOUR
        if (
            locked["channel"] == "whatsapp"
            and pilot_contact(pilot_settings, tenant_id, locked["phone"])
            and pilot_settings
            and pilot_settings.pilot_demo_enabled
        )
        else MAX_BOT_REPLIES_PER_HOUR
    )
    if recent["c"] >= hourly_ceiling:
        if fm_portfolio:
            # Preserve only newly claimed messages until the rolling window reopens.
            # Do not bypass the existing ceiling or reopen historical messages.
            conn.execute(
                "UPDATE messages SET handled=false WHERE tenant_id=%s AND conversation_id=%s "
                "AND direction='in' AND id=ANY(%s)",
                (tenant_id, conv_id, [row["id"] for row in inbound]),
            )
            return "ignored"
        _handoff(conn, tenant_id, conv_id, "limite_de_respostas", notify=False)
        return "handoffs"

    # Deterministic commercial truth before catalogue, generic close-sale
    # menu or free-form model: journey definition and first-reply physical
    # out-of-scope refusal, on WhatsApp legacy and the FM site chat alike.
    if fm_identity and len(inbound) == 1:
        previous_customer_rows = conn.execute(
            "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'in' "
            "AND id <> %s ORDER BY created_at DESC, id DESC LIMIT 8",
            (conv_id, inbound[-1]["id"]),
        ).fetchall()
        truth = commercial.institutional_truth_reply(
            inbound[-1]["body"], [row["body"] for row in previous_customer_rows]
        )
        if truth is not None:
            enqueue_text(conn, tenant_id, conv_id, "bot", truth.text)
            conn.execute("UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,))
            return "replied"

    # O piloto FM não usa ofertas fictícias nem cria checkout: somente os planos
    # vigentes do catálogo comercial canônico e a landing informativa pública.
    if demo:
        offer_rows = conn.execute(
            "SELECT key AS id, display_name AS name, "
            "('Franquia mensal de ' || (limits->>'ai_replies_per_month') || "
            "' respostas de IA, compartilhada nos canais. Contratação assistida.') AS description, "
            "price_monthly_cents AS price_cents, "
            "limits->>'ai_replies_per_month' AS quota FROM plans "
            "WHERE key IN ('av-essencial', 'av-profissional', 'av-escala') "
            "AND active AND price_monthly_cents > 0 ORDER BY phase"
        ).fetchall()
        if len(offer_rows) != 3:
            _handoff(conn, tenant_id, conv_id, "catalogo_fm_incompleto", notify=False)
            return "handoffs"
        paid = conn.execute(
            "SELECT name, payment_url FROM offers WHERE tenant_id = %s AND active "
            "AND payment_url LIKE 'https://%%'",
            (tenant_id,),
        ).fetchall()

        def _checkout_for(plan_key: str) -> str | None:
            suffix = plan_key.removeprefix("av-")
            found = [
                str(x["payment_url"])
                for x in paid
                if normalize(str(x["name"])).split()[-1:] == [suffix]
            ]
            return found[0] if len(found) == 1 else None

        offer_rows = [
            {**dict(o), "payment_url": DEMO_PAGE, "checkout_url": _checkout_for(str(o["id"]))}
            for o in offer_rows
        ]
    elif pilot:
        offer_rows = []
    else:
        offer_rows = conn.execute(
            "SELECT id, name, brand, category, description, price_cents, currency, "
            "payment_url FROM offers WHERE tenant_id = %s AND active ORDER BY created_at LIMIT 80",
            (tenant_id,),
        ).fetchall()
    if not offer_rows and not pilot and not fm_portfolio:
        _handoff(conn, tenant_id, conv_id, "sem_ofertas", notify=True)
        return "handoffs"
    # A multi-plan price table cannot be safely expressed using the model's
    # single-offer placeholder. Keep the renderer and all preceding guards.
    if not pilot and not demo and not conversational:
        listing = portfolio.atendevendeia_catalog_reply(inbound[-1]["body"], offer_rows)
        if listing is not None:
            enqueue_text(conn, tenant_id, conv_id, "bot", listing)
            conn.execute("UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,))
            return "replied"
    product = None
    previous_customer: list[str] = []
    fm_delivered_bot = ""
    delivered = False
    memory: Mapping[str, Any] = {}
    if fm_portfolio:
        texts = [row["body"] for row in inbound]
        greeting = portfolio.greeting_reply(texts)
        opening = portfolio.identity_reply(texts)
        if greeting is not None:
            prior_bot = conn.execute(
                "SELECT 1 FROM messages WHERE tenant_id=%s AND conversation_id=%s "
                "AND direction='out' AND author='bot' AND status<>'failed' LIMIT 1",
                (tenant_id, conv_id),
            ).fetchone()
            opening = (
                first_contact_greeting(greeting)
                if prior_bot is None
                else f"{greeting} Como posso te ajudar?"
            )
        if opening is not None:
            enqueue_text(conn, tenant_id, conv_id, "bot", opening)
            conn.execute("UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,))
            return "replied"
    # A precise current AV price request takes precedence over historical NFCore/Kordena
    # context. This is a read-only quote, not a plan selection or checkout consent.
    if fm_portfolio and len(inbound) == 1:
        plan_key = portfolio.av_price_plan(inbound[0]["body"])
        if plan_key is not None:
            plans = conn.execute(
                "SELECT key, display_name, price_monthly_cents AS price_cents, "
                "limits->>'ai_replies_per_month' AS quota FROM plans "
                "WHERE key IN ('av-essencial', 'av-profissional', 'av-escala') AND active"
            ).fetchall()
            price_answer = portfolio.av_price_only_reply(plan_key, offer_rows, plans)
            response_id = enqueue_text(conn, tenant_id, conv_id, "bot", price_answer)
            audit(
                conn,
                tenant_id=tenant_id,
                actor=None,
                action="fm.commercial.catalog_price",
                target=str(conv_id),
                detail={
                    "source": "catalogue",
                    "response_id": str(response_id),
                    "plan_key": plan_key,
                    "provider_calls": 0,
                },
            )
            conn.execute(
                "UPDATE conversations SET fm_commercial_context='{}'::jsonb, "
                "last_message_at=now() WHERE id=%s AND tenant_id=%s",
                (conv_id, tenant_id),
            )
            return "replied"
    if fm_portfolio:
        previous_customer_rows = conn.execute(
            "SELECT id, body FROM messages WHERE conversation_id = %s AND direction = 'in' "
            "AND id <> %s ORDER BY created_at DESC, id DESC LIMIT 16",
            (conv_id, inbound[-1]["id"]),
        ).fetchall()
        previous_customer = [h["body"] for h in previous_customer_rows]
        previous_out = conn.execute(
            "SELECT body, author, status FROM messages WHERE conversation_id=%s "
            "AND direction='out' ORDER BY created_at DESC, id DESC LIMIT 1",
            (conv_id,),
        ).fetchone()
        delivered = bool(
            previous_out
            and previous_out["author"] == "bot"
            and previous_out["status"] in ("sent", "delivered", "read")
        )
        previous_bot_text = str(previous_out["body"]) if delivered and previous_out else ""
        fm_delivered_bot = previous_bot_text
        memory = locked["fm_commercial_context"]
        product = commercial.contextual_product(
            inbound[-1]["body"],
            previous_bot_text,
            portfolio.select_product(inbound[-1]["body"], previous_customer),
            memory=memory,
        )
        offer_rows = [o for o in offer_rows if portfolio.checkout_allowed(o)]
        request = inbound[-1]["body"]
        scoped_checkout = (
            (product == "Iron Fit Core" or portfolio.iron_subject(request))
            and portfolio.iron_budget_single_unit(request)
            and bool(re.search(r"\b(?:link|checkout|contratar|comprar)\b", normalize(request)))
        )
        iron_followup = (
            product == "Iron Fit Core"
            and delivered
            and not portfolio.iron_single_unit(request)
            and bool(
                re.search(
                    r"\b(?:link|growth|scale|start|enterprise|plano|contratar|anual|mensal)\b",
                    normalize(request),
                )
            )
            and any(
                portfolio.iron_subject(text) and portfolio.iron_network(text)
                for text in previous_customer[:4]
            )
        )
        if (
            scoped_checkout
            or iron_followup
            or (
                (product == "Iron Fit Core" or portfolio.iron_subject(request))
                and portfolio.iron_network(request)
            )
        ):
            iron_scope_reply = (
                "Entendi que o orçamento é para uma unidade. Antes de enviar um link, "
                "a equipe da FM pode validar o plano para essa unidade."
                if scoped_checkout
                else portfolio.IRON_NETWORK_REPLY
            )
            enqueue_text(conn, tenant_id, conv_id, "bot", iron_scope_reply)
            conn.execute(
                "UPDATE conversations SET fm_commercial_context='{}'::jsonb, "
                "last_message_at=now() WHERE id=%s AND tenant_id=%s",
                (conv_id, tenant_id),
            )
            return "replied"
        decision = commercial.decide(
            inbound[-1]["body"],
            previous_customer,
            previous_bot_text,
            name=clean_name(locked["name"]),
            prior_bot_delivered=delivered,
            memory=memory,
            prior_consent_offer=bool(
                len(inbound) == 1
                and previous_customer_rows
                and memory.get("last_kind") == "development_offered"
                and memory.get("last_inbound_id") == str(previous_customer_rows[0]["id"])
            ),
        )
        if decision is not None:
            if decision.kind in ("plans_requested", "plan_selected"):
                plans = conn.execute(
                    "SELECT key, display_name, price_monthly_cents AS price_cents, "
                    "limits->>'ai_replies_per_month' AS quota FROM plans "
                    "WHERE key IN ('av-essencial', 'av-profissional', 'av-escala') AND active"
                ).fetchall()
                listing = (
                    portfolio.av_plan_choice_reply(decision.plan_key, offer_rows, plans)
                    if decision.plan_key is not None
                    else portfolio.contextual_av_reply(
                        "cotação dos planos", commercial.AV, previous_bot_text, offer_rows, plans
                    )
                )
                decision = replace(
                    decision, text=listing or "Preciso confirmar os dados dos planos."
                )
            projection = commercial.project_memory(memory, decision, str(inbound[-1]["id"]))
            conn.execute(
                "UPDATE conversations SET fm_commercial_context=%s, last_message_at=now() "
                "WHERE id=%s AND tenant_id=%s",
                (Jsonb(projection), conv_id, tenant_id),
            )
            supplied_name = clean_name(decision.supplied_name)
            if supplied_name:
                conn.execute(
                    "UPDATE contacts SET name=%s WHERE id=%s AND tenant_id=%s "
                    "AND (name IS NULL OR lower(trim(name)) IN "
                    "('','none','null','undefined','sem nome'))",
                    (supplied_name, locked["contact_id"], tenant_id),
                )
            enqueue_text(conn, tenant_id, conv_id, "bot", decision.text)
            if decision.handoff:
                _handoff(conn, tenant_id, conv_id, commercial.DEV_REASON, notify=False)
                audit(
                    conn,
                    tenant_id=tenant_id,
                    actor=None,
                    action="fm.commercial.development_requested",
                    target=str(conv_id),
                    detail={"authority": commercial.VERSION, "segment": decision.segment},
                )
                return "handoffs"
            return "replied"
        if portfolio.contextual_av_intent(inbound[-1]["body"]) is not None:
            plans = conn.execute(
                "SELECT key, display_name, price_monthly_cents AS price_cents, "
                "limits->>'ai_replies_per_month' AS quota FROM plans "
                "WHERE key IN ('av-essencial', 'av-profissional', 'av-escala') AND active"
            ).fetchall()
            contextual = portfolio.contextual_av_reply(
                inbound[-1]["body"],
                product,
                previous_bot_text,
                offer_rows,
                plans,
            )
            if contextual is not None:
                enqueue_text(conn, tenant_id, conv_id, "bot", contextual)
                conn.execute(
                    "UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,)
                )
                return "replied"
        selected_knowledge = portfolio.select_knowledge(portfolio_items, product)
        answer = portfolio.portfolio_reply(
            inbound[-1]["body"], product, offer_rows, selected_knowledge
        )
        if answer is not None and not booking_claim_without_receipt(answer):
            enqueue_text(conn, tenant_id, conv_id, "bot", answer)
            conn.execute("UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,))
            return "replied"
        if len(inbound) == 1:
            local = resolve_registered_knowledge(
                FmTurn(
                    institutional_authorized=True,
                    inbound_texts=(inbound[0]["body"],),
                    now_iso=now.isoformat(),
                    knowledge=portfolio_items,
                )
            )
            if local is not None:
                enqueue_text(conn, tenant_id, conv_id, "bot", local.governed.final_text)
                conn.execute(
                    "UPDATE conversations SET fm_commercial_context='{}'::jsonb, "
                    "last_message_at=now() WHERE id=%s AND tenant_id=%s",
                    (conv_id, tenant_id),
                )
                return "replied"
        if product is not None:
            offer_rows = [o for o in offer_rows if portfolio.offer_product(o) == product]

    # Persistent merchant cart. Deterministic prices, explicit delivery address
    # and authorization; no network or payment-side mutation in this transaction.
    # The FM demo and other social channels remain on their existing paths.
    if not demo and not pilot and not fm_portfolio and locked["channel"] == "whatsapp":
        last_cart_reply: str | None = None
        for message in inbound:
            reply = handle_cart(
                conn,
                tenant_id,
                conv_id,
                locked["name"] or "",
                locked["phone"] or "",
                message["body"],
                message["id"],
                offer_rows,
                box,
            )
            if reply is not None:
                last_cart_reply = reply
        if last_cart_reply is not None:
            enqueue_text(conn, tenant_id, conv_id, "bot", last_cart_reply)
            conn.execute("UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,))
            return "replied"
    # Authorized pilot only: a greeting must never depend on a free-form model
    # response, and recent inbound messages can be batched after manual resume.
    # Use the latest question without discarding the preceding messages from
    # the model history or relaxing opt-out/human/tenant checks above.
    pilot_question = inbound[-1]["body"] if demo else None
    if demo and pilot_question is not None and greeting_only(pilot_question):
        enqueue_text(
            conn,
            tenant_id,
            conv_id,
            "bot",
            "Olá! Sou a AnaClara, assistente virtual da FM Tecnologia IA. "
            "Como posso ajudar você com o AtendeVendeIA?",
        )
        conn.execute("UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,))
        return "replied"

    # A model reply has only one offer_id; never ask it to invent a three-plan price table.
    # This narrow FM pilot answer comes exclusively from the live canonical plan catalogue.
    if demo and pilot_question is not None and demo_plan_listing_requested(pilot_question):
        lines = [
            "Os planos do AtendeVendeIA têm as mesmas funcionalidades. "
            "O que muda é a franquia mensal:"
        ]
        for offer in offer_rows:
            quota = str(offer["quota"] or "")
            if not quota.isdigit() or int(quota) <= 0 or not offer["name"]:
                _handoff(conn, tenant_id, conv_id, "catalogo_fm_incompleto", notify=False)
                return "handoffs"
            pretty_quota = f"{int(quota):,}".replace(",", ".")
            lines.append(
                f"{offer['name']}: {format_brl(offer['price_cents'])}/mês, "
                f"{pretty_quota} respostas de IA por mês."
            )
        lines.append("Detalhes e demonstração: " + DEMO_PAGE)
        text = "\n".join(lines)
        if len(text) > 850:
            _handoff(conn, tenant_id, conv_id, "catalogo_fm_incompleto", notify=False)
            return "handoffs"
        enqueue_text(conn, tenant_id, conv_id, "bot", text)
        conn.execute("UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,))
        return "replied"
    if demo and pilot_question is not None:
        prev_bot = conn.execute(
            "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'out' "
            "AND author = 'bot' ORDER BY created_at DESC LIMIT 1",
            (conv_id,),
        ).fetchone()
        closing = demo_close_sale_reply(
            pilot_question, prev_bot["body"] if prev_bot else "", offer_rows
        )
        if closing is not None and len(closing) <= 850:
            enqueue_text(conn, tenant_id, conv_id, "bot", closing)
            conn.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,)
            )
            return "replied"
    # Small, deterministic qualification: don't hand off when the contact asks for
    # advice without first supplying the monthly usage needed to choose a tier.
    if demo and pilot_question is not None:
        question = pilot_question
        recommends = demo_recommendation_requested(question)
        stated_volume = demo_requested_volume(question)
        previous = conn.execute(
            "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'out' "
            "AND author = 'bot' ORDER BY created_at DESC LIMIT 1",
            (conv_id,),
        ).fetchone()
        answering_volume = bool(previous and asked_for_volume(previous["body"]))
        carried: int | None = None
        if (
            previous
            and previous["body"] == DEMO_MESSAGES_CLARIFICATION
            and normalize(question) in _ALL_OF_THEM
        ):
            for earlier in conn.execute(
                "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'in' "
                "ORDER BY created_at DESC LIMIT 8",
                (conv_id,),
            ).fetchall():
                carried = demo_requested_volume(expand_abbreviations(earlier["body"]))
                if carried is not None:
                    break
        if recommends or answering_volume or stated_volume is not None or carried is not None:
            volume = (
                carried
                if carried is not None
                else demo_requested_volume(question, direct_answer=answering_volume)
            )
            if volume is None:
                # O cliente já disse o volume antes? Não pergunta de novo.
                for earlier in conn.execute(
                    "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'in' "
                    "ORDER BY created_at DESC LIMIT 8 OFFSET 1",
                    (conv_id,),
                ).fetchall():
                    volume = demo_requested_volume(expand_abbreviations(earlier["body"]))
                    if volume is not None:
                        break
            words = set(normalize(question).split())
            # Incoming WhatsApp messages are not the same as monthly AI replies.
            # A prospect volunteering their inbox volume needs one clarification,
            # not an invented usage estimate or an unsafe LLM price.
            if (
                volume is not None
                and words & {"mensagens", "mensagem", "msgs", "msg", "atendimentos"}
                and "respostas" not in words
            ):
                text = DEMO_MESSAGES_CLARIFICATION
            elif volume is None:
                text = DEMO_VOLUME_QUESTION
            else:
                tiers = sorted(
                    (
                        (int(o["quota"]), o)
                        for o in offer_rows
                        if o["quota"] and str(o["quota"]).isdigit()
                    ),
                    key=lambda entry: entry[0],
                )
                if len(tiers) != 3:
                    _handoff(conn, tenant_id, conv_id, "catalogo_fm_incompleto", notify=False)
                    return "handoffs"
                suitable = next((o for cap, o in tiers if volume <= cap), None)
                if suitable is None:
                    text = (
                        "Esse volume supera as franquias disponíveis. "
                        "Posso encaminhar sua necessidade à equipe da FM Tecnologia IA."
                    )
                else:
                    recommended_text = _demo_recommendation_line(suitable)
                    if recommended_text is None:
                        _handoff(conn, tenant_id, conv_id, "catalogo_fm_incompleto", notify=False)
                        return "handoffs"
                    text = recommended_text
            enqueue_text(conn, tenant_id, conv_id, "bot", text)
            conn.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,)
            )
            return "replied"

    # Verified FM product questions and purchase intent must not be sent to a
    # generic store-sales prompt. There is no live checkout in this demo.
    if demo and pilot_question is not None:
        verified = demo_verified_commercial_reply(pilot_question)
        if verified is not None and len(verified) <= 850:
            enqueue_text(conn, tenant_id, conv_id, "bot", verified)
            conn.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,)
            )
            return "replied"

    # A simple affirmative after a plan recommendation must continue commercial
    # qualification, not force the Gemini model to recite guarded prices or URLs.
    if demo and pilot_question is not None:
        last_bot = conn.execute(
            "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'out' "
            "AND author = 'bot' ORDER BY created_at DESC LIMIT 1",
            (conv_id,),
        ).fetchone()
        details = demo_plan_details_reply(
            pilot_question, last_bot["body"] if last_bot else "", offer_rows
        )
        if details is not None and len(details) <= 850:
            enqueue_text(conn, tenant_id, conv_id, "bot", details)
            conn.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,)
            )
            return "replied"

    # Official FM product explanation: respond to substantive questions using
    # verified features, not the stale generic paragraph from the FAQ. This is
    # scoped to the registered FM sales tenant and canonical three-plan catalog;
    # it never changes the behaviour of any independent subscriber.
    if (
        not demo
        and not pilot
        and pilot_settings is not None
        and (not fm_portfolio or product == "AtendeVendeIA")
    ):
        last_bot = conn.execute(
            "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'out' "
            "AND author = 'bot' ORDER BY created_at DESC LIMIT 1",
            (conv_id,),
        ).fetchone()
        focused = fm_consultative_reply(
            inbound[-1]["body"],
            offer_rows,
            tenant_id=tenant_id,
            fm_tenant_id=pilot_settings.pilot_greeting_tenant_id,
            previous_bot=last_bot["body"] if last_bot else "",
        )
        if focused is not None:
            enqueue_text(conn, tenant_id, conv_id, "bot", focused)
            conn.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = %s",
                (conv_id,),
            )
            return "replied"

    # Actual product photos: deterministic catalog lookup, not LLM-guessed media.
    # The same tenant/plan/opt-out/hourly safeguards above remain effective.
    if not demo and not pilot and not fm_portfolio and locked["channel"] == "whatsapp":
        context = conn.execute(
            "SELECT body FROM messages WHERE tenant_id=%s AND conversation_id=%s "
            "AND direction='out' AND author='bot' AND status IN ('sent','queued') "
            "ORDER BY created_at DESC LIMIT 1",
            (tenant_id, conv_id),
        ).fetchone()
        selected_photo = photo_reply(
            conn,
            tenant_id,
            inbound[-1]["body"],
            offer_rows,
            last_bot_text=str(context["body"]) if context else None,
        )
        if selected_photo is not None:
            caption, photo_id = selected_photo
            if photo_id is not None:
                enqueue_photo(conn, tenant_id, conv_id, photo_id, caption)
            else:
                enqueue_text(conn, tenant_id, conv_id, "bot", caption)
            conn.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,)
            )
            return "replied"

    if (
        len(inbound) == 1
        and locked["channel"] == "web"
        and managed_web_site(pilot_settings, tenant_id) == "ironfit"
        and portfolio.iron_network(inbound[0]["body"])
    ):
        enqueue_text(conn, tenant_id, conv_id, "bot", portfolio.IRON_NETWORK_REPLY)
        conn.execute("UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,))
        return "replied"

    # A definite price/link intent and a unique name can be served from registered
    # commercial data at zero model tokens. Preserve the regular plan/tenant guards,
    # opt-out, human handoff and hourly rate limit above this branch.
    if (
        not conversational
        and (len(inbound) == 1 or demo)
        and (not fm_portfolio or product == "AtendeVendeIA")
    ):
        cached = catalog_offer_reply(
            pilot_question if pilot_question is not None else inbound[0]["body"],
            offer_rows,
            demo=demo,
        )
        if cached is not None:
            enqueue_text(conn, tenant_id, conv_id, "bot", cached)
            conn.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,)
            )
            return "replied"

    if (
        not conversational
        and not demo
        and not pilot
        and (not fm_portfolio or product in portfolio.SELLABLE)
    ):
        prior_customer = [
            h["body"]
            for h in conn.execute(
                "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'in' "
                "ORDER BY created_at DESC LIMIT 8",
                (conv_id,),
            ).fetchall()
        ]
        last_out = conn.execute(
            "SELECT body FROM messages WHERE conversation_id = %s AND direction = 'out' "
            "AND author = 'bot' ORDER BY created_at DESC LIMIT 1",
            (conv_id,),
        ).fetchone()
        strict_iron = fm_portfolio and product == "Iron Fit Core"
        strict_kordena = fm_portfolio and product == "Kordena"
        previous_bot_text = (
            fm_delivered_bot if fm_portfolio else (last_out["body"] if last_out else "")
        )
        closing_generic = (
            None
            if strict_iron or strict_kordena
            else quantity_total_reply(
                inbound[-1]["body"], prior_customer, previous_bot_text, offer_rows
            )
        ) or close_sale_reply(
            inbound[-1]["body"],
            previous_bot_text,
            offer_rows,
            strict_iron=strict_iron,
            strict_kordena=strict_kordena,
        )
        if closing_generic is not None:
            enqueue_text(conn, tenant_id, conv_id, "bot", closing_generic)
            conn.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,)
            )
            return "replied"

    # Base de conhecimento do cliente: pergunta já cadastrada é respondida sem modelo (zero
    # token, sem risco de timeout). No piloto de saudação nada além da saudação é permitido.
    knowledge = (
        ()
        if (pilot and not demo)
        else tuple(
            (k["question"], k["answer"])
            for k in conn.execute(
                "SELECT question, answer FROM knowledge_items WHERE active "
                "ORDER BY created_at LIMIT 40"
            ).fetchall()
        )
    )
    if fm_portfolio:
        # Versioned capability facts precede imported informational FAQs.
        # Unrecognized model prose is not a commercial authority.
        knowledge = commercial.knowledge_for(product) + portfolio.select_knowledge(
            portfolio_items, product
        )
    if knowledge and not conversational and not needs_contextual_answer(inbound[-1]["body"]):
        known = knowledge_reply(inbound[-1]["body"], knowledge)
        if known is not None and not fm_portfolio:
            enqueue_text(conn, tenant_id, conv_id, "bot", known)
            conn.execute(
                "UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,)
            )
            return "replied"

    # Only real model calls consume ai_replies_per_month; deterministic replies
    # remain governed by outbound/trial metering in the canonical outbox.
    fm_managed_web = fm_web_site or (
        locked["channel"] == "web" and managed_web_site(pilot_settings, tenant_id) is not None
    )
    available = (
        model.available_for(institutional=fm_portfolio or fm_managed_web)
        if isinstance(model, InstitutionalPrimaryAiModel)
        else model.available
    )
    if not available:
        if fm_portfolio:
            fallback = commercial.contextual_fallback(fm_delivered_bot, delivered, memory)
            enqueue_text(conn, tenant_id, conv_id, "bot", fallback or FM_TECHNICAL_FALLBACK)
            conn.execute("UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,))
            return "replied"
        _handoff(conn, tenant_id, conv_id, "ia_indisponivel", notify=False)
        return "handoffs"
    tz = settings["timezone"]
    limit = usage.monthly_limit(conn, tenant_id)
    if limit is None or usage.month_usage(conn, tenant_id, tz)["calls"] >= limit:
        _handoff(conn, tenant_id, conv_id, "limite_do_plano", notify=True)
        return "handoffs"

    registry = {
        str(o["id"]): (o["name"], format_brl(o["price_cents"]), o["payment_url"])
        for o in offer_rows
    }
    history = conn.execute(
        "SELECT direction, body FROM messages WHERE conversation_id = %s "
        "ORDER BY created_at DESC LIMIT %s",
        (conv_id, HISTORY),
    ).fetchall()
    ctx = AiContext(
        persona=settings["ai_persona"],
        customer_name=first_name(locked["name"]),
        offers=tuple(
            OfferView(
                str(o["id"]),
                o["name"],
                (f"Categoria: {o.get('category', '')}. " if o.get("category") else "")
                + str(o["description"]),
                format_brl(o["price_cents"]),
            )
            for o in offer_rows
        ),
        history=(
            (("customer", inbound[0]["body"]),)
            if pilot and not demo
            else tuple(
                ("customer" if h["direction"] == "in" else "assistant", h["body"])
                for h in reversed(history)
            )
        ),
        pilot_greeting=pilot and not demo,
        pilot_demo=demo,
        knowledge=knowledge,
        fm_portfolio=fm_portfolio,
        assisted_sale=fm_portfolio and (product not in portfolio.SELLABLE or not offer_rows),
        fm_managed_web=fm_managed_web,
        conversational=conversational,
    )
    proposal = propose(model, ctx, registry)
    if proposal.failed:
        usage.record(conn, tenant_id, tz, ok=False)
        if fm_portfolio:
            fallback = commercial.contextual_fallback(fm_delivered_bot, delivered, memory)
            enqueue_text(conn, tenant_id, conv_id, "bot", fallback or FM_TECHNICAL_FALLBACK)
            conn.execute("UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,))
            return "replied"
        # Falha técnica não é motivo para tirar a conversa da automação: avisa o cliente e
        # tenta de novo na próxima mensagem. Só entrega a uma pessoa se repetir.
        waits = conn.execute(
            "SELECT count(*) AS c FROM messages WHERE conversation_id = %s AND direction = 'out' "
            "AND author = 'bot' AND body = %s AND created_at > %s",
            (conv_id, MODEL_RETRY_MESSAGE, now - timedelta(hours=1)),
        ).fetchone()
        assert waits is not None
        if waits["c"] >= 2:
            _handoff(conn, tenant_id, conv_id, "erro_do_modelo", notify=True)
            return "handoffs"
        enqueue_text(conn, tenant_id, conv_id, "bot", MODEL_RETRY_MESSAGE)
        conn.execute("UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,))
        return "replied"
    usage.record(
        conn, tenant_id, tz, ok=True, tokens_in=proposal.tokens_in, tokens_out=proposal.tokens_out
    )
    if proposal.kind == "handoff" and demo and proposal.reason == "resposta_invalida":
        # O texto do modelo foi barrado (valor/link livre). Na demonstração a cliente não é
        # transferida: a AnaClara refaz o convite com dados do cadastro.
        enqueue_text(conn, tenant_id, conv_id, "bot", DEMO_SAFE_FALLBACK)
        conn.execute("UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,))
        return "replied"
    if fm_portfolio and proposal.kind == "handoff":
        verified_reason = portfolio.verified_model_handoff(
            proposal.reason, [row["body"] for row in inbound]
        )
        if verified_reason is not None:
            _handoff(conn, tenant_id, conv_id, verified_reason, notify=True)
            return "handoffs"
        fallback = (
            FM_TECHNICAL_FALLBACK
            if proposal.reason == "resposta_invalida"
            else commercial.contextual_fallback(fm_delivered_bot, delivered, memory)
            or FM_CLARIFY_FALLBACK
        )
        enqueue_text(conn, tenant_id, conv_id, "bot", fallback)
        conn.execute("UPDATE conversations SET last_message_at=now() WHERE id=%s", (conv_id,))
        return "replied"
    if proposal.kind == "handoff":
        _handoff(conn, tenant_id, conv_id, proposal.reason or "modelo_pediu", notify=True)
        return "handoffs"
    # A free-form answer cannot certify a feature, a custom project, or a
    # commercial condition. FM product facts and offers must have passed the
    # deterministic paths above. The model may propose a verified service handoff
    # (handled above); otherwise use a neutral qualification question.
    if fm_portfolio:
        interpreted = commercial.semantic_decision(
            inbound[-1]["body"], proposal.text, previous_customer, product
        )
        if interpreted is not None:
            projection = commercial.project_memory(memory, interpreted, str(inbound[-1]["id"]))
            conn.execute(
                "UPDATE conversations SET fm_commercial_context=%s WHERE id=%s AND tenant_id=%s",
                (Jsonb(projection), conv_id, tenant_id),
            )
            text = interpreted.text
        else:
            text = (
                commercial.contextual_fallback(fm_delivered_bot, delivered, memory)
                or FM_CLARIFY_FALLBACK
            )
    else:
        text = proposal.text
    enqueue_text(conn, tenant_id, conv_id, "bot", text)
    conn.execute("UPDATE conversations SET last_message_at = now() WHERE id = %s", (conv_id,))
    return "replied"
