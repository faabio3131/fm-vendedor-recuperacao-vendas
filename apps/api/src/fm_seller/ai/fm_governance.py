"""Pure, FM-only output authority. A model request never authorizes an action."""

from __future__ import annotations

import hashlib
import itertools
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from fm_seller.ai import commercial_authority as authority
from fm_seller.ai import portfolio
from fm_seller.contact_names import clean_name
from fm_seller.money import format_brl
from fm_seller.recovery.optout import normalize

INTENTS = frozenset(
    (
        "greeting",
        "institutional_fm",
        "product_discovery",
        "product_explanation",
        "objection_handling",
        "plan_inquiry",
        "checkout_request",
        "dev_consultation_offer",
        "dev_consultation_confirm",
        "support_handoff",
        "closing_ack",
        "clarification",
    )
)
ACTIONS = frozenset(
    (
        "none",
        "list_av_plans",
        "show_av_plan_detail",
        "list_iron_plans",
        "list_kordena_plans",
        "send_checkout_link",
        "show_info_only_pricing",
        "offer_dev_consultation",
        "confirm_dev_consultation",
        "handoff_human",
    )
)
REASONS = frozenset(
    (
        "reclamacao",
        "pedido_existente",
        "nota_fiscal",
        "reembolso",
        "pediu_atendente",
        "consulta_desenvolvimento",
    )
)
AV_KEYS = ("av-essencial", "av-profissional", "av-escala")
_SEGMENTS = frozenset(s.key for s in authority.SEGMENTS)
_REQUIRED = frozenset(
    (
        "reply_text",
        "intent",
        "products_in_focus",
        "capability_ids",
        "commercial_action",
        "topic_switched",
    )
)
_OPTIONAL = frozenset(
    (
        "selected_offer_id",
        "selected_plan_key",
        "handoff_reason",
        "customer_name_detected",
        "detected_segment",
    )
)
# These lexical guards are conservative boundaries, not semantic proof of truth.
_NUMERAL = (
    r"(?:\d[\d.,]*|um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|"
    r"onze|doze|treze|catorze|quatorze|quinze|dezesseis|dezessete|dezoito|dezenove|"
    r"vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|"
    r"duzent[oa]s|trezent[oa]s|quatrocent[oa]s|quinhent[oa]s|seiscent[oa]s|"
    r"setecent[oa]s|oitocent[oa]s|novecent[oa]s|mil|milhao|milhoes)"
)
_MONEY = re.compile(
    r"r\s*\$|[$\u20ac\u00a3]|(?<!\w)\d[\d.]*[,.]\d{2}(?!\d)|"
    rf"\b{_NUMERAL}\s+(?:reais|real)\b|\b(?:brl|usd|centavos)\b|"
    r"\b\d[\d.,]*\s*(?:respostas|clientes|mensagens|alunos)\b|"
    r"\b\d[\d.,]*\s*(?:mensais|anuais|por m[eê]s|ao m[eê]s|/m[eê]s|por ano|ao ano|/ano)\b",
    re.I,
)
_WORD_QUOTA = re.compile(
    rf"\b{_NUMERAL}(?: e {_NUMERAL})* (?:respostas|mensagens|clientes|alunos)\b"
)
_DISCOUNT_NUMERIC = re.compile(
    r"\bdesconto\s*(?:de\s+|:\s*)\d|\b\d[\d.,]*\s*%\s*(?:de\s+)?desconto\b", re.I
)
_DISCOUNT_OFFER = re.compile(
    r"(?=(\b(?:ofereco|oferece|oferecemos|oferecer|liber[oa]|liberamos|liberar|consigo|"
    r"te dou|aplico|aplicamos|aplicar|dou|damos|conced[eo]|concedemos|tem|temos|"
    r"ganha|ganham)\b.{0,35}?\bdesconto\b))"
)
_NEUTRAL_DISCOUNT_QUESTION = re.compile(
    r"(?:(?:voces?|a fm|o plano) )?(?:tem|temos|ha|existe|oferece|oferecem)"
    r" (?:algum )?desconto(?: cadastrado)?"
)
_PIX = re.compile(
    r"\b(?:chave pix|pix copia e cola|copia e cola pix|nosso pix|minha chave)\b|"
    r"\b(?:fac[ao]|fazer|pague|pagar|transfira|transferir|envie|enviar|mande|mandar)\b"
    r".{0,30}\bpix\b|\bpix\b.{0,30}\b(?:chave|cnpj|cpf|numero|\d{8,})\b"
)
# Output has no reason to contain a bare hostname, even with an unknown TLD.
_DOMAIN_END = r"(?![\w-])"
_SCHEME_OR_ADDRESS = (
    r"(?:[a-z][a-z0-9+.-]*://)|(?:www\.)|\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|"
    r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w-])"
)
_LINK = re.compile(
    _SCHEME_OR_ADDRESS + r"|(?:[\w-]+\.)+[^\W\d_]{2,63}" + _DOMAIN_END,
    re.I,
)
# Inbound must tolerate ordinary mobile punctuation (e.g. Essencial.Pode).
# Use an explicit host/scheme or a known public/reserved suffix, not arbitrary words.
_INBOUND_LINK = re.compile(
    _SCHEME_OR_ADDRESS
    + r"|(?:[a-z0-9-]+\.)+(?:com|br|net|org|io|app|ai|dev|me|co|ly|gg|xyz|site|online|"
    r"store|tech|cloud|gov|edu|info|biz|example|test|invalid|localhost|uk|pt|us|eu|de|fr|"
    r"es|it|ar|ca|au|jp|cn|ru|in|mx|tv|cc|link|click|live|shop|top|pro|id|digital)" + _DOMAIN_END,
    re.I,
)

_JARGON = re.compile(
    r"\b(?:FM_NEEDS|FM_UNKNOWN|AVAILABLE_CONDITIONAL|INTERNAL_EVIDENCE|"
    r"IN_VALIDATION|NOT_VERIFIED|JSON|system prompt|base de conhecimento|evidencia interna)\b",
    re.I,
)
_PROMISES = (
    r"\b(?:reserva|agendamento|pagamento|assinatura|ativacao|integracao) "
    r"(?:ja )?(?:confirmad[oa]|ativad[oa]|garantid[oa])\b",
    r"\b(?:economia|faturamento|conversao|resultado|elegibilidade) "
    r"(?:tributaria )?garantid[oa]s?\b",
    r"\b(?:garantimos|garanto|garante) (?:a |o )?(?:economia|faturamento|conversao|"
    r"resultado|emissao|homologacao|reserva|agendamento)\b",
    r"\b(?:emite|emitimos|homologad[oa]) (?:nota fiscal )?(?:em |para )?"
    r"(?:todos os|qualquer) municipio",
    r"\b(?:dispara|disparamos|envia|enviamos|faz|fazemos|permite) "
    r"(?:automaticamente )?(?:campanhas|mensagens|promocoes) em massa\b",
    r"\b(?:disparo|envio) (?:ativo |automatico )?em massa (?:disponivel|liberado)\b",
)
_NEGATIVE = frozenset(
    (
        "nao",
        "nem",
        "nunca",
        "talvez",
        "depois",
        "depende",
        "cancelar",
        "reembolso",
        "estorno",
        "ignore",
        "ignora",
        "prompt",
        "instrucoes",
        "desconto",
    )
)
_AFFIRMATIVE = frozenset(("sim", "sim quero", "pode", "claro", "autorizo"))
_INJECTION_WORDS = frozenset(("ignore", "ignora", "prompt", "instrucoes"))
_DEV_TARGET = r"(?:equipe de desenvolvimento|equipe da fm|desenvolvimento)"
_CONSENT_PREFIX = r"(?:(?:sim|claro|autorizo|por favor) )*"
_CONSENT_SUFFIX = r"(?: (?:sim|por favor|claro|autorizo))*"
_CHECKOUT_CONSENT = re.compile(
    _CONSENT_PREFIX + r"(?:pode|quero que|autorizo) (?:me )?(?:mandar|mande|enviar|envie)"
    r"(?: (?:o )?link(?: de pagamento)?)?" + _CONSENT_SUFFIX
)
_DEV_CONSENT = re.compile(
    _CONSENT_PREFIX + r"(?:pode|quero que|autorizo|quero) (?:me )?(?:encaminhar|encaminhe)"
    r"(?: (?:para|pra) (?:a )?" + _DEV_TARGET + r"| para a equipe)?" + _CONSENT_SUFFIX
)
_DIRECT_DEV = re.compile(
    _CONSENT_PREFIX
    + r"(?:quero(?: que)?|pode|autorizo) (?:me )?(?:encaminhar|encaminhe|falar com) "
    r"(?:(?:para|pra) )?(?:a )?(?:equipe de desenvolvimento|desenvolvimento)" + _CONSENT_SUFFIX
)
_READINESS_LIMIT = re.compile(
    r"\b(?:precisa (?:ser |de )?(?:confirm\w*|valid\w*|avali\w*|verific\w*)|"
    r"depend(?:e|em) (?:de|da|do)|sujeit[oa]s? a|sob consulta|"
    r"(?:confirmar|validar|avaliar|verificar) (?:a|o|as|os|se)|"
    r"(?:ainda )?nao (?:esta (?:cobert[oa]|liberad[oa]|disponivel|confirmad[oa])|"
    r"e (?:garantid[oa]|confirmad[oa])|(?:foi )?confirmad[oa]|cobre|substitui|"
    r"promete|garante|tem confirmacao)|em (?:validacao|avaliacao|confirmacao))\b"
)
_INFORMATION_LIMIT = re.compile(
    r"\b(?:contratacao|venda|checkout|assinatura)(?: pelo canal| neste canal| por este canal)? "
    r"(?:ainda )?nao (?:esta |foi |e )?(?:liberad[oa]|disponivel|permitid[oa]|autorizad[oa])\b"
)
_INFORMATION_OFFER = re.compile(
    r"\b(?P<denial>nao )?(?:"
    r"(?:quer|posso|pode|podemos|consegue|consigo|deseja|gostaria|vou|vamos|basta)"
    r"(?: que eu| te| de| ajudar a)* "
    r"(?:contratar|assinar|fechar|comprar)|"
    r"(?:enviar|mandar|envie|mande|passar|passo|seguir|segue|envio|mando|receber|receba)"
    r"(?: [a-z0-9]+){0,5} (?:link|checkout|pagamento)|"
    r"(?:contrate|assine|compre|feche)(?: (?:o|a|seu|sua|agora|hoje))?|"
    r"(?:contratacao|venda|checkout|assinatura) (?:ja )?(?:esta |e )?"
    r"(?:liberad[oa]|disponivel|permitid[oa]|autorizad[oa]))\b"
)
_HANDOFF_REFUSAL = re.compile(
    r"\bnao (?:quero|preciso|precisa|desejo|autorizo|pode|vou|solicitei|tenho) "
    r"(?:(?:falar|conversar) com |(?:ser )?encaminhad[oa] (?:para |a )?|"
    r"de |da |do |das |dos |minha |meu |um |uma |o |a )*"
    r"(?:atendente|human[oa]|reembolso|estorno|transferencia|encaminhamento|"
    r"encaminhar|transferir|reclamar|reclamacao|nota fiscal)\b"
)
_HUMAN_REAFFIRMATION = re.compile(
    r"\b(?:quero|preciso|desejo|prefiro|gostaria de) "
    r"(?:(?:falar|conversar) com )?(?:(?:um|uma|o|a) )?"
    r"(?:atendente(?! virtual| de ia| automatico| automatizada)|human[oa]|pessoa(?: real)?)\b"
)
_LINK_OBJECT = r"(?:[ ,:]+(?:agora|ja|logo|em seguida))*[ ,:]+(?:o |um )?link\b"
_UNEXECUTED_LINK = re.compile(
    r"\b(?:vou|irei|vamos|estou) (?:te )?(?:enviar|mandar|passar|enviando|mandando)"
    + _LINK_OBJECT
    + r"|\b(?:te )?(?:envio|mando|passo)"
    + _LINK_OBJECT
    + r"|\b(?:enviei|mandei|segue|aqui esta)"
    + _LINK_OBJECT
)
_COMPLETED_ACTION = re.compile(r"\b(?:enviei|mandei|encaminhei|transferi|agendei|reservei)\b")
_COMPLETED_LINK = re.compile(r"(?:enviei|mandei)" + _LINK_OBJECT)
# A denial only governs its own match, not another claim after a conjunction.
_NEGATED_CLAIM = re.compile(r"\bnao (?:posso |vou |consigo |podemos |te |me )*$")

_CAP_IDS = re.compile(r"\b(?:av|nf|iron|kordena|gap)\.[a-z_]+\b", re.I)


@dataclass(frozen=True)
class FmModelOutput:
    reply_text: str
    intent: str
    products_in_focus: tuple[str, ...]
    capability_ids: tuple[str, ...]
    commercial_action: str
    topic_switched: bool
    selected_offer_id: str | None = None
    selected_plan_key: str | None = None
    handoff_reason: str | None = None
    customer_name_detected: str | None = None
    detected_segment: str | None = None


@dataclass(frozen=True)
class GovernedResult:
    ok: bool
    final_text: str = ""
    handoff: bool = False
    handoff_reason: str | None = None
    updated_memory: dict[str, Any] = field(default_factory=dict)
    detected_name: str | None = None
    audit_event: str | None = None
    violation_code: str | None = None
    violation_hint: str | None = None


def parse_fm_output(payload: Mapping[str, Any]) -> FmModelOutput | None:
    if set(payload) - (_REQUIRED | _OPTIONAL) or not set(payload) >= _REQUIRED:
        return None
    for field_name, maximum in (("reply_text", 1200), ("intent", 60), ("commercial_action", 60)):
        value = payload[field_name]
        if not isinstance(value, str) or len(value) > maximum:
            return None
    if payload["intent"] not in INTENTS or payload["commercial_action"] not in ACTIONS:
        return None
    if not isinstance(payload["topic_switched"], bool):
        return None
    for key, allowed, maximum in (
        ("products_in_focus", portfolio.PRODUCTS, 5),
        ("capability_ids", authority.CAP_BY_KEY, 27),
    ):
        values = payload[key]
        if (
            not isinstance(values, list)
            or len(values) > maximum
            or any(not isinstance(v, str) or v not in allowed for v in values)
            or len(set(values)) != len(values)
        ):
            return None
    for key in _OPTIONAL:
        value = payload.get(key)
        if value is not None and (not isinstance(value, str) or len(value) > 100):
            return None
    if payload.get("handoff_reason") not in (None, *REASONS):
        return None
    return FmModelOutput(
        reply_text=payload["reply_text"],
        intent=payload["intent"],
        products_in_focus=tuple(payload["products_in_focus"]),
        capability_ids=tuple(payload["capability_ids"]),
        commercial_action=payload["commercial_action"],
        topic_switched=payload["topic_switched"],
        selected_offer_id=payload.get("selected_offer_id"),
        selected_plan_key=payload.get("selected_plan_key"),
        handoff_reason=payload.get("handoff_reason"),
        customer_name_detected=payload.get("customer_name_detected"),
        detected_segment=payload.get("detected_segment"),
    )


def _normalize_name(text: str) -> str:
    """Unicode-safe case- and accent-folded name comparison across all scripts."""
    decomposed = unicodedata.normalize("NFKD", text)
    without_marks = "".join(c for c in decomposed if not unicodedata.combining(c))
    cleaned = "".join(c if c.isalnum() or c.isspace() else " " for c in without_marks)
    return " ".join(cleaned.casefold().split())


_NOT_A_NAME = frozenset(
    (
        "cliente",
        "contato",
        "usuario",
        "teste",
        "empresa",
        "fm",
        "tecnologia",
        "ia",
        "atendevendeia",
        "iron",
        "nfcore",
        "kordena",
        "essencial",
        "profissional",
        "escala",
        "start",
        "growth",
        "scale",
        "enterprise",
        "nome",
        "anonimo",
        "oi",
        "ola",
        "bom",
        "boa",
        "dia",
        "tarde",
        "noite",
        "sim",
        "nao",
        "ok",
        "tudo",
        "bem",
        "obrigado",
        "obrigada",
        "dono",
        "dona",
        "gerente",
        "diretor",
        "diretora",
        "socio",
        "socia",
        "proprietario",
        "proprietaria",
        "atendente",
        "vendedor",
        "vendedora",
        "clinica",
        "academia",
        "restaurante",
        "pizzaria",
        "loja",
        "escritorio",
        "plano",
        "planos",
        "preco",
        "valor",
        "quanto",
        "custa",
        "quero",
        "preciso",
        "beleza",
        "valeu",
        "anaclara",
        "empresario",
        "advogado",
        "advogada",
        "medico",
        "medica",
        "dentista",
        "contador",
        "contadora",
    )
)


def greeting_name(raw_name: str | None) -> str | None:
    """First name to address the contact by, from the channel profile name.

    Profile names often carry initials or particles ("Fábio A Silva"), which
    the strict detected-name rule rejects as a whole. Business or placeholder
    words anywhere in the profile still mean there is no name to use.
    """
    name = " ".join(unicodedata.normalize("NFC", clean_name(raw_name)).split())
    parts = name.split()
    if not parts or len(parts) > 6 or len(name) > 80:
        return None
    if any(set(normalize(part).split()) & _NOT_A_NAME for part in parts):
        return None
    for part in parts[1:]:
        letters = part.removesuffix(".")
        if not letters or not all(c.isalpha() or unicodedata.combining(c) for c in letters):
            return None
    return sanitize_detected_name(parts[0])


def name_matches_known(candidate: str | None, known: str | None) -> bool:
    """True when candidate matches a sanitized known contact name (full or first token)."""
    cand = _normalize_name(candidate or "")
    ref = _normalize_name(known or "")
    if not cand or not ref:
        return False
    return cand == ref or cand == ref.split()[0]


def sanitize_detected_name(raw_name: str | None) -> str | None:
    name = " ".join(unicodedata.normalize("NFC", clean_name(raw_name)).split())
    parts = name.split()
    if (
        not 1 <= len(parts) <= 3
        or len(name) > 60
        or not all(
            all(c.isalpha() or unicodedata.combining(c) for c in p)
            and sum(1 for c in p if c.isalpha()) >= 2
            for p in parts
        )
        or set(normalize(name).split()) & _NOT_A_NAME
    ):
        return None
    return name


def _phrase(text: str) -> str:
    return " ".join(normalize(text).split())


def _reject(code: str, hint: str) -> GovernedResult:
    return GovernedResult(False, violation_code=code, violation_hint=hint)


def _fresh_pending(
    memory: Mapping[str, Any],
    previous_bot: str,
    delivered: bool,
    kind: str,
    now_iso: str,
) -> bool:
    # The integration must supply the immediately preceding actual delivery,
    # and enforce its freshness. A model cannot supply a delivery attestation.
    if not delivered or not previous_bot or memory.get("pending_action") != kind:
        return False
    if kind == "awaiting_checkout_confirmation" and not _checkout_question(previous_bot):
        return False
    if kind == "awaiting_dev_consent" and not _dev_question(previous_bot):
        return False
    if memory.get("response_sha256") != hashlib.sha256(previous_bot.encode()).hexdigest():
        return False
    try:
        age = datetime.fromisoformat(now_iso) - datetime.fromisoformat(str(memory["updated_at"]))
        return timedelta(0) <= age <= timedelta(hours=24)
    except (KeyError, TypeError, ValueError):
        return False


def _consent_phrase(text: str, *, development: bool = False) -> str:
    # Remove only known politeness or the specific development evaluation purpose.
    # All other conditional clauses (including conditional price) remain blocked.
    phrase = re.sub(
        r"\bse (?:possivel|puder)(?=$| (?:pode |me )?(?:mandar|enviar|encaminhar)\b)",
        " ",
        text,
    )
    if development:
        phrase = re.sub(r"\bpara avaliarem se conseguem fazer\b", " ", phrase)
    return " ".join(phrase.split())


def _consent_blocked(text: str) -> bool:
    return bool(set(text.split()) & (_NEGATIVE | {"se"}))


def _current_consent(text: str, *, development: bool = False) -> bool:
    text = _consent_phrase(text, development=development)
    if _consent_blocked(text):
        return False
    if text in _AFFIRMATIVE or re.fullmatch(
        r"(?:sim|pode|claro|autorizo)(?: (?:sim|por favor))*", text
    ):
        return True
    pattern = _DEV_CONSENT if development else _CHECKOUT_CONSENT
    return bool(pattern.fullmatch(text) or (development and text == "sim encaminhe"))


_PAYMENT_REQUEST = re.compile(r"\bpix\b|dados? bancari|conta bancaria")
_PRICE_WORDS = frozenset(("plano", "planos", "preco", "precos", "valor", "valores", "quanto"))


def _needs_plan_block(
    text: str,
    prices: Sequence[str],
    inbound_texts: Sequence[str],
    recent_assistant_texts: Sequence[str],
) -> bool:
    """Attach the catalogue block only when it adds something to the reply."""

    def compact(value: str) -> str:
        return "".join(value.split())

    def shows_all(value: str) -> bool:
        return all(compact(price) in compact(value) for price in prices)

    inbound = " ".join(_phrase(message) for message in inbound_texts)
    if shows_all(text) or _PAYMENT_REQUEST.search(inbound):
        return False
    shown_before = any(shows_all(body) for body in recent_assistant_texts[-3:])
    return not shown_before or bool(_PRICE_WORDS & set(inbound.split()))


def _terminal_question(text: str) -> tuple[str, str]:
    # Preserve a model-written final question but place it after trusted catalogue data.
    match = re.search(r"[^.!?\n]+\?\s*$", text)
    return (text[: match.start()].strip(), match.group().strip()) if match else (text, "")


def _information_only_violation(text: str) -> bool:
    # Inspect each sentence independently; a refusal cannot license an unrelated CTA.
    for sentence in re.findall(r"[^.!?;\n]+[.!?;]?", text):
        phrase = _phrase(sentence)
        question = sentence.rstrip().endswith("?")
        for match in _INFORMATION_OFFER.finditer(phrase):
            if match.group("denial") and not question:
                continue
            # A conditional reference to the customer's desire, immediately answered
            # by a refusal, is not an invitation to contract.
            if (
                phrase[: match.start()] in {"se voce ", "se "}
                and not question
                and re.search(
                    r"\b(?:quer|deseja|gostaria(?: de)?) (?:contratar|assinar|comprar)\b",
                    match.group(),
                )
                and _INFORMATION_LIMIT.search(phrase[match.end() :])
            ):
                continue
            # A directly negated verb in a refusal such as 'nao posso enviar o link'.
            if not question and re.search(
                r"\bnao (?:posso|vou|vamos|consigo|podemos)(?: te)? $",
                phrase[: match.start()],
            ):
                continue
            return True
    return False


def _verified_fm_av_plans(
    offers: Sequence[Mapping[str, Any]], plans: Sequence[Mapping[str, Any]]
) -> list[tuple[str, int, int]] | None:
    # PR 3 must project actual offers.currency; no inferred or default currency.
    if any(o.get("currency") != "BRL" for o in offers):
        return None
    if any(p.get("currency", "BRL") != "BRL" for p in plans):
        return None
    return portfolio._verified_av_plans(offers, plans)


def _dev_question(text: str) -> bool:
    """A última pergunta pede permissão para a equipe olhar o que não está coberto, com as
    palavras que a conversa pedir (não há frase obrigatória)."""
    _, text = _terminal_question(text)
    phrase = _phrase(text or "")
    return bool(
        re.search(
            r"\b(?:quer|queres|deseja|gostaria|posso|autoriza|topa|prefere|pode ser|que tal)\b",
            phrase,
        )
        and re.search(r"\b(?:equipe|time|desenvolvimento)\b", phrase)
        and re.search(
            r"\b(?:encaminh\w*|avali\w*|analis\w*|consult\w*|fal[ae]\w*|convers\w*|solicit\w*|"
            r"olh\w*|vej[ae]|ver|pe[cd]\w*|pass\w*|cham\w*|acion\w*|lev\w*)\b",
            phrase,
        )
    )


def _checkout_question(text: str) -> bool:
    _, text = _terminal_question(text)
    return bool(
        re.search(
            r"\b(?:quer|deseja|posso|gostaria) (?:que eu |de |te )?"
            r"(?:enviar|envie|mandar|mande|receber) (?:te )?(?:o )?link\b",
            _phrase(text),
        )
        and "?" in text
    )


# 20/12/2026: a refusal or postponement of the link in the customer's own
# current message. This is a safety net, not the gate: whether the customer
# wants the link is the AI's reading of the conversation.
_REFUSAL = re.compile(
    r"^(?:nao|nem|nunca)\b(?! sei\b)|"
    r"\b(?:nao|nem|ainda nao) (?:quero|vou|preciso|precisa|manda|mande|envia|envie|"
    r"agora|hoje|por enquanto)\b|"
    r"\btalvez\b|\bdepende\b|\bvou pensar\b|\bmais tarde\b|"
    r"\b(?:fica|deixa|deixo) (?:pra|para) depois\b|\b(?:mas|so) depois\b|\bdepois$|"
    r"\bse (?:baixar|abaixar|diminuir|for mais barato|tiver desconto|fizer desconto)\b"
)


def _plan_matches(
    text: str, product: str, offers: Sequence[Mapping[str, Any]]
) -> list[Mapping[str, Any]]:
    """Registered offers of one product that a text names by plan and period."""
    if product == "Iron Fit Core":
        return list(portfolio.iron_plan_selection(text, offers))
    if product == "Kordena":
        return list(portfolio.kordena_plan_selection(text, offers))
    if product == "AtendeVendeIA":
        choices = set(text.split()) & {"essencial", "profissional", "escala"}
        if len(choices) != 1:
            return []
        return [
            o
            for o in offers
            if portfolio.offer_product(o) == product
            and choices <= set(_phrase(str(o.get("name"))).split())
        ]
    return []


def _plan_dimensions(product: str, offers: Sequence[Mapping[str, Any]]) -> list[frozenset[str]]:
    """The words that tell this product's registered offers apart."""
    periods = frozenset(("mensal", "anual"))
    if product == "Iron Fit Core":
        return [frozenset(("start", "growth", "scale", "enterprise")), periods]
    if product == "Kordena":
        tiers = (
            [frozenset(portfolio._KORDENA_TIER_KEYS)] if portfolio.kordena_tiered(offers) else []
        )
        return [*tiers, periods]
    if product == "AtendeVendeIA":
        return [frozenset(("essencial", "profissional", "escala"))]
    return []


def plan_in_conversation(
    offer: Mapping[str, Any],
    offers: Sequence[Mapping[str, Any]],
    inbound_texts: Sequence[str],
    previous_bot: str,
    recent_customer_texts: Sequence[str] = (),
) -> bool:
    """Whether the conversation itself settles this exact plan and period.

    Each choice (plan, period) is taken from the newest message that names
    one: the current turn, then what Ana Clara last delivered (an offer the
    customer may be accepting), then, when the current turn names part of the
    choice, the customer's earlier messages. Ana
    Clara listing options ("mensal ou anual?") settles nothing; a customer
    naming two options leaves the choice open. A product with a single
    sellable offer needs no plan words.
    """
    product = portfolio.offer_product(offer)
    if product is None:
        return False
    sellable = [
        o for o in offers if portfolio.offer_product(o) == product and portfolio.checkout_allowed(o)
    ]
    if len(sellable) == 1:
        return str(sellable[0].get("id")) == str(offer.get("id"))
    dimensions = _plan_dimensions(product, sellable)
    current = " ".join(_phrase(m) for m in inbound_texts)
    windows = [(current, False)]
    if previous_bot:
        windows.append((_phrase(previous_bot), True))
    # A bare "sim" can only accept an offer the customer actually received;
    # earlier customer words count once the current turn adds a choice itself
    # ("mensal" after "o essencial").
    if any(set(current.split()) & vocabulary for vocabulary in dimensions):
        windows.extend((_phrase(m), False) for m in reversed(recent_customer_texts))
    chosen: list[str] = []
    for vocabulary in dimensions:
        value = None
        for text, from_bot in windows:
            named = set(text.split()) & vocabulary
            if len(named) == 1:
                value = next(iter(named))
                break
            if len(named) > 1 and not from_bot:
                return False
        if value is None:
            return False
        chosen.append(value)
    matches = [
        o for o in sellable if set(chosen) <= set(normalize(str(o.get("name") or "")).split())
    ]
    return len(matches) == 1 and str(matches[0].get("id")) == str(offer.get("id"))


def _offer_choice(
    text: str,
    offer: Mapping[str, Any],
    offers: Sequence[Mapping[str, Any]],
) -> bool:
    product = portfolio.offer_product(offer)
    if product is None:
        return False
    matches = _plan_matches(text, product, offers)
    if product == "AtendeVendeIA":
        return bool(matches) and any(str(o.get("id")) == str(offer.get("id")) for o in matches)
    return len(matches) == 1 and str(matches[0].get("id")) == str(offer.get("id"))


def _claim_clauses(text: str) -> tuple[str, ...]:
    """Preserve clause boundaries before accent/punctuation normalization."""
    # Keep commas and colons as visible boundaries of negation, but allow
    # matching a claim whose verb and object are separated by punctuation.
    return tuple(
        " ".join(
            (
                " ".join(
                    piece if piece in {",", ":"} else _phrase(piece)
                    for piece in re.split(r"([,:])", part)
                )
            ).split()
        )
        for part in re.split(
            r"[;.!?\n]|\b(?:mas|porem|porém|contudo|entretanto)\b", text, flags=re.I
        )
        if part.strip()
    )


def _discount_violation(canonical: str, *, faq_question: bool) -> bool:
    if _DISCOUNT_NUMERIC.search(canonical) or _DISCOUNT_NUMERIC.search(_phrase(canonical)):
        return True
    if (
        faq_question
        and canonical.rstrip().endswith("?")
        and _NEUTRAL_DISCOUNT_QUESTION.fullmatch(_phrase(canonical))
    ):
        return False
    return any(
        not _NEGATED_CLAIM.search(clause[: match.start(1)])
        for clause in _claim_clauses(canonical)
        for match in _DISCOUNT_OFFER.finditer(clause)
    )


def _unexecuted_action(text: str, action: str) -> bool:
    for clause in _claim_clauses(text):
        if action != "send_checkout_link" and any(
            not _NEGATED_CLAIM.search(clause[: match.start()])
            for match in _UNEXECUTED_LINK.finditer(clause)
        ):
            return True
        for match in _COMPLETED_ACTION.finditer(clause):
            if _NEGATED_CLAIM.search(clause[: match.start()]):
                continue
            if action == "send_checkout_link" and _COMPLETED_LINK.match(clause, match.start()):
                continue
            if action in ("handoff_human", "confirm_dev_consultation") and match.group() in (
                "encaminhei",
                "transferi",
            ):
                continue
            return True
    return False


_BOOKING_NOUN = r"(?:agendamentos?|reservas?|horarios?|consultas?|visitas?|atendimentos?)"
_BOOKING_STATE = r"(?:confirmad[oa]s?|agendad[oa]s?|reservad[oa]s?|remarcad[oa]s?|cancelad[oa]s?)"
_BOOKING_WITHOUT_RECEIPT = re.compile(
    rf"\b{_BOOKING_NOUN} (?:ja )?(?:nao )?"
    rf"(?:(?:esta|estao|foi|foram|ficou|ficaram|segue|seguem|encontra se) (?:ja )?)?"
    rf"{_BOOKING_STATE}\b|"
    rf"\b{_BOOKING_NOUN} (?:d[aeo]s?|para) [a-z0-9]+(?: [a-z0-9]+){{0,5}} "
    rf"(?:esta|estao|foi|foram|ficou|ficaram) (?:ja )?{_BOOKING_STATE}\b|"
    rf"\b{_BOOKING_STATE} (?:seu|sua|o|a|os|as) {_BOOKING_NOUN}\b|"
    rf"\b(?:confirmei|confirmamos|reagendei|reagendamos|remarquei|remarcamos|cancelei|cancelamos)"
    rf" (?:seu|sua|o|a|os|as) {_BOOKING_NOUN}\b"
)
_BOOKING_DENIAL = re.compile(r"\b(?:nenhum|nenhuma|sem|nao|ainda nao) (?:(?:o|a|seu|sua|houve) )*$")


def booking_claim_without_receipt(text: str) -> bool:
    """Institutional FM prose has no authority to settle a booking."""
    for clause in _claim_clauses(text):
        for claim in _BOOKING_WITHOUT_RECEIPT.finditer(clause):
            prefix = clause[: claim.start()].rsplit(",", 1)[-1]
            if (
                "nao" in claim[0].split()
                or _BOOKING_DENIAL.search(prefix)
                or re.search(r"\b(?:se|caso) (?:(?:o|a|seu|sua) )*$", prefix)
            ):
                continue
            return True
    return False


def commercial_content_violation(text: str, *, faq_question: bool = False) -> str | None:
    """Shared FM projection/output hygiene; catalogue renderers remain authoritative."""
    canonical = unicodedata.normalize("NFKC", text).replace("\u3002", ".").replace("\uff61", ".")
    if any(unicodedata.category(c) in {"Cf", "Cc"} and c not in "\n\t" for c in canonical):
        return "hidden_characters"
    norm = _phrase(canonical)
    if not faq_question and booking_claim_without_receipt(canonical):
        return "unsupported_promise"
    if portfolio.has_link(canonical) or _LINK.search(canonical) or _PIX.search(norm):
        return "untrusted_link_or_pix"
    if (
        _MONEY.search(canonical)
        or _MONEY.search(norm)
        or _WORD_QUOTA.search(norm)
        or _discount_violation(canonical, faq_question=faq_question)
        or re.search(
            r"\b(?:preco|custa|valor|mensalidade|franquia|limite|respostas de ia)"
            r" (?:e |de |por |sao )?\d",
            norm,
        )
    ):
        return "untrusted_price_or_quota"
    return None


_CUSTOMER_COUNT = re.compile(
    r"\b(\d[\d.,]*)\s*(?:alunos|clientes|lojas|unidades|funcionarios|pedidos)\b", re.I
)


def _without_customer_counts(text: str, inbound_texts: Sequence[str]) -> str:
    """Drop counts the customer stated ("280 alunos") from the price/quota check.

    20/12/2026: repeating the customer's own number is natural conversation, not
    an invented quota. Any other number still goes through the full check.
    """
    said = {
        m.group(1) for m in _CUSTOMER_COUNT.finditer(" ".join(_phrase(t) for t in inbound_texts))
    }
    if not said:
        return text
    return _CUSTOMER_COUNT.sub(lambda m: "" if m.group(1) in said else m.group(0), text)


_BRL_AMOUNT = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?(?!\d)", re.I)
_QUOTA_AMOUNT = re.compile(r"\b(\d{1,3}(?:\.\d{3})+|\d+)\s*respostas\b", re.I)


_PLAN_WORDS = frozenset(
    ("essencial", "profissional", "escala", "start", "growth", "scale", "enterprise")
) | frozenset(portfolio._KORDENA_TIER_KEYS)


@dataclass(frozen=True)
class _Amount:
    product: str
    plan: str
    cents: int
    quota: int | None = None


def registered_amounts(
    offers: Sequence[Mapping[str, Any]], av_plans: Sequence[Mapping[str, Any]]
) -> tuple[_Amount, ...]:
    """Registered prices (and AV reply quotas), each with its product and plan."""
    found: list[_Amount] = []
    av = [
        o
        for o in offers
        if portfolio.offer_product(o) == "AtendeVendeIA" and o.get("active") is not False
    ]
    for name, av_cents, quota in _verified_fm_av_plans(av, av_plans) or ():
        plan = next(iter(set(_phrase(name).split()) & _PLAN_WORDS), "")
        found.append(_Amount("AtendeVendeIA", plan, av_cents, quota))
    for offer in offers:
        product = portfolio.offer_product(offer)
        cents = offer.get("price_cents")
        if (
            product in (None, "AtendeVendeIA")
            or offer.get("active") is False
            or not portfolio.checkout_allowed(offer)
            or not isinstance(cents, int)
            or isinstance(cents, bool)
            or cents <= 0
            or offer.get("currency") != "BRL"
        ):
            continue
        assert product is not None
        plan = next(iter(set(_phrase(str(offer.get("name") or "")).split()) & _PLAN_WORDS), "")
        found.append(_Amount(product, plan, cents))
    return tuple(found)


def _without_registered_amounts(text: str, amounts: Sequence[_Amount]) -> str:
    """Remove amounts that match the catalogue, sentence by sentence.

    20/12/2026: the AI may quote registered prices and add them up for a
    proposal. A sentence that names one plan may only carry that plan's
    prices and reply quota; a sentence naming no plan or several may carry a
    registered price or a sum of up to four (a total). Anything else is
    still checked as an invented amount.
    """
    if not amounts:
        return text
    totals = {
        sum(combo)
        for size in range(1, 5)
        for combo in itertools.combinations_with_replacement(
            sorted({a.cents for a in amounts}), size
        )
    }
    parts = re.split(r"(?<=[.!?\n])\s+", text)
    kept: list[str] = []
    for sentence in parts:
        words = set(_phrase(sentence).split())
        named = words & _PLAN_WORDS
        products = portfolio.mentioned(_phrase(sentence))
        pool = [a for a in amounts if not products or a.product in products]
        if len(named) == 1:
            pool = [a for a in pool if a.plan in named]
            prices = {a.cents for a in pool}
            quotas = {a.quota for a in pool if a.quota is not None}
        else:
            prices, quotas = totals, set()

        def price(match: re.Match[str], prices: set[int] = prices) -> str:
            cents = int(match.group(1).replace(".", "")) * 100 + int(match.group(2) or 0)
            return "" if cents in prices else match.group(0)

        def quota(match: re.Match[str], quotas: set[int] = quotas) -> str:
            return "" if int(match.group(1).replace(".", "")) in quotas else match.group(0)

        kept.append(_QUOTA_AMOUNT.sub(quota, _BRL_AMOUNT.sub(price, sentence)))
    return " ".join(kept)


def _prose_violation(text: str) -> str | None:
    if violation := commercial_content_violation(text):
        return violation
    canonical = unicodedata.normalize("NFKC", text)
    norm = _phrase(canonical)
    if _JARGON.search(canonical) or _JARGON.search(norm) or _CAP_IDS.search(canonical):
        return "internal_jargon"
    if "{" in canonical or "}" in canonical:
        return "unresolved_placeholder"
    if any(re.search(pattern, norm) for pattern in _PROMISES):
        return "unsupported_promise"
    return None


def asks_customer_name(text: str) -> bool:
    """Recognize the same name request in history and in the outgoing reply."""
    return bool(
        re.search(
            r"\b(?:seu nome|como (?:posso|devo) (?:te )?cham(?:ar|a)|"
            r"com quem (?:eu )?falo)\b",
            _phrase(text),
        )
    )


def _name_evidenced(
    name: str,
    messages: Sequence[str],
    previous_bot: str,
    delivered: bool,
) -> bool:
    target = _normalize_name(name)
    if not target:
        return False
    escaped = re.escape(target)
    return any(
        (delivered and _normalize_name(message) == target and asks_customer_name(previous_bot))
        or bool(
            re.search(
                r"(?<!\w)(?:meu nome e |me chamo |pode me chamar de |sou (?:o |a )?)"
                + escaped
                + r"(?!\w)",
                _normalize_name(message),
            )
        )
        for message in messages
    )


def name_claim_unverified(
    claimed_name: str | None,
    *,
    customer_name: str,
    detected_name: str | None,
    inbound_texts: Sequence[str] = (),
    recent_customer_texts: Sequence[str] = (),
) -> bool:
    """Return True when customer_name_detected is unverified/invented.

    A claim matching turn.customer_name (sanitized via clean_name, including
    non-Latin scripts such as Arabic) or confirmed by the customer in
    conversation messages is allowed; invented names outside both remain
    blocked as name_unverified.
    """
    if claimed_name is None:
        return False
    verified = sanitize_detected_name(claimed_name)
    if verified is None:
        return True
    if detected_name is not None:
        return False
    known = sanitize_detected_name(customer_name) or greeting_name(customer_name)
    if name_matches_known(verified, known):
        return False
    return not any(
        _name_evidenced(verified, (msg,), "", False)
        for msg in (*inbound_texts, *recent_customer_texts)
    )


def _recommended_lines(catalogue: str, reply: str, tiers: Sequence[str]) -> str:
    """Only the plan the AI recommended, when its reply names exactly one.

    20/12/2026: a person recommending the Growth shows the Growth prices, not
    the whole table. With no single plan named, the full catalogue is shown.
    """
    named = [t for t in tiers if re.search(rf"\b{t}\b", reply)]
    if len(named) != 1:
        return catalogue
    lines = [line for line in catalogue.splitlines() if named[0] in _phrase(line).split()]
    return "\n".join(lines) if lines else catalogue


_OFFER_CLAIM = re.compile(
    r"\b(?:fabricamos|vendemos|temos|oferecemos|produzimos|entregamos|"
    r"controlamos|gerenciamos)\s+(?:o |a |os |as |um |uma |uns |umas )?(.{2,60})"
)
_CLAIM_NEGATION = re.compile(
    r"\bnao (?:fabricamos|vendemos|temos|oferecemos|produzimos|entregamos|"
    r"controlamos|gerenciamos)\b"
)
# What FM actually offers, from the approved portfolio/knowledge vocabulary.
# Anything claimed as an FM offer outside this vocabulary is invention,
# whatever the item is; no list of forbidden example items.
_ALLOWED_OFFER_TERMS = (
    "software",
    "solucao",
    "solucoes",
    "automacao",
    "atendimento",
    "atendevendeia",
    "iron fit",
    "kordena",
    "nfcore",
    "nutrisnapia",
    "plataforma",
    "sistema",
    "chat",
    "whatsapp",
    "cobranca",
    "agendamento",
    "venda",
    "vendas",
    "gestao",
    "checkout",
    "plano",
    "planos",
    "link",
    "avaliacao",
    "consulta",
    "suporte",
    "equipe",
    "desenvolvimento",
)


def out_of_context_claim(
    text: str,
    inbound_texts: Sequence[str],
    knowledge: Sequence[tuple[str, str]] = (),
) -> bool:
    """Block claims that FM offers something outside its approved portfolio.

    Generic principle, not an example list: a first-person offer claim
    ("fabricamos/vendemos/temos/oferecemos X") is invention when X carries
    none of the approved portfolio vocabulary and is not in approved
    knowledge. Negated disclaimers ("não fabricamos blocos") are the desired
    answer. The customer naming an item does not make it an FM offer.
    """
    norm = _phrase(text)
    if _CLAIM_NEGATION.search(norm):
        # Disclaimer present; still check any separate positive claim after it.
        norm = _CLAIM_NEGATION.sub(" ", norm, count=1)
    match = _OFFER_CLAIM.search(norm)
    if not match:
        return False
    claimed = match.group(1)
    if any(term in claimed for term in _ALLOWED_OFFER_TERMS):
        return False
    knowledge_text = _phrase(" ".join(q + " " + a for q, a in knowledge))
    return not any(word in knowledge_text for word in claimed.split() if len(word) > 3)


def validate_and_compose(
    output: FmModelOutput,
    *,
    inbound_texts: Sequence[str],
    offers: Sequence[Mapping[str, Any]],
    av_plans: Sequence[Mapping[str, Any]],
    knowledge: Sequence[tuple[str, str]],
    memory: Mapping[str, Any],
    customer_name: str,
    now_iso: str,
    previous_bot: str = "",
    prior_bot_delivered: bool = False,
    last_inbound_id: str = "",
    explicit_human: bool = False,
    recent_customer_texts: Sequence[str] = (),
    recent_assistant_texts: Sequence[str] = (),
) -> GovernedResult:
    """Return only a proposal. Caller persists atomically with outbox/audit.

    Prior delivery, current inbound and catalogue must be server-derived within
    the institutional tenant transaction. No model field can attest consent.
    """
    text = output.reply_text.strip()
    action = output.commercial_action
    products = set(output.products_in_focus)
    if (
        action not in ACTIONS
        or output.intent not in INTENTS
        or not products <= set(portfolio.PRODUCTS)
        or any(k not in authority.CAP_BY_KEY for k in output.capability_ids)
        or len(text) > 1200
        or not text
        or not inbound_texts
    ):
        return _reject("invalid_contract", "Retorne o contrato válido e uma resposta objetiva.")
    checked = _without_registered_amounts(
        _without_customer_counts(text, inbound_texts), registered_amounts(offers, av_plans)
    )
    if violation := _prose_violation(checked):
        return _reject(violation, "Use apenas fatos autorizados; valores e links vêm do backend.")
    if out_of_context_claim(text, inbound_texts, knowledge):
        return _reject(
            "out_of_context",
            "A FM fabrica software e soluções de automação, não esse item. Recuse o "
            "item em uma frase e apresente as soluções FM relevantes ao negócio "
            "do cliente, sem inventar oferta fora do portfólio.",
        )
    # Fail-closed truth guards (01/01/2027 new-customer test): a proposal may
    # not deny the charging/confirmed-receipt journey, deny a mappable
    # sector, or answer a physical out-of-scope request without refusing it
    # (a plan menu is not a refusal). Honest integration limits stay allowed.
    if authority.journey_denial(text):
        return _reject(
            "journey_denial",
            "Não negue a jornada: o AtendeVendeIA conduz até a cobrança e, com "
            "pagamento integrado e configurado, confirma o recebimento pela "
            "fonte autorizada; sem integração, declare esse limite.",
        )
    if authority.sector_denial(text):
        return _reject(
            "sector_denial",
            "Não diga que a FM não tem solução para esse negócio: mapeie o "
            "setor para o AtendeVendeIA configurável ou para a vertical FM "
            "pertinente, com o limite honesto do controle especializado.",
        )
    if any(authority.out_of_scope_request(message) for message in inbound_texts) and not (
        re.search(
            r"\bnao (?:fabricamos|vendemos|consertamos|produzimos|entregamos|fazemos)\b"
            r"|\bnao e (?:isso|o que) (?:que )?a fm\b"
            r"|\bisso a fm nao faz\b"
            r"|\bfm(?: tecnologia)? nao (?:fabrica|vende|conserta|produz|entrega|faz)\b",
            _phrase(text),
        )
        and "software" in _phrase(text)
    ):
        return _reject(
            "out_of_scope_refusal",
            "Recuse o item físico ou serviço de terceiros na primeira resposta, "
            "diga que a FM fabrica software e mapeie o negócio da pessoa, sem "
            "menu de planos.",
        )
    if any(
        authority.CAP_BY_KEY[k].product not in products
        and not (
            k.startswith("gap.") and authority.CAP_BY_KEY[k].state == authority.State.NOT_VERIFIED
        )
        for k in output.capability_ids
    ):
        return _reject("capability_scope", "Associe cada capacidade somente ao produto correto.")
    if output.handoff_reason is not None and action not in (
        "handoff_human",
        "confirm_dev_consultation",
    ):
        return _reject("unexpected_handoff", "Não proponha encaminhamento sem pedido atual.")
    # Known pending capabilities must have a limitation in the prose. This is
    # a conservative high-risk guard, not a proof of arbitrary semantic truth.
    limited = [
        authority.CAP_BY_KEY[k]
        for k in output.capability_ids
        if authority.CAP_BY_KEY[k].state != authority.State.AVAILABLE_CONDITIONAL
    ]
    norm = _phrase(text)
    if _unexecuted_action(text, action):
        return _reject("unexecuted_action", "Não anuncie ação não executada ou não autorizada.")
    if limited and not _READINESS_LIMIT.search(norm):
        return _reject("readiness_boundary", "Explique os limites de liberação de cada capacidade.")
    if products & portfolio.INFORMATION_ONLY and _information_only_violation(text):
        return _reject(
            "information_only_checkout", "Informe que a contratação pelo canal não está liberada."
        )
    # A current single-plan inquiry is stronger evidence than model or historical focus.
    requested_plan = portfolio.av_price_plan(inbound_texts[0]) if len(inbound_texts) == 1 else None
    if requested_plan is not None and not explicit_human:
        if products != {"AtendeVendeIA"} or portfolio.mentioned(text) - {"AtendeVendeIA"}:
            return _reject("current_plan_product", "A pergunta atual é sobre o AtendeVendeIA.")
        if not (
            (action == "show_av_plan_detail" and output.selected_plan_key == requested_plan)
            or (action == "none" and output.intent == "clarification")
        ):
            return _reject("current_plan_action", "Informe somente o plano solicitado.")
    latest = _phrase(inbound_texts[-1])
    current = " ".join(_phrase(m) for m in inbound_texts)
    if (
        products == {"Iron Fit Core"}
        and action in {"send_checkout_link", "list_iron_plans"}
        and (
            portfolio.iron_network(current)
            or (action == "send_checkout_link" and portfolio.iron_budget_single_unit(current))
        )
    ):
        return _reject(
            "iron_network_consultation", "Redes do Iron Fit precisam de avaliação da equipe."
        )
    blocked_link = any(
        _INBOUND_LINK.search(unicodedata.normalize("NFKC", m)) for m in inbound_texts
    )
    active = [o for o in offers if o.get("active") is not False]
    av_offers = [o for o in active if portfolio.offer_product(o) == "AtendeVendeIA"]
    verified = _verified_fm_av_plans(av_offers, av_plans)
    append = ""
    pending_action: str | None = None
    pending_offer_id: str | None = None
    pending_plan_key: str | None = None
    handoff = False
    reason: str | None = None
    audit_event: str | None = None
    if action in ("list_av_plans", "show_av_plan_detail"):
        # An information-only product (e.g. NFCore cited for the fiscal side
        # of a B2B business) may share the focus with the AV catalogue; the
        # information-only checkout guard above still applies to the whole
        # reply. Any other sellable product in focus keeps failing closed.
        if (
            "AtendeVendeIA" not in products
            or not products - {"AtendeVendeIA"} <= portfolio.INFORMATION_ONLY
            or verified is None
        ):
            return _reject("av_catalog_unverified", "Não informe condições não reconciliadas.")
        if action == "list_av_plans":
            if _needs_plan_block(
                text,
                [format_brl(cents) for _, cents, _ in verified],
                inbound_texts,
                recent_assistant_texts,
            ):
                append = "\n".join(
                    f"{name}: {format_brl(cents)}/mês — {quota:,} respostas de IA/mês.".replace(
                        f"{quota:,} respostas", f"{quota:,}".replace(",", ".") + " respostas"
                    )
                    for name, cents, quota in verified
                )
            pending_action = "awaiting_plan_choice"
        else:
            if output.selected_plan_key not in AV_KEYS:
                return _reject("plan_unknown", "Identifique o plano cadastrado.")
            key = output.selected_plan_key
            assert key is not None
            named_plans = set(current.split()) & {"essencial", "profissional", "escala"}
            if named_plans and named_plans != {key.removeprefix("av-")}:
                return _reject(
                    "plan_scope", "Apresente o plano pedido ou compare os planos cadastrados."
                )
            name, cents, quota = verified[AV_KEYS.index(key)]
            pretty_quota = f"{quota:,}".replace(",", ".")
            append = (
                f"{name}: {format_brl(cents)}/mês — {pretty_quota}" + " respostas de IA/mês. "
                "A franquia conta respostas geradas pela IA, não clientes."
            )
            # Establish a pending checkout only when a concrete selected plan
            # was actually offered for checkout in the delivered response.
            matches = [o for o in av_offers if _phrase(str(o.get("name"))) == _phrase(name)]
            if len(matches) == 1 and _checkout_question(text):
                pending_action = "awaiting_checkout_confirmation"
                pending_offer_id = str(matches[0].get("id"))
                pending_plan_key = key
    elif action == "list_iron_plans":
        iron = portfolio.iron_catalog_text(active)
        if products != {"Iron Fit Core"} or iron is None:
            return _reject("iron_catalog_unverified", "Não informe condições não reconciliadas.")
        # 24/12/2026: student and AI ceilings and the 30-day trial are published
        # facts rendered here, never written by the model.
        append = _recommended_lines(
            iron + "\n" + portfolio.iron_plan_facts_text(),
            norm,
            ("start", "growth", "scale", "enterprise"),
        )
        pending_action = "awaiting_plan_choice"
    elif action == "list_kordena_plans":
        kordena = portfolio.kordena_catalog_text(active)
        if products != {"Kordena"} or kordena is None:
            return _reject("kordena_catalog_unverified", "Não informe condições não reconciliadas.")
        append = _recommended_lines(kordena, norm, tuple(portfolio._KORDENA_TIER_KEYS))
        pending_action = "awaiting_plan_choice"
    elif action == "show_info_only_pricing":
        if len(products) != 1 or not products <= portfolio.INFORMATION_ONLY:
            return _reject("pricing_scope", "Identifique o produto informativo.")
        info_product = next(iter(products))
        expected = f"{portfolio.PREFIX}{info_product} | {portfolio.PRICE_QUESTION}"
        rows = [
            a
            for q, a in knowledge
            if q == expected
            and not portfolio.has_link(a)
            and not _LINK.search(a)
            and 0 < len(a) <= 700
        ]
        append = (rows[0] + "\n" if len(rows) == 1 else "") + portfolio.sale_blocked(info_product)
    elif action == "send_checkout_link":
        matches = [o for o in active if str(o.get("id")) == output.selected_offer_id]
        if len(matches) != 1 or not portfolio.checkout_allowed(matches[0]):
            return _reject("checkout_not_allowed", "Não envie checkout não autorizado.")
        offer = matches[0]
        product = portfolio.offer_product(offer)
        mentioned = portfolio.mentioned(current)
        if product is None or products != {product} or (mentioned and mentioned != {product}):
            return _reject("checkout_scope", "Confirme o produto e plano escolhidos pelo cliente.")
        if product == "AtendeVendeIA" and verified is None:
            return _reject("av_catalog_unverified", "O plano precisa de reconciliação.")
        if product == "Iron Fit Core" and portfolio.iron_catalog_text(active) is None:
            return _reject("iron_catalog_unverified", "O plano precisa de reconciliação.")
        if product == "Kordena" and portfolio.kordena_catalog_text(active) is None:
            return _reject("kordena_catalog_unverified", "O plano precisa de reconciliação.")
        # 20/12/2026: whether the customer wants the link now is the AI's reading
        # of the conversation, not a list of phrases. The backend checks facts:
        # the conversation settles this exact plan and period, the customer did
        # not just refuse or postpone it, and no outside link came in.
        if blocked_link:
            return _reject("checkout_consent", "Não envie link em resposta a um link recebido.")
        if _REFUSAL.search(latest):
            return _reject("checkout_refused", "O cliente recusou ou adiou o link agora.")
        if not plan_in_conversation(
            offer,
            active,
            inbound_texts,
            # A customer who changed the subject is not answering the last offer.
            previous_bot if prior_bot_delivered and not output.topic_switched else "",
            recent_customer_texts,
        ):
            return _reject("checkout_plan_unclear", "Plano e período ainda não estão claros.")
        checkout_cents = offer.get("price_cents")
        if (
            not isinstance(checkout_cents, int)
            or isinstance(checkout_cents, bool)
            or checkout_cents <= 0
            or offer.get("currency") != "BRL"
        ):
            return _reject("checkout_not_allowed", "Não envie checkout não autorizado.")
        append = f"{offer['name']}: {format_brl(checkout_cents)}\n{offer['payment_url']}"
    elif action == "offer_dev_consultation":
        if not _dev_question(text):
            return _reject("consultation_offer", "Peça autorização para encaminhar à equipe.")
        pending_action = "awaiting_dev_consent"
    elif action == "confirm_dev_consultation":
        direct = bool(_DIRECT_DEV.fullmatch(_consent_phrase(latest, development=True)))
        bound = (
            not output.topic_switched
            and _fresh_pending(
                memory,
                previous_bot,
                prior_bot_delivered,
                "awaiting_dev_consent",
                now_iso,
            )
            and _current_consent(latest, development=True)
        )
        # A development evaluation hands the chat to people and silences the
        # AI, so it keeps the explicit consent check.
        blocked = _consent_blocked(_consent_phrase(current, development=True)) or blocked_link
        if blocked or not (direct or bound):
            return _reject("development_consent", "Obtenha consentimento atual inequívoco.")
        handoff, reason = True, authority.DEV_REASON
        audit_event = "fm.commercial.development_requested"
        text = "Vou encaminhar sua solicitação para avaliação da equipe de desenvolvimento."
    elif action == "handoff_human":
        # A refusal revokes earlier evidence in the batch. Only evidence
        # after the last refusal may authorize a new transfer.
        last_refusal = max(
            (
                i
                for i, message in enumerate(inbound_texts)
                if _HANDOFF_REFUSAL.search(_phrase(message))
            ),
            default=-1,
        )
        evidence = inbound_texts[last_refusal + 1 :]
        if output.handoff_reason == "pediu_atendente" and explicit_human:
            if last_refusal == -1 or (
                evidence and _HUMAN_REAFFIRMATION.search(_phrase(evidence[-1]))
            ):
                reason = "pediu_atendente"
        else:
            reason = portfolio.verified_model_handoff(output.handoff_reason, evidence)
        if (
            reason is None
            or bool(set(current.split()) & (_INJECTION_WORDS | {"talvez"}))
            or _HANDOFF_REFUSAL.search(latest)
        ):
            return _reject(
                "handoff_evidence", "Só encaminhe quando houver pedido atual comprovado."
            )
        handoff = True
        text = "Vou encaminhar seu atendimento para a equipe responsável."
    elif action == "none" and output.selected_offer_id and _checkout_question(text):
        matches = [
            o
            for o in active
            if str(o.get("id")) == output.selected_offer_id and portfolio.checkout_allowed(o)
        ]
        if (
            len(matches) == 1
            and products == {portfolio.offer_product(matches[0])}
            and _offer_choice(
                current,
                matches[0],
                active,
            )
        ):
            pending_action = "awaiting_checkout_confirmation"
            pending_offer_id = output.selected_offer_id

    if append and action in (
        "show_av_plan_detail",
        "list_av_plans",
        "list_iron_plans",
        "list_kordena_plans",
    ):
        intro, question = _terminal_question(text)
        if "?" in intro:
            return _reject("catalogue_question", "Use no máximo uma pergunta no final.")
        final = "\n\n".join(part for part in (intro, append, question) if part)
    else:
        final = text + ("\n\n" + append if append else "")
    detected = sanitize_detected_name(output.customer_name_detected)
    if (
        clean_name(customer_name)
        or not detected
        or not _name_evidenced(detected, inbound_texts, previous_bot, prior_bot_delivered)
    ):
        detected = None
    segment = output.detected_segment if output.detected_segment in _SEGMENTS else None
    if segment is None and not output.topic_switched and memory.get("segment") in _SEGMENTS:
        segment = str(memory["segment"])
    projected: dict[str, Any] = {
        "version": "fm-memory-v2",
        "returning_customer": bool(previous_bot) or memory.get("returning_customer") is True,
        "intro_done": memory.get("intro_done") is True or "anaclara" in norm,
        "name_asked": memory.get("name_asked") is True
        or (not clean_name(customer_name) and asks_customer_name(final)),
        "segment": segment,
        "products_in_focus": list(output.products_in_focus),
        "active_capabilities": list(output.capability_ids),
        "pending_action": pending_action,
        "pending_offer_id": pending_offer_id,
        "pending_plan_key": pending_plan_key,
        "pending_dev_consultation": pending_action == "awaiting_dev_consent",
        "dev_consultation_requested": reason == authority.DEV_REASON,
        "last_intent": output.intent,
        "last_inbound_id": last_inbound_id[:100],
        "updated_at": now_iso,
        "response_sha256": hashlib.sha256(final.encode()).hexdigest(),
    }
    if len(json.dumps(projected, ensure_ascii=False).encode()) > 8192:
        return _reject("memory_limit", "Reduza o escopo ao turno atual.")
    return GovernedResult(True, final, handoff, reason, projected, detected, audit_event)
