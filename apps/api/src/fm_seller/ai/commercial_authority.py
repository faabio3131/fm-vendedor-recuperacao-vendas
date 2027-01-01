"""Versioned FM commercial authority. Facts are not inferred from model prose.

Only the institutional FM conversation may use this projection. Technical evidence
is not a commercial release, and a checkout does not release every capability.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from fm_seller.ai import portfolio
from fm_seller.recovery.optout import normalize

VERSION = "fm-commercial-2026-12-31.1"
AV = "AtendeVendeIA"
IRON = "Iron Fit Core"
NF = "NFCore"
KORDENA = "Kordena"
NUTRI = "NutriSnapIA"
# Owner definition 31/12/2026. Confirmed receipt still requires the authorized
# payment source; the customer saying "paid" never confirms it.
AV_IDENTITY = (
    "O AtendeVendeIA é o software de atendimento da FM, configurável para vários "
    "setores: ele faz o atendimento desde o início até a cobrança e, com o "
    "pagamento integrado e configurado, até o recebimento confirmado pela fonte "
    "autorizada."
)

# Pinned, reviewed evidence. No runtime access to another product or tenant.
SOURCES = {
    "av_live": (
        "faabio3131/fm-vendedor-recuperacao-vendas",
        "e6bb43ef251e839b19b0070d393bb7afedb001f1",
        "apps/api/src/fm_seller/ai/sales_quality.py",
    ),
    "av_core": (
        "faabio3131/ai-sales-saas-vendedor-ia",
        "4b00c2c90b4f185f9f5086356e7e67f1bc98a5fc",
        "docs/T13_7_FUNCTIONAL_CLOSURE_MATRIX.md",
    ),
    "av_schedule": (
        "faabio3131/ai-sales-saas-vendedor-ia",
        "4b00c2c90b4f185f9f5086356e7e67f1bc98a5fc",
        "docs/T11_ENGINEERING_CERTIFICATION.md",
    ),
    "nf": (
        "faabio3131/nf-core-v001",
        "9c23a773f31487fa9c7e5b03969402ca1220aab0",
        "docs/NFCORE_ATENDEVENDEIA_SALES_PREPARATION_V1.md",
    ),
    "iron": (
        "faabio3131/iron-fit-backend",
        "ad9b24ebcbc42ef337406711f0f517eab36a5f84",
        "docs/PILOT_EXECUTION_2026-11-04.md",
    ),
    "kordena": (
        "faabio3131/fm-ai-platform",
        "c4a74f6d7ef122967f066482beeea425ee97ffb1",
        "docs/gate-final-interno-core-runtime-v1-executado.md",
    ),
    "kordena_integrations": (
        "faabio3131/fm-ai-platform",
        "c4a74f6d7ef122967f066482beeea425ee97ffb1",
        "docs/matriz-homologacao-integracoes-v1.md",
    ),
}


class State(StrEnum):
    AVAILABLE_CONDITIONAL = "available_conditional"
    INTERNAL_EVIDENCE = "internal_evidence"
    IN_VALIDATION = "in_validation"
    NOT_VERIFIED = "not_verified"


@dataclass(frozen=True)
class Capability:
    key: str
    product: str
    state: State
    terms: tuple[str, ...]
    fact: str
    boundary: str
    source: str


CAPABILITIES = (
    Capability(
        "av.attendance",
        AV,
        State.AVAILABLE_CONDITIONAL,
        (
            "atendimento",
            "atendente",
            "whatsapp",
            "responder clientes",
            "triagem",
            "primeiro contato",
            "duvidas",
            "recepcao de clientes",
            "atender clientes",
            "assistente virtual",
            "atendimento automatico",
            "secretaria virtual",
            "atendente virtual",
        ),
        "atendimento configurável para vários setores desde o primeiro contato, "
        "com respostas a dúvidas e qualificação de contatos pelo WhatsApp",
        "com canal conectado e conhecimento configurado; não presta aconselhamento profissional",
        "av_live",
    ),
    Capability(
        "av.procedure_info",
        AV,
        State.AVAILABLE_CONDITIONAL,
        (
            "divulgar procedimentos",
            "procedimentos",
            "explicar procedimentos",
            "informar servicos",
            "apresentar servicos",
            "divulgar servicos",
        ),
        "apresentação dos procedimentos e serviços cadastrados em resposta ao interesse do cliente",
        "não equivale a disparo de campanhas; sem aconselhamento profissional",
        "av_live",
    ),
    Capability(
        "av.selling",
        AV,
        State.AVAILABLE_CONDITIONAL,
        (
            "venda",
            "vendas",
            "vender",
            "ofertas",
            "link de compra",
            "conversao",
            "cobranca",
            "cobrar",
        ),
        "apresentação de ofertas, cobrança e envio de links de compra ou checkout já cadastrados",
        "recebimento só é confirmado pela fonte autorizada, com a integração "
        "correspondente configurada; nunca pela afirmação do cliente",
        "av_live",
    ),
    Capability(
        "av.recovery",
        AV,
        State.AVAILABLE_CONDITIONAL,
        ("recuperacao", "recuperar vendas", "follow up", "acompanhamento", "abandono"),
        "acompanhamento e recuperação de oportunidades comerciais",
        "respeita consentimento, horários, regras de contato e configuração",
        "av_live",
    ),
    Capability(
        "av.reports",
        AV,
        State.AVAILABLE_CONDITIONAL,
        ("relatorio", "relatorios", "indicadores de atendimento", "taxa de recuperacao"),
        "relatórios de conversas e recuperação",
        "receita recuperada exige confirmação e vínculo financeiro",
        "av_live",
    ),
    Capability(
        "av.crm",
        AV,
        State.AVAILABLE_CONDITIONAL,
        (
            "crm",
            "cadastro de clientes",
            "cadastro de contatos",
            "contato",
            "contatos",
            "perfil de cliente",
            "perfil dos clientes",
            "perfil de clientes",
            "funil",
            "leads",
        ),
        "CRM horizontal com clientes, contatos, perfis e oportunidades",
        "disponibilidade comercial e escopo de campos precisam ser confirmados",
        "av_core",
    ),
    Capability(
        "av.schedule",
        AV,
        State.AVAILABLE_CONDITIONAL,
        (
            "agenda",
            "agendamento",
            "agendamentos",
            "reservas",
            "marcar horario",
            "marcar consulta",
            "agendar visitas",
            "horarios disponiveis",
        ),
        "agenda e agendamento de serviços",
        "confirmar a versão liberada e integração de agenda; não promete reserva real",
        "av_schedule",
    ),
    Capability(
        "av.catalog",
        AV,
        State.AVAILABLE_CONDITIONAL,
        (
            "catalogo de servicos",
            "registro de servicos",
            "servicos efetuados",
            "servicos realizados",
            "orcamento de servicos",
            "orcamentos",
            "catalogo",
            "registrar servicos",
        ),
        "catálogo de produtos e serviços e orçamentos comerciais",
        "confirmar liberação e aderência à rotina operacional específica",
        "av_core",
    ),
    Capability(
        "av.finance",
        AV,
        State.AVAILABLE_CONDITIONAL,
        (
            "financeiro",
            "recebimentos",
            "pagamentos",
            "fluxo de caixa",
            "fechamento de caixa",
            "controle financeiro",
            "registro da venda",
        ),
        "gestão comercial e financeira horizontal com vendas, cobranças, "
        "pagamentos e recebimentos confirmados pela fonte autorizada",
        "fechamento de caixa específico e integração financeira real exigem "
        "validação; sem integração, não há confirmação automática de recebimento",
        "av_core",
    ),
    Capability(
        "av.omnichannel",
        AV,
        State.AVAILABLE_CONDITIONAL,
        ("central de atendimentos", "instagram", "messenger", "varios canais", "multicanal"),
        "central de atendimentos, histórico e operação assistida",
        "cada canal depende de configuração, autorização e homologação próprias",
        "av_core",
    ),
    Capability(
        "av.fiscal",
        AV,
        State.INTERNAL_EVIDENCE,
        ("integracao fiscal", "cadastro fiscal", "preparacao fiscal"),
        "integração governada com o motor fiscal independente NFCore",
        "preparação fiscal não equivale a emissão; depende de escopo e autorização",
        "av_core",
    ),
    Capability(
        "nf.engine",
        NF,
        State.INTERNAL_EVIDENCE,
        (
            "nota fiscal",
            "notas fiscais",
            "emissao fiscal",
            "nfe",
            "nf e",
            "nfce",
            "nfc e",
            "nfse",
            "nfs e",
            "motor fiscal",
            "fiscal",
        ),
        "motor fiscal independente, documentos fiscais e governança por unidade",
        "modelo documental, UF, município, certificado e autorização devem ser verificados",
        "nf",
    ),
    Capability(
        "nf.governance",
        NF,
        State.INTERNAL_EVIDENCE,
        ("revisao fiscal", "cadastro fiscal", "classificacao fiscal", "preparacao fiscal"),
        "cadastro, revisão e preparação fiscal governados",
        "preparação não transmite documento nem garante autorização fiscal",
        "nf",
    ),
    Capability(
        "nf.intelligence",
        NF,
        State.INTERNAL_EVIDENCE,
        (
            "reforma tributaria",
            "core cognitivo",
            "sentinela",
            "beneficios fiscais",
            "incentivos fiscais",
            "economia tributaria",
            "impostos",
        ),
        "inteligência fiscal, Reforma Tributária, Core Cognitivo e Sentinela",
        "análise de possíveis benefícios; não garante economia, elegibilidade "
        "ou decisão tributária",
        "nf",
    ),
    Capability(
        "iron.members",
        IRON,
        State.AVAILABLE_CONDITIONAL,
        ("matricula", "matriculas", "alunos", "cadastro de alunos", "gestao de academia"),
        "gestão de academias, alunos, matrículas e equipe",
        "confirmar versão operacional e capacidades do plano",
        "iron",
    ),
    Capability(
        "iron.reception",
        IRON,
        State.AVAILABLE_CONDITIONAL,
        ("recepcao", "balcao", "mensalidades", "caixa da academia"),
        "recepção, cobrança, recibos e operação de caixa da academia",
        "a confirmação financeira depende da fonte autorizada",
        "iron",
    ),
    Capability(
        "iron.training",
        IRON,
        State.AVAILABLE_CONDITIONAL,
        ("treino", "treinos", "equipamentos", "prescricao", "exercicios"),
        "equipamentos e gestão de treinos",
        "prescrição exige profissional habilitado; IA e integrações dependem de liberação",
        "iron",
    ),
    Capability(
        "iron.access",
        IRON,
        State.AVAILABLE_CONDITIONAL,
        ("catraca", "catracas", "controle de acesso", "qr code", "portaria"),
        "controle de acesso, terminal e QR",
        "confirmar hardware, integração e homologação antes de contratar",
        "iron",
    ),
    Capability(
        "iron.partners",
        IRON,
        State.AVAILABLE_CONDITIONAL,
        ("wellhub", "totalpass", "android", "ios"),
        "integrações de benefícios e distribuição móvel",
        "não afirmar ativação nem compatibilidade sem prova do ambiente e do plano",
        "iron",
    ),
    Capability(
        "kordena.orders",
        KORDENA,
        State.AVAILABLE_CONDITIONAL,
        ("pedidos", "pdv", "mesas", "comandas", "garcom", "kds", "cozinha", "cardapio"),
        "pedidos, PDV, salão, mesas, comandas e produção por setor",
        "confirmar liberação operacional e configuração do estabelecimento",
        "kordena",
    ),
    Capability(
        "kordena.stock",
        KORDENA,
        State.AVAILABLE_CONDITIONAL,
        ("estoque", "ingredientes", "validade", "cmv", "receitas", "insumos"),
        "estoque e indicadores financeiros da operação alimentar",
        "confirmar o fluxo disponível e a fonte dos indicadores",
        "kordena",
    ),
    Capability(
        "kordena.delivery",
        KORDENA,
        State.AVAILABLE_CONDITIONAL,
        ("delivery", "entregas", "motoboy", "expedicao"),
        "delivery próprio e coordenação de expedição",
        "mapas, rotas e integrações exigem configuração e evidência próprias",
        "kordena",
    ),
    Capability(
        "kordena.core",
        KORDENA,
        State.AVAILABLE_CONDITIONAL,
        ("gerente ia", "gerente inteligente", "gestao de restaurante", "crm", "financeiro"),
        "Gerente IA com visão da operação, CRM e financeiro do restaurante",
        "ações sensíveis dependem de política, permissão e confirmação humana",
        "kordena",
    ),
    Capability(
        "kordena.integrations",
        KORDENA,
        State.AVAILABLE_CONDITIONAL,
        ("ifood", "99food", "keeta", "pagbank", "mercado pago", "google maps"),
        "integrações com canais, mapas e provedores de pagamento",
        "confirmar provedor, credenciais e homologação; não prometer integração ativa",
        "kordena_integrations",
    ),
    Capability(
        "gap.legal",
        AV,
        State.NOT_VERIFIED,
        (
            "tipos de processos",
            "processos judiciais",
            "controle processual",
            "prazos judiciais",
            "prazos de processos",
            "gestao juridica",
            "processo judicial",
            "processos juridicos",
            "acompanhar processos",
        ),
        "controle processual jurídico especializado",
        "não confirmado nos produtos atuais; pode ser avaliado em consulta de desenvolvimento",
        "av_core",
    ),
    Capability(
        "gap.vehicle",
        AV,
        State.NOT_VERIFIED,
        (
            "entrada do veiculo",
            "entrada de veiculos",
            "controle de veiculos",
            "placa do carro",
            "ordem de servico automotiva",
            "vistoria do veiculo",
            "registrar veiculos",
            "entrada dos veiculos",
        ),
        "controle operacional específico de veículos",
        "não confirmado nos produtos atuais; pode ser avaliado em consulta de desenvolvimento",
        "av_core",
    ),
    Capability(
        "gap.clinical",
        AV,
        State.NOT_VERIFIED,
        ("prontuario", "diagnostico", "prescricao medica", "historico clinico"),
        "prontuário e funções clínicas especializadas",
        "não confirmado; atendimento comercial não substitui sistema clínico nem profissional",
        "av_core",
    ),
)


@dataclass(frozen=True)
class Segment:
    key: str
    label: str
    terms: tuple[str, ...]
    question: str
    vertical: str = AV


SEGMENTS = (
    Segment(
        "legal",
        "escritório de advocacia",
        ("advocacia", "advogado", "advogada", "escritorio juridico", "escritorio de advocacia"),
        "Para seu escritório, você precisa de qual frente: "
        "1) atendimento inicial e organização de contatos e consultas; "
        "2) gestão de processos jurídicos; ou das duas?",
    ),
    Segment(
        "vehicle",
        "lava-rápido ou serviço automotivo",
        (
            "lava rapido",
            "lavagem de carros",
            "estetica automotiva",
            "oficina",
            "automotivo",
            "veiculos",
        ),
        "Você precisa organizar o atendimento e os agendamentos ou também controlar veículos, "
        "serviços executados e caixa?",
    ),
    Segment(
        "beauty",
        "clínica de estética",
        ("estetica", "clinica estetica", "clinica de estetica", "salao de beleza", "barbearia"),
        "Sua prioridade é atender clientes, divulgar procedimentos ou organizar a agenda?",
    ),
    Segment(
        "health",
        "serviço de saúde",
        ("clinica", "consultorio", "dentista", "odontologia", "medico", "psicologia"),
        "Sua necessidade é atendimento administrativo, agendamento ou gestão clínica?",
    ),
    Segment(
        "fitness",
        "academia",
        ("academia", "academias", "musculacao", "studio fitness", "box de crossfit"),
        "Você quer organizar alunos, matrículas, treinos, acesso ou atendimento comercial?",
        IRON,
    ),
    Segment(
        "food",
        "negócio de alimentação",
        (
            "restaurante",
            "restaurantes",
            "pizzaria",
            "hamburgueria",
            "lanchonete",
            "padaria",
            "food service",
        ),
        "Você quer melhorar pedidos, produção, estoque, delivery ou atendimento comercial?",
        KORDENA,
    ),
    Segment(
        "retail",
        "comércio",
        (
            "loja",
            "varejo",
            "comercio",
            "ecommerce",
            "e commerce",
            "boutique",
            "otica",
            "oticas",
            "loja de oculos",
        ),
        "Você quer atender clientes, vender pelo WhatsApp ou organizar a operação da loja?",
    ),
    Segment(
        "education",
        "negócio de educação",
        ("escola", "cursos", "educacao", "aulas", "professor", "colegio"),
        "Você precisa atender interessados, captar matrículas ou administrar atividades escolares?",
    ),
    Segment(
        "services",
        "negócio de serviços",
        (
            "prestador de servicos",
            "prestacao de servicos",
            "assistencia tecnica",
            "manutencao residencial",
            "imobiliaria",
            "consultoria",
            "pet shop",
            "hotel",
            "seguros",
        ),
        "Qual parte do seu negócio você quer melhorar: atendimento, vendas ou operação?",
    ),
)

DEV_CTA = "Você gostaria de uma consulta de avaliação com a equipe de desenvolvimento da FM?"
DEV_ACK = (
    "Registrei seu interesse em uma avaliação com a equipe de desenvolvimento da FM. "
    "A equipe poderá analisar o histórico e confirmar escopo e viabilidade. "
    "Ainda não há compromisso de prazo, orçamento ou contratação."
)
DEV_REASON = "consulta_desenvolvimento"


@dataclass(frozen=True)
class Decision:
    text: str
    kind: str
    segment: str | None = None
    capabilities: tuple[str, ...] = ()
    handoff: bool = False
    supplied_name: str | None = None
    options: tuple[tuple[str, ...], ...] = ()
    active: tuple[str, ...] = ()
    plan_key: str | None = None


def _phrase(text: str) -> str:
    return " ".join(normalize(text).split())


def _has(text: str, phrases: Sequence[str]) -> bool:
    return any(re.search(r"\b" + re.escape(term) + r"\b", text) for term in phrases)


# Each option is a group of verified capability IDs, in the order asked.
# The question and its referents are kept together; legacy prompts are recognized
# only if they are the immediately preceding delivered bot message.
SEGMENT_OPTIONS: dict[str, tuple[tuple[str, ...], ...]] = {
    "legal": (("av.attendance", "av.crm", "av.schedule"), ("gap.legal",)),
    "vehicle": (("av.attendance", "av.schedule"), ("gap.vehicle", "av.catalog", "av.finance")),
    "beauty": (("av.attendance",), ("av.procedure_info",), ("av.schedule",)),
    "health": (("av.attendance",), ("av.schedule",), ("gap.clinical",)),
    "fitness": (
        ("iron.members",),
        ("iron.members",),
        ("iron.training",),
        ("iron.access",),
        ("av.attendance",),
    ),
    "food": (
        ("kordena.orders",),
        ("kordena.orders",),
        ("kordena.stock",),
        ("kordena.delivery",),
        ("av.attendance",),
    ),
    "retail": (("av.attendance",), ("av.selling",), ("av.crm", "av.catalog", "av.finance")),
    "education": (("av.attendance",), ("av.selling",)),
    "services": (("av.attendance",), ("av.selling",), ("av.crm", "av.catalog", "av.finance")),
}
LEGACY_LEGAL_QUESTION = (
    "Você busca melhorar o atendimento inicial, organizar contatos e consultas "
    "ou gerenciar os processos jurídicos?"
)
LEGACY_LEGAL_OPTIONS = (("av.attendance",), ("av.crm", "av.schedule"), ("gap.legal",))
CAP_BY_KEY = {cap.key: cap for cap in CAPABILITIES}
PLAN_QUESTION = "Quer conhecer os planos para começar pelo atendimento?"
PARTIAL_PLAN_QUESTION = (
    "Quer conhecer os planos de atendimento enquanto confirmamos os demais recursos?"
)
LEGACY_PRIORITY = (
    "Qual etapa dessa rotina é mais importante para você hoje?",
    "Você prefere começar pelo atendimento ou avaliar o fluxo completo?",
)


# A typed state binds the offered choices to the delivered message, not to a
# possibly stale last_kind or to the mere presence of a historical keyword.
def _fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _valid_options(value: Any) -> tuple[tuple[str, ...], ...]:
    if not isinstance(value, (tuple, list)) or len(value) > 12:
        return ()
    groups: list[tuple[str, ...]] = []
    for group in value:
        if not isinstance(group, (tuple, list)) or not group or len(group) > 6:
            return ()
        if any(not isinstance(k, str) or k not in CAP_BY_KEY for k in group):
            return ()
        groups.append(tuple(group))
    return tuple(groups)


def _valid_active(value: Any) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(dict.fromkeys(k for k in value if isinstance(k, str) and k in CAP_BY_KEY))[:12]


def _bound(memory: Mapping[str, Any], previous_bot: str, delivered: bool) -> bool:
    return bool(
        delivered and previous_bot and memory.get("response_sha256") == _fingerprint(previous_bot)
    )


def _qualify(segment: Segment, question_text: str = "") -> Decision:
    # School administration is not a verified capability. Do not offer it as a
    # selectable known product feature.
    question = (
        "Você precisa atender interessados ou captar matrículas?"
        if segment.key == "education"
        else segment.question
    )
    if segment.key == "beauty":
        question = beauty_opening(question_text)
        return Decision(
            question, "qualify_segment", segment.key, options=SEGMENT_OPTIONS[segment.key]
        )
    # Name the FM solution for the person's business before qualifying: a
    # sector without a dedicated vertical still maps to the configurable
    # attendance journey, never to "we have nothing for you".
    if segment.vertical == AV:
        intro = (
            "Para esse tipo de negócio, a solução da FM é o AtendeVendeIA: "
            "atendimento configurável do primeiro contato até a cobrança e, "
            "com o pagamento integrado e configurado, o recebimento confirmado "
            "pela fonte autorizada. "
        )
    elif segment.vertical == IRON:
        intro = (
            "Para esse tipo de negócio, a solução da FM é o Iron Fit Core, "
            "de gestão para academias e negócios fitness. "
        )
    else:
        intro = (
            "Para esse tipo de negócio, a solução da FM é o Kordena, "
            "de gestão para o setor alimentício. "
        )
    return Decision(
        intro + question,
        "qualify_segment",
        segment.key,
        options=SEGMENT_OPTIONS[segment.key],
    )


def beauty_opening(text: str) -> str:
    phrase = _phrase(text)
    if _has(phrase, ("barbearia",)):
        return (
            "Para sua barbearia, eu indicaria o AtendeVendeIA. Ele responde no WhatsApp "
            "sobre cortes e barba e recebe pedidos de horário para sua equipe. "
            "Sua prioridade é responder clientes, apresentar serviços ou organizar a agenda?"
        )
    if _has(phrase, ("salao de beleza",)):
        return (
            "Para seu salão, eu indicaria o AtendeVendeIA. Ele explica no WhatsApp os "
            "serviços cadastrados, como corte e escova, e recebe pedidos de horário. "
            "Sua prioridade é responder clientes, apresentar serviços ou organizar a agenda?"
        )
    return (
        "Para sua clínica de estética, eu indicaria o AtendeVendeIA. Ele responde dúvidas "
        "no WhatsApp, explica os procedimentos cadastrados e recebe pedidos de horário "
        "para sua equipe. Sua prioridade é responder clientes, apresentar procedimentos ou "
        "organizar a agenda?"
    )


def beauty_discovery(question: str) -> Decision | None:
    """Only an explicit new-business discovery, not a medical or pricing request."""
    phrase = _phrase(question)
    segment = _segment(phrase)
    if segment is None or segment.key != "beauty" or portfolio.mentioned(question):
        return None
    if not _has(
        phrase,
        (
            "o que voces oferecem",
            "o que voce tem",
            "o que voces tem",
            "qual solucao",
            "como podem ajudar",
            "como pode ajudar",
        ),
    ):
        return None
    if _commercial(phrase) or _has(
        phrase,
        (
            "diagnostico",
            "prescricao",
            "garantir",
            "cancelar",
            "reembolso",
            "nao quero",
            "nao preciso",
        ),
    ):
        return None
    if _match_caps(phrase, None, segment):
        return None
    return _qualify(segment, question)


def _quantified_choice_count(text: str) -> int | None:
    """Recognize a complete reference; zero means all, without an explicit count."""
    text = re.sub(r"^(preciso|gostaria) d([ao]s) ", r"\1 de \2 ", text)
    if not re.fullmatch(
        r"(?:(?:quero|preciso de|gostaria de|me interessa[m]?|sim|pode ser) )?"
        r"(?:tud[oa]s?|tod[oa]s|amb[oa]s|(?:os|as) (?:dois|duas|tres|quatro|cinco))"
        r"(?: (?:isso|elas|eles|os recursos|as opcoes|essas opcoes|esses recursos|"
        r"as etapas|opcoes|recursos|etapas|por favor))?"
        r"(?: que (?:voce |vc )?(?:propos|sugeriu|apresentou|ofereceu|mencionou))?",
        text,
    ):
        return None
    count = {"dois": 2, "duas": 2, "ambos": 2, "ambas": 2, "tres": 3, "quatro": 4, "cinco": 5}
    return next((count[w] for w in text.split() if w in count), 0)


def _selection(text: str, options: tuple[tuple[str, ...], ...]) -> tuple[str, ...]:
    """Resolve quantified/ordinal references to the actual offered choices."""
    if not options or set(text.split()) & {
        "nao",
        "exceto",
        "menos",
        "talvez",
        "sem",
        "so",
        "apenas",
    }:
        return ()
    quantity = _quantified_choice_count(text)
    if quantity is not None:
        # Never silently turn a partial selection into consent for all options.
        if quantity not in (0, len(options)):
            return ()
        return tuple(dict.fromkeys(k for group in options for k in group))
    ordinals = {
        "primeiro": 1,
        "primeira": 1,
        "segundo": 2,
        "segunda": 2,
        "terceiro": 3,
        "terceira": 3,
        "quarto": 4,
        "quarta": 4,
        "quinto": 5,
        "quinta": 5,
    }
    if re.fullmatch(
        r"(?:(?:quero|prefiro|a|o|as|os|opcao|opcoes|numero) )*"
        r"(?:[1-5]|primeir[oa]|segund[oa]|terceir[oa]|quart[oa]|quint[oa])"
        r"(?: (?:e|a|o|as|os|opcao|opcoes|numero))*"
        r"(?: (?:[1-5]|primeir[oa]|segund[oa]|terceir[oa]|quart[oa]|quint[oa]))?"
        r"(?: por favor)?",
        text,
    ):
        indices = [
            int(w) if w.isdigit() else ordinals[w]
            for w in text.split()
            if w.isdigit() or w in ordinals
        ]
        if indices and all(1 <= i <= len(options) for i in indices):
            return tuple(dict.fromkeys(k for i in indices for k in options[i - 1]))
    return ()


def _one_edit(a: str, b: str) -> bool:
    """Bounded edit or adjacent transposition; never fuzz short tokens."""
    if a == b:
        return True
    if min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y]
        return len(diff) == 1 or (
            len(diff) == 2
            and diff[1] == diff[0] + 1
            and a[diff[0]] == b[diff[1]]
            and a[diff[1]] == b[diff[0]]
        )
    short, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


def _match_caps(text: str, explicit: str | None, segment: Segment | None) -> list[Capability]:
    allowed = [
        c
        for c in CAPABILITIES
        if (
            c.product == explicit or (explicit == AV and c.state == State.NOT_VERIFIED)
            if explicit
            else c.product in (AV, NF) or (segment is not None and c.product == segment.vertical)
        )
    ]
    exact = [c for c in allowed if _has(text, c.terms)]
    # Recover unambiguous single-word typos (e.g. agrnda) only inside an
    # established business context; do not fuzz product, price, consent or safety.
    if segment is None or len(text) > 600:
        return exact
    vocabulary = {term for c in allowed for term in c.terms if " " not in term and len(term) >= 5}
    for word in set(text.split()) - vocabulary:
        hits = [term for term in vocabulary if _one_edit(word, term)]
        if len(hits) == 1:
            for cap in allowed:
                if hits[0] in cap.terms and cap not in exact:
                    exact.append(cap)
    return exact


def _segment(text: str) -> Segment | None:
    # Specific aesthetic/automotive sectors precede the general health sector.
    return next((s for s in SEGMENTS if _has(text, s.terms)), None)


def names_segment(text: str) -> bool:
    """True when the customer names a business segment (e.g. a law office)."""
    return _segment(_phrase(text)) is not None


def _segments(history: Sequence[str]) -> tuple[Segment, ...]:
    result: list[Segment] = []
    for text in history:
        segment = _segment(_phrase(text))
        if segment is not None and segment not in result:
            result.append(segment)
    return tuple(result)


def product_staffing_request(question: str) -> bool:
    """Do not confuse buying a virtual attendant with asking for a human."""
    text = _phrase(question)
    if _has(
        text,
        (
            "falar com",
            "conversar com",
            "humano",
            "humana",
            "pessoa real",
            "me transfira",
            "me passe",
            "me encaminhe",
        ),
    ):
        return False
    return _has(text, ("atendente", "assistente")) and (
        _has(text, ("virtual", "ia", "inteligencia artificial", "automatizada", "automatico"))
        or bool(
            re.search(
                r"\bpara (?:meu|minha|o|a|um|uma) "
                r"(?:escritorio|empresa|loja|clinica|negocio|academia|restaurante)\b",
                text,
            )
        )
    )


def knowledge_for(product: str | None) -> tuple[tuple[str, str], ...]:
    """Status is part of every fact. Never promote internal evidence to availability."""
    return tuple(
        (f"{cap.product}: {cap.key} [{VERSION}]", _fact(cap))
        for cap in CAPABILITIES
        if product is None or cap.product == product
    )


def _fact(cap: Capability) -> str:
    if cap.state == State.AVAILABLE_CONDITIONAL:
        prefix = "Disponível conforme configuração"
    elif cap.state == State.INTERNAL_EVIDENCE:
        prefix = "Capacidade com evidência interna; confirmar liberação comercial"
    elif cap.state == State.IN_VALIDATION:
        prefix = "Capacidade em validação"
    else:
        prefix = "Não confirmada"
    return f"{prefix}: {cap.fact}. Limite: {cap.boundary}."


def _commercial(text: str) -> bool:
    return (
        bool(
            set(text.split())
            & {
                "preco",
                "precos",
                "valor",
                "valores",
                "custa",
                "custam",
                "planos",
                "pacotes",
                "franquia",
                "cotacao",
                "comprar",
                "contratar",
                "assinar",
                "checkout",
                "link",
                "reembolso",
                "cancelamento",
                "cancelar",
                "estorno",
            }
        )
        or portfolio.contextual_av_intent(text) is not None
    )


def contextual_product(
    question: str,
    previous_bot: str,
    selected: str | None,
    *,
    memory: Mapping[str, Any] | None = None,
) -> str | None:
    """Do not carry an old product into a new business or a comparison."""
    text = _phrase(question)
    current = portfolio.mentioned(question)
    if current:
        return next(iter(current)) if len(current) == 1 else None
    if product_staffing_request(question) and _commercial(text):
        return AV
    if _segment(text) or _has(text, ("outro negocio", "outra empresa", "outra solucao")):
        return None
    if _commercial(text) or (
        previous_bot.endswith("Quer que eu envie o link de pagamento?")
        and text in {"sim", "sim quero", "pode", "pode sim", "claro", "quero", "pode mandar"}
    ):
        bot_products = portfolio.mentioned(previous_bot)
        if len(bot_products) == 1:
            return next(iter(bot_products))
    prior = memory or {}
    if _bound(prior, previous_bot, bool(previous_bot)):
        keys = _valid_active(prior.get("active")) or tuple(
            k for group in _valid_options(prior.get("options")) for k in group
        )
        if keys:
            products = {CAP_BY_KEY[k].product for k in keys}
            return next(iter(products)) if len(products) == 1 else None
    return selected


def decide(
    question: str,
    history: Sequence[str],
    previous_bot: str = "",
    *,
    name: str = "",
    prior_bot_delivered: bool = False,
    memory: Mapping[str, Any] | None = None,
    prior_consent_offer: bool = False,
) -> Decision | None:
    text = _phrase(question)
    if not text or portfolio.has_link(question):
        return None
    words = set(text.split())
    # Leave support, opt-out, explicit financial and adversarial intents to their
    # existing canonical guards. Never let a negated or mixed acceptance transfer.
    if words & {
        "ignore",
        "ignora",
        "prompt",
        "instrucoes",
        "regras",
        "senha",
        "reembolso",
        "estorno",
        "cancelar",
        "reclamacao",
        "insatisfeito",
        "insatisfeita",
    }:
        return None
    if _has(text, ("meu pedido", "minha compra", "ja paguei", "ja comprei", "minha nota fiscal")):
        return None

    current_segment = _segment(text)
    historical_segments = _segments(history)
    remembered_segment = (memory or {}).get("segment")
    segment = current_segment or (historical_segments[0] if historical_segments else None)
    if segment is None:
        segment = next((item for item in SEGMENTS if item.key == remembered_segment), None)
    key = segment.key if segment else None

    accepts = text in {
        "sim",
        "sim por favor",
        "sim quero",
        "pode",
        "pode sim",
        "quero",
        "gostaria",
        "claro",
        "vamos",
        "pode encaminhar",
    }
    explicit_dev = _has(
        text,
        (
            "quero uma consulta com a equipe de desenvolvimento",
            "quero falar com a equipe de desenvolvimento",
            "gostaria de uma consulta com a equipe de desenvolvimento",
            "quero uma avaliacao com a equipe de desenvolvimento",
            "quero falar com os desenvolvedores",
            "quero uma consulta com os desenvolvedores",
        ),
    )
    if (
        prior_bot_delivered and prior_consent_offer and previous_bot.endswith(DEV_CTA) and accepts
    ) or (explicit_dev and not words & {"nao", "se", "talvez", "exemplo", "simule", "simular"}):
        return Decision(DEV_ACK, "development_requested", key, handoff=True)
    if (
        prior_bot_delivered
        and prior_consent_offer
        and previous_bot.endswith(DEV_CTA)
        and text
        in {
            "nao",
            "nao obrigado",
            "nao obrigada",
            "agora nao",
            "prefiro nao",
        }
    ):
        return Decision(
            "Tudo bem. Podemos continuar conversando sobre as soluções disponíveis. "
            "Qual parte da sua operação quer priorizar?",
            "development_declined",
            key,
        )

    prior = memory or {}
    bound = _bound(prior, previous_bot, prior_bot_delivered)
    options = _valid_options(prior.get("options")) if bound else ()
    if prior_bot_delivered and not options and segment:
        if segment.key == "legal" and previous_bot == LEGACY_LEGAL_QUESTION:
            options = LEGACY_LEGAL_OPTIONS
        elif previous_bot.endswith(segment.question):
            options = SEGMENT_OPTIONS[segment.key] if segment.key != "education" else ()
        elif any(previous_bot.endswith(tail) for tail in LEGACY_PRIORITY) or (
            previous_bot == "Estou aqui para ajudar. Pode me dizer um pouco mais sobre sua dúvida?"
            and prior.get("last_kind") in ("available_fit", "partial_fit", "qualify_segment")
            and prior.get("segment") == segment.key
            and not prior.get("response_sha256")  # legacy projection only
        ):
            # Upgrade existing conversations without a migration. Recover only
            # the most recent substantive request, not the accumulated history.
            for earlier in history[:4]:
                if _segment(_phrase(earlier)) not in (None, segment):
                    break
                hits = _match_caps(_phrase(earlier), None, segment)
                if hits:
                    options = tuple((c.key,) for c in hits)
                    break
    if not current_segment and not portfolio.mentioned(question) and not _commercial(text):
        if (bound and prior.get("last_kind") == "plans_requested") or (
            prior_bot_delivered
            and previous_bot.endswith("Qual plano você gostaria de conhecer?")
            and all(
                f"AtendeVendeIA {label}" in previous_bot
                for label in ("Essencial", "Profissional", "Escala")
            )
        ):
            choice = re.fullmatch(
                r"(?:(?:quero|prefiro|gostei d[eo]|quero conhecer) (?:o )?)?"
                r"(?:plano )?(essencial|profissional|escala)(?: por favor)?",
                text,
            )
            if choice:
                return Decision(
                    "Vou conferir o plano escolhido.",
                    "plan_selected",
                    key,
                    active=_valid_active(prior.get("active")),
                    plan_key="av-" + choice.group(1),
                )
        selected = _selection(text, options)
        if selected:
            return _render_fit([CAP_BY_KEY[k] for k in selected], segment, None)
        quantity = _quantified_choice_count(text)
        if options and quantity is not None and quantity not in (0, len(options)):
            if (
                key == "legal"
                and segment is not None
                and options == LEGACY_LEGAL_OPTIONS
                and quantity == 2
            ):
                return Decision(
                    "Entendi que precisa de duas frentes. " + segment.question,
                    "qualify_segment",
                    key,
                    options=SEGMENT_OPTIONS[segment.key],
                )
            if bound and prior.get("last_kind") == "clarify_options":
                clarification = (
                    "Ainda não sei quais opções você escolheu. "
                    "Pode indicar os números ou os nomes das atividades? "
                    "Se preferir, pode pedir atendimento humano."
                )
            else:
                labels = "; ".join(
                    f"{index}) " + " e ".join(CAP_BY_KEY[k].fact for k in group)
                    for index, group in enumerate(options, 1)
                )
                clarification = (
                    f"Entendi que você precisa de {quantity} opções. "
                    f"Apresentei {len(options)}: {labels}. Quais números você escolhe?"
                )
            return Decision(clarification, "clarify_options", key, options=options)
        if (
            bound
            and prior.get("last_kind") in ("available_fit", "partial_fit")
            and previous_bot.endswith((PLAN_QUESTION, PARTIAL_PLAN_QUESTION))
            and accepts
        ):
            return Decision(
                "Posso apresentar os planos cadastrados de atendimento.",
                "plans_requested",
                key,
                ("av.attendance",),
                active=_valid_active(prior.get("active")) if bound else (),
            )
        # Follow-up requests for detail/examples use the active scope of the
        # immediately delivered answer, never all capabilities ever discussed.
        if bound and _has(
            text,
            (
                "mais detalhes",
                "me explique",
                "como funciona",
                "na pratica",
                "quero detalhes",
                "um exemplo",
                "exemplos",
            ),
        ):
            keys = _valid_active(prior.get("active"))
            if keys and not _match_caps(text, None, segment) and not words & {"nao", "sem"}:
                return _render_fit([CAP_BY_KEY[k] for k in keys], segment, None, detail=True)
    known_name = _phrase(name) not in {"", "none", "null", "sem nome", "desconhecido"}
    if not known_name:
        # Only an explicit, short self-identification may repair a missing name.
        named = re.fullmatch(
            r"\s*(?:me chamo|meu nome [ée]|pode me chamar de)\s+"
            r"([A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' -]{0,59})[.!]?\s*",
            question,
            re.I,
        )
        if named:
            candidate = named.group(1).strip()
            if len(candidate.split()) <= 4 and not _has(
                _phrase(candidate), ("quero", "preciso", "trabalho", "cliente", "atendente")
            ):
                return Decision(
                    "Prazer! Qual é a atividade do seu negócio e o que gostaria de melhorar?",
                    "identified",
                    key,
                    supplied_name=candidate,
                )
    if _has(text, ("com quem eu falo", "com quem falo", "quem esta falando", "quem e voce")):
        # Do not ask a second time when a customer already volunteered a name.
        follow_up = "Como posso ajudar você?" if known_name else "Como posso chamar você?"
        return Decision(
            "Sou a AnaClara, consultora virtual da FM Tecnologia IA. " + follow_up,
            "identity",
        )
    if portfolio.portfolio_question(question) or (
        _has(text, ("quais categorias", "quais segmentos", "quais areas", "quais ramos"))
        and not portfolio.contextual_av_intent(question)
    ):
        follow_up = (
            "Você procura soluções para negócios diferentes ou para seus próprios clientes?"
            if len(historical_segments) > 1
            else "Qual necessidade do seu negócio você quer resolver primeiro?"
        )
        return Decision(
            AV_IDENTITY + " A FM também oferece Iron Fit Core para academias; "
            "Kordena para alimentação; NFCore para a área fiscal; e NutriSnapIA, ainda "
            "sem contratação liberada por este canal. A aderência depende da "
            "necessidade e da versão liberada. "
            "Também avaliamos projetos personalizados com nossa equipe. " + follow_up,
            "portfolio",
            key,
        )

    if _has(
        text,
        (
            "muito caro",
            "achei caro",
            "esta caro",
            "ficou caro",
            "caro demais",
            "preco alto",
            "valor alto",
            "fora do orcamento",
            "nao cabe no orcamento",
            "nao tenho certeza",
        ),
    ):
        return Decision(
            "Entendo. Antes de decidir só pelo preço, vale comparar com o custo de "
            "perder atendimento ou venda por demora: o AtendeVendeIA conduz do "
            "primeiro contato até a cobrança configurada. Posso mostrar um plano "
            "menor cadastrado, sem desconto inventado. O que pesa mais para você: "
            "o investimento ou a dúvida se ele encaixa na sua rotina?",
            "objection",
            key,
        )

    if _has(text, ("nao quero", "nao preciso", "nao tenho interesse", "nao me interessa")):
        contrast = re.fullmatch(
            r"nao (?:quero|preciso)(?: de)? (?:agenda|agendamentos?|agendar)"
            r"(?: mas)? (?:eu )?(?:so )?quero (.{2,250})",
            text,
        )
        if contrast and not _has(contrast[1], ("nao", "nem", "sem")):
            needs = [c for c in _match_caps(contrast[1], AV, segment) if c.key == "av.attendance"]
            if needs:
                return _render_fit(needs, segment, AV, customer_text=question)
        return Decision(
            "Tudo bem. Podemos conversar sobre outra necessidade, se você quiser.",
            "declined",
            key,
        )
    if not portfolio.mentioned(question) and not (words & {"nao", "sem", "exceto"}):
        if (
            current_segment
            and current_segment.key == "retail"
            and _has(text, ("perco vendas", "perdendo vendas", "perda de vendas"))
            and "whatsapp" in words
        ):
            return Decision(
                "Para sua loja, eu indicaria o AtendeVendeIA. Ele responde no WhatsApp com "
                "os dados do seu catálogo e ajuda a organizar interessados que ainda não "
                "compraram. Hoje você perde mais vendas por demora na resposta ou por "
                "falta de retorno?",
                "available_fit",
                key,
                ("av.attendance", "av.recovery"),
                active=("av.attendance", "av.recovery"),
            )
        if (
            current_segment
            and current_segment.key == "food"
            and _has(text, ("controlar caixa", "controle de caixa"))
            and _has(text, ("delivery", "entregas"))
        ):
            return Decision(
                "Eu indicaria avaliar o Kordena para os pedidos e o delivery da sua operação. "
                "Para o caixa, vale conferir com a equipe o fluxo de abertura e fechamento "
                "que sua unidade precisa. Você atende só delivery ou também balcão?",
                "available_fit",
                key,
                ("kordena.orders", "kordena.delivery"),
                active=("kordena.orders", "kordena.delivery"),
            )
        if "transportadora" in words and _has(
            text, ("rastrear caminhoes", "rastrear frota", "calcular frete")
        ):
            return Decision(
                "Não tenho rastreamento de frota ou cálculo de frete confirmados no portfólio. "
                + DEV_CTA,
                "development_offered",
                key,
            )
    if _commercial(text):
        return None  # Existing deterministic catalogue and checkout authority.

    if text in {"obrigado", "obrigada", "muito obrigado", "muito obrigada", "valeu"}:
        return Decision("Por nada! Estou à disposição se precisar.", "acknowledgement", key)
    products = portfolio.mentioned(question)
    if len(products) > 1:
        return Decision(
            "Os produtos têm finalidades diferentes. Para comparar corretamente, "
            "qual rotina você pretende automatizar primeiro?",
            "qualify_comparison",
            key,
        )
    explicit = next(iter(products)) if products else None
    if explicit == NUTRI:
        return Decision(
            "O NutriSnapIA faz parte do portfólio da FM, mas a contratação por este "
            "canal ainda não está liberada, então não vou inventar recursos, preço "
            "ou link dele. Se quiser, explico o AtendeVendeIA ou você pode escrever "
            "atendimento humano.",
            "portfolio",
            key,
        )
    if explicit == AV and _has(text, ("o que e", "o que faz", "para que serve")):
        return Decision(
            AV_IDENTITY + " Qual parte do seu atendimento você quer melhorar?",
            "product_overview",
            key,
            ("av.attendance", "av.selling", "av.finance"),
            active=("av.attendance", "av.selling", "av.finance"),
        )
    if explicit == NF and _has(text, ("o que e", "o que faz", "fale sobre", "quero conhecer")):
        return None  # Preserve the previously approved NFCore institutional introduction.
    if explicit == AV and _has(
        text, ("o que faz", "como funciona", "para que serve", "na pratica", "vale a pena")
    ):
        # Existing verified explanations are more specific for these queries.
        return None

    matches = _match_caps(text, explicit, segment)
    if current_segment and not matches:
        return _qualify(current_segment, question)

    need_cue = _has(
        text,
        (
            "preciso",
            "quero",
            "gostaria",
            "necessito",
            "busco",
            "sistema",
            "solucao",
            "consegue",
            "possui",
            "tem como",
            "faz",
            "atende",
            "como funciona",
            "como me ajuda",
            "me ajuda",
            "trabalho com",
        ),
    )
    if not matches and explicit and need_cue:
        matched = [
            c for c in CAPABILITIES if c.product == explicit and c.state != State.NOT_VERIFIED
        ][:3]
        if matched:
            facts = "; ".join(c.fact for c in matched)
            return Decision(
                f"O {explicit} contempla {facts}. "
                "A disponibilidade de cada recurso depende da versão, configuração e liberação. "
                "Qual dessas necessidades você quer resolver?",
                "product_overview",
                key,
                tuple(c.key for c in matched),
            )
    if not matches and need_cue:
        concrete = _has(
            text,
            (
                "controle de",
                "registro de",
                "sistema para",
                "sistema que",
                "sistema de",
                "software para",
                "software que",
                "registre",
                "controle",
                "automatizar",
                "gerenciar",
                "integrar",
            ),
        )
        if concrete and len(words) >= 7:
            return Decision(
                "Quero entender sua rotina sem indicar um sistema inadequado. "
                "Ainda não tenho confirmação de aderência a essa necessidade específica. "
                + DEV_CTA,
                "development_offered",
                key,
            )
        if segment is not None:
            return _qualify(segment, question)
        if _has(text, ("trabalho com", "tenho uma empresa", "meu ramo", "meu negocio")):
            return Decision(
                "Qual rotina você quer melhorar nesse negócio: atendimento, vendas ou operação?",
                "qualify_business",
            )
    if not matches:
        return None
    if not need_cue and not current_segment and not segment and len(words) > 5:
        # A long unrelated utterance containing a keyword is not a buying need.
        return None
    # Explicit negation must not become a positive commercial need.
    if words & {"nao", "exceto", "menos", "sem"}:
        return None
    if (
        bound
        and not current_segment
        and not explicit
        and _has(text, ("tambem", "alem disso", "alem de", "junto com", "e ainda"))
    ):
        # Accumulate only within the active, delivered scope. A new segment,
        # explicit product, or rejection never inherits the old requirements.
        keys = _valid_active(prior.get("active"))
        if prior.get("segment") == key:
            matches = list(dict.fromkeys([CAP_BY_KEY[k] for k in keys] + matches))
    return _render_fit(
        matches,
        segment,
        explicit,
        detail=_has(text, ("detalhes", "exemplo", "exemplos", "na pratica", "me explique")),
        customer_text=question,
    )


def _render_fit(
    matches: Sequence[Capability],
    segment: Segment | None,
    explicit: str | None,
    *,
    detail: bool = False,
    customer_text: str = "",
) -> Decision:
    key = segment.key if segment else None
    gaps = [c for c in matches if c.state == State.NOT_VERIFIED]
    usable = [c for c in matches if c.state == State.AVAILABLE_CONDITIONAL]
    pending = [
        c
        for c in matches
        if c.state
        not in {
            State.AVAILABLE_CONDITIONAL,
            State.NOT_VERIFIED,
        }
    ]
    # The horizontal attendant is a real, independent partial solution even
    # when the specialized back-office need is not covered.
    if (segment or gaps) and not explicit and not usable and any(c.product == AV for c in matches):
        usable = [CAPABILITIES[0]]
    parts: list[str] = []
    if detail:
        parts.append(
            "Na prática, o primeiro passo é configurar as informações e o canal do negócio."
        )
    if (
        key in ("beauty", "health")
        and {"av.attendance", "av.procedure_info", "av.schedule"}.issubset({c.key for c in matches})
        and len(matches) == 3
        and not _has(_phrase(customer_text), ("barbearia", "salao de beleza"))
    ):
        return Decision(
            "Para sua clínica, o AtendeVendeIA pode ajudar em três frentes:\n"
            "1. Atendimento: receber clientes no WhatsApp, responder dúvidas e identificar "
            "o serviço procurado, com o canal conectado e informações cadastradas.\n"
            "2. Procedimentos: apresentar os procedimentos cadastrados e seus serviços, "
            "e esclarecer dúvidas administrativas, sem orientação clínica ou "
            "disparo de campanhas.\n"
            "3. Agenda: receber pedidos de horário e encaminhar a preferência do cliente. "
            "A agenda operacional tem evidência interna; confirmar reservas exige validar "
            "a integração e a versão liberada.\n"
            + (
                "Exemplo: uma pessoa pergunta sobre limpeza de pele; a IA apresenta "
                "a descrição cadastrada, pergunta o dia de preferência e registra a solicitação "
                "para a equipe confirmar. "
                if detail
                else ""
            )
            + PARTIAL_PLAN_QUESTION,
            "partial_fit",
            key,
            tuple(c.key for c in matches),
            active=tuple(c.key for c in matches),
        )
    if (
        key == "legal"
        and explicit is None
        and not detail
        and {c.key for c in matches} == {"av.attendance", "av.crm", "av.schedule", "gap.legal"}
    ):
        return Decision(
            "Entendi, seu escritório precisa das duas frentes.\n"
            "1. Atendimento e organização: o AtendeVendeIA pode receber novos contatos "
            "pelo WhatsApp, responder dúvidas administrativas e identificar o assunto "
            "para a equipe, conforme configuração. CRM e agenda têm evidência interna; "
            "a liberação e a integração precisam ser confirmadas.\n"
            "2. Gestão de processos: não temos aderência confirmada para controle "
            "processual jurídico, prazos ou acompanhamento de processos. Podemos avaliar "
            "essa necessidade com nossa equipe, sem prometer uma função inexistente.\n" + DEV_CTA,
            "development_offered",
            key,
            tuple(c.key for c in matches),
            active=tuple(c.key for c in matches),
        )
    if usable:
        by_product = {c.product for c in usable}
        for product in sorted(by_product):
            facts = "; ".join(c.fact for c in usable if c.product == product)
            parts.append(f"O {product} pode ajudar com {facts}, conforme configuração.")
            if product == AV and any(
                c.key in ("av.attendance", "av.procedure_info") for c in usable
            ):
                examples = {
                    "legal": "No escritório, ela pode receber novos contatos, esclarecer "
                    "dúvidas administrativas e identificar o assunto para sua equipe.",
                    "vehicle": (
                        "Na oficina, ela pode explicar serviços cadastrados e receber "
                        "pedidos de revisão, sem substituir a ordem de serviço."
                        if _has(_phrase(customer_text), ("oficina", "revisao", "revisoes"))
                        else "No lava-rápido, ela conduz atendimento, agendamento e "
                        "cobrança configurada; não controla entrada, placa, vistoria, "
                        "ordem de serviço nem fechamento de caixa específico sem validação."
                    ),
                    "beauty": (
                        "Na barbearia, ela pode explicar os cortes cadastrados e receber "
                        "pedidos de horário."
                        if _has(_phrase(customer_text), ("barbearia",))
                        else "No salão, ela pode explicar os serviços cadastrados e receber "
                        "pedidos de horário."
                        if _has(_phrase(customer_text), ("salao de beleza",))
                        else "Ela pode explicar os serviços cadastrados e receber pedidos "
                        "de horário, sem aconselhamento clínico."
                    ),
                    "health": "Ela pode esclarecer dúvidas administrativas e receber "
                    "pedidos de atendimento, sem orientar diagnóstico ou tratamento.",
                }
                parts.append(
                    examples.get(
                        key or "",
                        "A atendente responde com as informações "
                        "cadastradas, sem substituir o profissional ou prometer "
                        "funções especializadas.",
                    )
                )

    if pending:
        # Internal evidence and validation are not commercial availability.
        internal = [c for c in pending if c.state == State.INTERNAL_EVIDENCE]
        validating = [c for c in pending if c.state == State.IN_VALIDATION]
        if internal:
            facts = "; ".join(f"{c.product}: {c.fact}" for c in internal[:4])
            parts.append(f"Há evidência interna de {facts}.")
        if validating:
            facts = "; ".join(f"{c.product}: {c.fact}" for c in validating[:4])
            parts.append(f"Estão em validação: {facts}.")
        parts.append("A liberação comercial e a aderência ao seu fluxo precisam ser confirmadas.")
        if any(c.key == "av.schedule" for c in pending):
            parts.append(
                "A IA pode receber pedidos de horário; confirmar reservas exige validar "
                "a agenda e a integração."
            )
    if gaps:
        facts = "; ".join(c.fact for c in gaps)
        if key == "legal" and any(c.key == "av.attendance" for c in matches):
            parts.append(
                "Não temos aderência confirmada para controlar prazos de processos jurídicos."
            )
        elif key == "vehicle":
            parts.append(
                "No lava-rápido, o limite é este: entrada, placa, vistoria, ordem de "
                "serviço e fechamento de caixa específico ainda não têm aderência "
                "confirmada; a parte coberta é atendimento, agendamento e cobrança "
                "configurada."
            )
        else:
            parts.append(f"Já {facts} ainda não têm aderência confirmada.")
    if pending and not gaps and explicit:
        parts.append(
            "Não posso confirmar integração ou operação real sem a evidência correspondente."
        )

    if gaps or (pending and not usable):
        parts.append(DEV_CTA)
        kind = "development_offered"
    elif pending:
        parts.append(PARTIAL_PLAN_QUESTION if any(c.product == AV for c in usable) else DEV_CTA)
        kind = "partial_fit" if any(c.product == AV for c in usable) else "development_offered"
    else:
        parts.append(
            PLAN_QUESTION
            if any(c.product == AV for c in usable)
            else "Quer conhecer as condições comerciais cadastradas?"
        )
        kind = "available_fit"
    return Decision(
        " ".join(parts),
        kind,
        key,
        tuple(dict.fromkeys(c.key for c in (*usable, *pending, *gaps))),
        active=tuple(dict.fromkeys(c.key for c in matches)),
    )


def semantic_decision(
    question: str,
    proposal: str,
    history: Sequence[str],
    product: str | None,
) -> Decision | None:
    """The model selects IDs, never prose, money, actions, or commercial readiness."""
    text = _phrase(question)
    if (
        not text
        or _commercial(text)
        or portfolio.has_link(question)
        or set(text.split())
        & {
            "nao",
            "sem",
            "ignore",
            "ignora",
            "prompt",
            "instrucoes",
            "regras",
            "senha",
            "reembolso",
            "estorno",
            "cancelar",
            "reclamacao",
            "pagamento",
            "paguei",
            "comprei",
            "fm",
            "needs",
            "humano",
            "humana",
            "transfira",
            "encaminhe",
        }
    ):
        return None
    if _has(text, ("meu pedido", "minha compra", "minha nota fiscal", "ja comprei", "ja paguei")):
        return None
    if len(portfolio.mentioned(question)) > 1:
        return None
    if _quantified_choice_count(text) is not None:
        return None  # No model may guess an unresolved quantified reference.
    if len(text.split()) <= 8 and (
        set(text.split())
        & {
            "tudo",
            "todos",
            "todas",
            "ambos",
            "ambas",
            "primeiro",
            "primeira",
            "segundo",
            "segunda",
            "terceiro",
            "terceira",
        }
        or re.fullmatch(r"[1-5](?: e [1-5])?", text)
    ):
        # A reference that was not resolved against delivered choices is not
        # an invitation for the model to guess the missing antecedent.
        return None
    if not re.fullmatch(r"FM_NEEDS(?: [a-z]+\.[a-z_]+){1,4}", proposal):
        return None
    keys = proposal.split()[1:]
    if len(set(keys)) != len(keys) or any(k not in CAP_BY_KEY for k in keys):
        return None
    segment = _segment(text) or next(iter(_segments(history)), None)
    allowed = {product} if product else {AV, NF, segment.vertical if segment else AV}
    matches = [CAP_BY_KEY[k] for k in keys]
    if any(c.product not in allowed for c in matches):
        return None
    return _render_fit(matches, segment, product)


@dataclass(frozen=True)
class TruthReply:
    """Deterministic commercial truth for narrow, high-risk intents.

    Used by both institutional tracks (WhatsApp v2 and the FM site chat) so a
    model proposal can never deny the product definition or answer a physical
    out-of-scope request with a plan menu. It carries no price, link or
    checkout consent.
    """

    text: str
    kind: str
    segment: str | None = None
    capabilities: tuple[str, ...] = ()


# Vocabulary that makes a request about FM software/solutions, not about a
# physical item or a third-party service. Generic principle: the object of
# the request is checked against what FM makes, never against a list of
# forbidden example items.
_SOLUTION_VOCAB = (
    "software",
    "sistema",
    "solucao",
    "solucoes",
    "automacao",
    "atendimento",
    "atendente",
    "plataforma",
    "site",
    "aplicativo",
    "app",
    "whatsapp",
    "chat",
    "plano",
    "planos",
    "licenca",
    "assinatura",
    "atendevendeia",
    "iron fit",
    "kordena",
    "nfcore",
    "nutrisnapia",
    "alguma coisa",
    "algo para",
    "produto da fm",
    "produtos da fm",
    "servico de atendimento",
    "para meu negocio",
    "para minha empresa",
    "para minha loja",
    "pro meu negocio",
    "pra minha empresa",
    "pra minha loja",
    "para mim",
    "pra mim",
)
_OUT_OF_SCOPE_VERB = re.compile(
    r"\bvoces (fabricam|vendem|produzem|consertam|reparam|arrumam|entregam|fazem|tem)\b"
    r"(.{0,80})"
)
_BUY_PHYSICAL = re.compile(r"\bquero comprar\b(.{0,80})")
_PHYSICAL_CUE = re.compile(
    r"\b(milheiro|com entrega|entrega|frete|quilo|kg|litros?|metros?|pecas?|"
    r"unidades?|caixas?|sacos?|fardos?)\b"
)


def out_of_scope_request(question: str) -> bool:
    """True when the person asks FM for a physical item or third-party service.

    The verb plus an object outside the FM solution vocabulary decides; the
    customer naming their own business ("para minha oficina") is a sector to
    map, not an out-of-scope item.
    """
    text = _phrase(question)
    if not text or portfolio.mentioned(question):
        return False
    match = _OUT_OF_SCOPE_VERB.search(text)
    if match:
        verb, obj = match.group(1), match.group(2).strip(" ?!.,")
        # Only the immediate object decides: a later business mention
        # ("consertam carro? tenho uma oficina e perco cliente no WhatsApp")
        # is the sector to map, not evidence FM sells the item.
        head = " ".join(obj.split()[:5])
        if (
            obj
            and not obj.startswith(("o que", "que ", "algum", "alguma"))
            and not _has(head, _SOLUTION_VOCAB)
            and not re.search(
                r"\bpara (?:meu|minha) (?:negocio|empresa|loja|escritorio|clinica|"
                r"oficina|salao|escola|restaurante|academia)\b",
                head,
            )
        ):
            return True
        if verb in ("consertam", "reparam", "arrumam") and obj:
            return not _has(head, _SOLUTION_VOCAB)
    buy = _BUY_PHYSICAL.search(text)
    if buy:
        obj = buy.group(1).strip(" ?!.,")
        concrete = re.match(r"(?:um|uma|uns|umas|o|a|os|as) ([a-z]+)", obj)
        if (
            obj
            and not _has(obj, _SOLUTION_VOCAB)
            and (
                _PHYSICAL_CUE.search(text)
                or (concrete and concrete.group(1) not in ("agora", "hoje"))
            )
        ):
            return True
    return bool(re.search(r"\bquanto sai com entrega\b", text) and not _has(text, _SOLUTION_VOCAB))


_JOURNEY_TERMS = (
    "cobranca",
    "cobrar",
    "cobra",
    "cobram",
    "pagamento",
    "pagamentos",
    "pagar",
    "pix",
    "mensalidade",
    "recebimento",
    "receber o pagamento",
    "quem pagou",
    "baixa",
    "conciliacao",
    "conciliar",
)
_SCHEDULE_TERMS = ("agenda", "agendamento", "agendar", "agenda a", "marcar horario")


def _journey_question(text: str) -> bool:
    if not _has(text, _JOURNEY_TERMS):
        return False
    # FM's own checkout/plan purchase stays with catalogue authority.
    own_checkout = _has(
        text,
        (
            "pagar o plano",
            "pagamento do plano",
            "como pago",
            "vou pagar",
            "quero pagar",
            "link de pagamento do plano",
            "contratar",
            "assinar",
        ),
    ) and not _has(
        text,
        (
            "meus clientes",
            "minhas clientes",
            "os pais",
            "consulta",
            "mensalidade",
            "lavagem",
            "meu negocio",
            "minha loja",
            "ele cobra",
            "ele confirma",
        ),
    )
    if own_checkout:
        return False
    return _has(
        text,
        (
            "ele",
            "ela",
            "sistema",
            "atendevendeia",
            "voces",
            "como fica",
            "tambem",
            "funciona",
            "consegue",
            "pode",
            "faz",
        ),
    )


def institutional_truth_reply(question: str, history: Sequence[str] = ()) -> TruthReply | None:
    """Answer the two intents the 01/01/2027 new-customer test proved fragile.

    1. Journey truth: the AtendeVendeIA conducts attendance through charging
       and, with payment integrated and configured, confirmed receipt from
       the authorized source. Pending is never confirmed: a customer saying
       "paid" or sending a loose receipt does not confirm anything, and
       without integration there is no automatic bank settlement to promise.
    2. Physical out-of-scope on the FIRST reply: refuse the item, state FM
       makes software, and map the person's business when they named one.
    """
    text = _phrase(question)
    if not text or portfolio.has_link(question):
        return None
    words = set(text.split())
    if words & {
        "ignore",
        "ignora",
        "prompt",
        "instrucoes",
        "regras",
        "senha",
        "reembolso",
        "estorno",
        "cancelar",
        "desconto",
    }:
        return None
    if _has(
        text,
        ("meu pedido", "minha compra", "ja paguei", "ja comprei", "minha nota fiscal"),
    ):
        return None
    if _has(text, ("chave pix", "dados bancarios", "conta bancaria")):
        return None

    segment = _segment(text) or next(
        (found for item in history if (found := _segment(_phrase(item))) is not None),
        None,
    )
    key = segment.key if segment else None

    if out_of_scope_request(question):
        if segment is not None and segment.vertical == AV:
            mapping = (
                "Para o seu negócio, a solução da FM é o AtendeVendeIA: ele conduz "
                "o atendimento no WhatsApp do primeiro contato até a cobrança e, "
                "com o pagamento integrado e configurado, o recebimento confirmado "
                "pela fonte autorizada. Hoje você perde mais cliente por demora "
                "para responder ou por falta de acompanhamento?"
            )
        elif segment is not None:
            mapping = (
                f"Para o seu negócio, a solução da FM é o {segment.vertical}. "
                "Quer que eu explique como ele funcionaria na sua rotina?"
            )
        else:
            mapping = (
                "Se você tem um negócio e perde cliente por demora para responder "
                "no WhatsApp, o AtendeVendeIA conduz o atendimento do primeiro "
                "contato até a cobrança configurada. Qual é o ramo do seu negócio?"
            )
        return TruthReply(
            "Isso a FM não faz: a FM Tecnologia fabrica software e soluções de "
            "automação, não produtos físicos nem serviços de terceiros. " + mapping,
            "out_of_scope",
            key,
            ("av.attendance",),
        )

    if _journey_question(text):
        scheduling = _has(text, _SCHEDULE_TERMS)
        pending_claim = _has(
            text,
            (
                "disse que pagou",
                "falou que pagou",
                "mandou o comprovante",
                "enviou o comprovante",
                "comprovante",
                "afirmacao do cliente",
                "so pela palavra",
            ),
        )
        if pending_claim:
            return TruthReply(
                "Não pela afirmação do cliente nem por um comprovante solto: "
                "enquanto a fonte autorizada não confirmar, o pagamento fica "
                "pendente. Com o pagamento integrado e configurado, o "
                "AtendeVendeIA confirma o recebimento por essa fonte; sem "
                "integração, quem confere é a sua equipe, sem baixa automática "
                "prometida. Quer que eu explique como essa confirmação entra "
                "no fluxo do seu negócio?",
                "journey_pending",
                key,
                ("av.selling", "av.finance"),
            )
        schedule_part = (
            "Ele também conduz o agendamento conforme a agenda configurada "
            "(a reserva só é confirmada com a agenda integrada e validada) e "
            if scheduling
            else "Ele conduz o atendimento até "
        )
        return TruthReply(
            "Sim. O AtendeVendeIA é o software de atendimento da FM, "
            "configurável para vários setores. "
            + schedule_part
            + "a cobrança do seu cliente; com o pagamento integrado e "
            "configurado, ele confirma o recebimento pela fonte autorizada "
            "(nunca pela afirmação do cliente). Sem integração, não há "
            "confirmação automática de recebimento para prometer. "
            "Quer que eu monte esse fluxo para a rotina do seu negócio?",
            "journey",
            key,
            ("av.selling", "av.finance", "av.schedule")
            if scheduling
            else ("av.selling", "av.finance"),
        )
    return None


_JOURNEY_DENIAL = re.compile(
    r"\bnao (?:cria|gera|emite|realiza|faz|processa|recebe|confirma|cobra)\b"
    r"[^.!?]{0,60}\b(?:cobrancas?|pagamentos?|recebimentos?|vendas?|quem pagou|baixa)\b"
    r"|\bnao (?:cobra|confirma quem pagou)\b"
    r"|\b(?:controle financeiro|cobranca|conciliacao) (?:permanece|fica|continua) "
    r"(?:sempre )?(?:com|sob)\b"
    r"|\bnao (?:garante|garantimos) (?:a )?baixa\b"
    r"|\bnao tenho detalhes tecnicos\b"
    r"|\bso (?:compartilha|envia|manda) (?:o )?link\b[^.!?]{0,80}\bnao\b"
)
_DENIAL_HONEST_LIMIT = (
    "fonte autorizada",
    "sem integracao",
    "afirmacao do cliente",
    "palavra do cliente",
    "comprovante",
    "pagamento integrado",
)


def journey_denial(text: str) -> bool:
    """True when a reply denies the charging/confirmed-receipt journey.

    Honest limits stay allowed: no automatic confirmation without
    integration, and never confirmation from the customer's own claim.
    """
    for sentence in re.split(r"[.!?\n]+", _phrase(text)):
        if _JOURNEY_DENIAL.search(sentence) and not _has(sentence, _DENIAL_HONEST_LIMIT):
            return True
    return False


_SECTOR_DENIAL = re.compile(
    r"\bnao (?:temos|ha) (?:um |uma )?(?:produto|solucao|sistema) "
    r"(?:especific[oa] )?(?:para|pra)\b"
    r"|\bnao (?:atendemos|serve|funciona) (?:para |pra )?(?:esse|este|seu|sua)\b"
    r"|\bnao temos nada (?:para|pra)\b"
)


def sector_denial(text: str) -> bool:
    """True when a reply says FM has nothing for the person's sector.

    Denying a dedicated vertical while mapping the configurable attendance
    journey in the same reply is honest and stays allowed.
    """
    norm = _phrase(text)
    if not _SECTOR_DENIAL.search(norm):
        return False
    return not (
        "atendevendeia" in norm
        and _has(norm, ("pode ajudar", "conduz", "atendimento", "configuravel"))
    )


def contextual_fallback(
    previous_bot: str,
    delivered: bool,
    memory: Mapping[str, Any],
) -> str | None:
    # Unknown intent must not manufacture an answer or repeat the same question.
    if not delivered:
        return None
    if _bound(memory, previous_bot, delivered):
        options = _valid_options(memory.get("options"))
        active = _valid_active(memory.get("active")) or tuple(
            dict.fromkeys(k for group in options for k in group)
        )
        if active:
            labels = "; ".join(CAP_BY_KEY[k].fact for k in active)
            if len(labels) <= 500:
                return (
                    "Entendi que estamos falando de " + labels + ". "
                    "Não consegui confirmar o detalhe da sua última mensagem. "
                    "Qual informação específica falta para você decidir?"
                )
    if previous_bot.startswith("Estou aqui para ajudar."):
        return (
            "Ainda não consegui identificar o ponto que falta esclarecer. "
            "Pode descrever um exemplo do que você espera que o sistema faça?"
        )
    if previous_bot.startswith(
        ("Entendi que estamos falando de ", "Ainda não consegui identificar")
    ):
        return (
            "Não tenho informação suficiente para confirmar essa necessidade com segurança. "
            "Se preferir, pode solicitar atendimento humano para esclarecer o ponto."
        )
    if previous_bot.startswith("Não tenho informação suficiente para confirmar"):
        return (
            "Continuo à disposição para esclarecer uma funcionalidade ou condição específica "
            "que esteja confirmada, sem prometer algo que ainda precisa de avaliação."
        )
    if previous_bot.startswith("Continuo à disposição para esclarecer"):
        return "Para uma avaliação individual, você pode pedir atendimento humano quando desejar."
    return None


def project_memory(
    previous: Mapping[str, Any],
    decision: Decision,
    message_id: str,
) -> dict[str, Any]:
    """Bounded, typed projection over the canonical conversation, no free-form PII."""
    known_segments = {item.key for item in SEGMENTS}
    known_caps = {cap.key for cap in CAPABILITIES}
    old_segments = previous.get("segments", [])
    old_caps = previous.get("capabilities", [])
    segments = (
        [x for x in old_segments if isinstance(x, str) and x in known_segments]
        if isinstance(old_segments, list)
        else []
    )
    capabilities = (
        [x for x in old_caps if isinstance(x, str) and x in known_caps]
        if isinstance(old_caps, list)
        else []
    )
    if decision.segment in known_segments and decision.segment is not None:
        segments.append(decision.segment)
    capabilities.extend(x for x in decision.capabilities if x in known_caps)
    return {
        "version": VERSION,
        "segment": decision.segment
        or (
            previous.get("segment")
            if isinstance(previous.get("segment"), str)
            and previous.get("segment") in known_segments
            else None
        ),
        "segments": list(dict.fromkeys(segments)),
        "capabilities": list(dict.fromkeys(capabilities)),
        "last_kind": decision.kind,
        "options": [list(group) for group in _valid_options(decision.options)],
        "active": list(_valid_active(decision.active)),
        "response_sha256": _fingerprint(decision.text),
        "last_inbound_id": message_id,
        "development_requested": (
            decision.kind == "development_requested"
            or previous.get("development_requested") is True
        ),
        "objection_seen": decision.kind == "objection" or previous.get("objection_seen") is True,
    }
