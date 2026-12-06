"""Versioned FM commercial authority. Facts are not inferred from model prose.

Only the institutional FM conversation may use this projection. Technical evidence
is not a commercial release, and a checkout does not release every capability.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from fm_seller.ai import portfolio
from fm_seller.recovery.optout import normalize

VERSION = "fm-commercial-2026-12-05.1"
AV = "AtendeVendeIA"
IRON = "Iron Fit Core"
NF = "NFCore"
KORDENA = "Kordena"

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
        "atendimento inicial, respostas a dúvidas e qualificação de contatos pelo WhatsApp",
        "com canal conectado e conhecimento configurado; não presta aconselhamento profissional",
        "av_live",
    ),
    Capability(
        "av.selling",
        AV,
        State.AVAILABLE_CONDITIONAL,
        ("venda", "vendas", "vender", "ofertas", "link de compra", "conversao"),
        "apresentação de ofertas e envio de links de compra já cadastrados",
        "não confirma pagamento nem cria checkout sem a integração correspondente",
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
        State.INTERNAL_EVIDENCE,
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
        State.INTERNAL_EVIDENCE,
        (
            "agenda",
            "agendamento",
            "agendamentos",
            "reservas",
            "marcar horario",
            "marcar consulta",
            "horarios disponiveis",
        ),
        "agenda e agendamento de serviços",
        "confirmar a versão liberada e integração de agenda; não promete reserva real",
        "av_schedule",
    ),
    Capability(
        "av.catalog",
        AV,
        State.INTERNAL_EVIDENCE,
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
        State.INTERNAL_EVIDENCE,
        (
            "financeiro",
            "recebimentos",
            "pagamentos",
            "fluxo de caixa",
            "fechamento de caixa",
            "controle financeiro",
            "registro da venda",
        ),
        "gestão comercial e financeira horizontal com vendas e pagamentos",
        "fechamento de caixa específico e integração financeira real exigem validação",
        "av_core",
    ),
    Capability(
        "av.omnichannel",
        AV,
        State.INTERNAL_EVIDENCE,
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
        State.INTERNAL_EVIDENCE,
        ("matricula", "matriculas", "alunos", "cadastro de alunos", "gestao de academia"),
        "gestão de academias, alunos, matrículas e equipe",
        "confirmar versão operacional e capacidades do plano",
        "iron",
    ),
    Capability(
        "iron.reception",
        IRON,
        State.INTERNAL_EVIDENCE,
        ("recepcao", "balcao", "mensalidades", "caixa da academia"),
        "recepção, cobrança, recibos e operação de caixa da academia",
        "a confirmação financeira depende da fonte autorizada",
        "iron",
    ),
    Capability(
        "iron.training",
        IRON,
        State.INTERNAL_EVIDENCE,
        ("treino", "treinos", "equipamentos", "prescricao", "exercicios"),
        "equipamentos e gestão de treinos",
        "prescrição exige profissional habilitado; IA e integrações dependem de liberação",
        "iron",
    ),
    Capability(
        "iron.access",
        IRON,
        State.IN_VALIDATION,
        ("catraca", "catracas", "controle de acesso", "qr code", "portaria"),
        "controle de acesso, terminal e QR",
        "confirmar hardware, integração e homologação antes de contratar",
        "iron",
    ),
    Capability(
        "iron.partners",
        IRON,
        State.IN_VALIDATION,
        ("wellhub", "totalpass", "android", "ios"),
        "integrações de benefícios e distribuição móvel",
        "não afirmar ativação nem compatibilidade sem prova do ambiente e do plano",
        "iron",
    ),
    Capability(
        "kordena.orders",
        KORDENA,
        State.INTERNAL_EVIDENCE,
        ("pedidos", "pdv", "mesas", "comandas", "garcom", "kds", "cozinha", "cardapio"),
        "pedidos, PDV, salão, mesas, comandas e produção por setor",
        "confirmar liberação operacional e configuração do estabelecimento",
        "kordena",
    ),
    Capability(
        "kordena.stock",
        KORDENA,
        State.INTERNAL_EVIDENCE,
        ("estoque", "ingredientes", "validade", "cmv", "receitas", "insumos"),
        "estoque e indicadores financeiros da operação alimentar",
        "confirmar o fluxo disponível e a fonte dos indicadores",
        "kordena",
    ),
    Capability(
        "kordena.delivery",
        KORDENA,
        State.INTERNAL_EVIDENCE,
        ("delivery", "entregas", "motoboy", "expedicao"),
        "delivery próprio e coordenação de expedição",
        "mapas, rotas e integrações exigem configuração e evidência próprias",
        "kordena",
    ),
    Capability(
        "kordena.core",
        KORDENA,
        State.INTERNAL_EVIDENCE,
        ("gerente ia", "gerente inteligente", "gestao de restaurante", "crm", "financeiro"),
        "Gerente IA com visão da operação, CRM e financeiro do restaurante",
        "ações sensíveis dependem de política, permissão e confirmação humana",
        "kordena",
    ),
    Capability(
        "kordena.integrations",
        KORDENA,
        State.IN_VALIDATION,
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
        "Você busca melhorar o atendimento inicial, organizar contatos e consultas "
        "ou gerenciar os processos jurídicos?",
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
        ("loja", "varejo", "comercio", "ecommerce", "e commerce", "boutique"),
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


def _phrase(text: str) -> str:
    return " ".join(normalize(text).split())


def _has(text: str, phrases: Sequence[str]) -> bool:
    return any(re.search(r"\b" + re.escape(term) + r"\b", text) for term in phrases)


def _segment(text: str) -> Segment | None:
    # Specific aesthetic/automotive sectors precede the general health sector.
    return next((s for s in SEGMENTS if _has(text, s.terms)), None)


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


def contextual_product(question: str, previous_bot: str, selected: str | None) -> str | None:
    """Do not carry an old product into a new business or a comparison."""
    text = _phrase(question)
    current = portfolio.mentioned(question)
    if current:
        return next(iter(current)) if len(current) == 1 else None
    if product_staffing_request(question) and _commercial(text):
        return AV
    if _segment(text) or _has(text, ("outro negocio", "outra empresa", "outra solucao")):
        return None
    if _commercial(text):
        bot_products = portfolio.mentioned(previous_bot)
        if len(bot_products) == 1:
            return next(iter(bot_products))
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
            "A FM oferece AtendeVendeIA para atendimento e vendas em diferentes setores; "
            "Iron Fit Core para academias; Kordena para alimentação; e NFCore para a área "
            "fiscal. A aderência depende da necessidade e da versão liberada. "
            "Também avaliamos projetos personalizados com nossa equipe. " + follow_up,
            "portfolio",
            key,
        )

    if _has(text, ("muito caro", "achei caro", "esta caro", "ficou caro", "nao tenho certeza")):
        return Decision(
            "Entendo. Vale avaliar se a solução resolve uma necessidade real do seu negócio "
            "antes de contratar. Qual ponto mais pesa para você: o investimento ou a "
            "aderência ao seu atendimento?",
            "objection",
            key,
        )

    if _has(text, ("nao quero", "nao preciso", "nao tenho interesse", "nao me interessa")):
        return Decision(
            "Tudo bem. Podemos conversar sobre outra necessidade, se você quiser.",
            "declined",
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
    if explicit == NF and _has(text, ("o que e", "o que faz", "fale sobre", "quero conhecer")):
        return None  # Preserve the previously approved NFCore institutional introduction.
    if explicit == AV and _has(
        text, ("o que faz", "como funciona", "para que serve", "na pratica", "vale a pena")
    ):
        # Existing verified explanations are more specific for these queries.
        return None

    matches = [c for c in CAPABILITIES if _has(text, c.terms)]
    # Resolve overlapping vocabulary using explicit product or sector, never a
    # sector alone to infer the customer's need. Fiscal terms stay explicit.
    if explicit:
        matches = [c for c in matches if c.product == explicit or c.state == State.NOT_VERIFIED]
    else:
        matches = [
            c
            for c in matches
            if c.product == AV
            or c.product == NF
            or (segment is not None and c.product == segment.vertical)
        ]
    if current_segment and not matches:
        return Decision(current_segment.question, "qualify_segment", current_segment.key)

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
            return Decision(segment.question, "qualify_segment", key)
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
    if (segment or gaps) and not explicit and not usable:
        usable = [CAPABILITIES[0]]
    parts: list[str] = []
    if usable:
        by_product = {c.product for c in usable}
        for product in sorted(by_product):
            facts = "; ".join(c.fact for c in usable if c.product == product)
            parts.append(f"O {product} pode ajudar com {facts}, conforme configuração.")
            if product == AV and any(c.key == "av.attendance" for c in usable):
                examples = {
                    "legal": "No escritório, ela pode receber novos contatos, esclarecer "
                    "dúvidas administrativas e identificar o assunto para sua equipe.",
                    "vehicle": "No lava-rápido, ela pode explicar serviços e receber pedidos "
                    "de atendimento; isso não equivale ao controle de veículos ou caixa.",
                    "beauty": "Na clínica, ela pode explicar procedimentos cadastrados e "
                    "receber pedidos de horário, sem aconselhamento clínico.",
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
    if gaps:
        facts = "; ".join(c.fact for c in gaps)
        parts.append(f"Já {facts} ainda não têm aderência confirmada.")
    if pending and not gaps and explicit:
        parts.append(
            "Não posso confirmar integração ou operação real sem a evidência correspondente."
        )

    if gaps or (pending and not usable):
        parts.append(DEV_CTA)
        kind = "development_offered"
    elif pending:
        parts.append("Você prefere começar pelo atendimento ou avaliar o fluxo completo?")
        kind = "partial_fit"
    else:
        parts.append("Qual etapa dessa rotina é mais importante para você hoje?")
        kind = "available_fit"
    return Decision(
        " ".join(parts),
        kind,
        key,
        tuple(dict.fromkeys(c.key for c in (*usable, *pending, *gaps))),
    )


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
        "last_inbound_id": message_id,
        "development_requested": (
            decision.kind == "development_requested"
            or previous.get("development_requested") is True
        ),
        "objection_seen": decision.kind == "objection" or previous.get("objection_seen") is True,
    }
