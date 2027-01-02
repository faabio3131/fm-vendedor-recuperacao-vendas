"""Porta do modelo de IA do vendedor.

O modelo só propõe texto. Ele nunca recebe credenciais e nunca decide preço, desconto, prazo
ou link: isso vem do cadastro de ofertas do cliente e é inserido pelo sistema (ver seller.py).
Em dev/teste há um simulador por regras. Sem adaptador real (staging/produção), a conversa vai
para uma pessoa em vez de a plataforma fingir que a IA respondeu.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from fm_seller.ai.fm_cognition import FmCognitiveModel, FmModelContext, FmProposal
from fm_seller.config import Settings
from fm_seller.recovery.optout import normalize

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class OfferView:
    id: str
    name: str
    description: str
    price_text: str  # já formatado pelo sistema; o modelo não calcula nem inventa valor


@dataclass(frozen=True)
class AiContext:
    persona: str
    customer_name: str
    offers: tuple[OfferView, ...]
    history: tuple[tuple[str, str], ...]  # (customer|assistant, texto), do mais antigo ao mais novo
    pilot_greeting: bool = False  # saudação governada, sem ofertas
    pilot_demo: bool = False  # pré-vendas FM para o contato autorizado
    # Perguntas e respostas cadastradas pelo cliente (pergunta, resposta), só as ativas.
    knowledge: tuple[tuple[str, str], ...] = ()
    fm_portfolio: bool = False
    assisted_sale: bool = False
    fm_managed_web: bool = False  # server-authorized FM site, not general subscribers
    conversational: bool = False  # cliente do SaaS sem respostas prontas por palavra


@dataclass(frozen=True)
class AiReply:
    """`text` pode usar {oferta}, {preco} e {link}; o sistema preenche a partir de `offer_id`."""

    text: str
    offer_id: str | None = None
    handoff: bool = False
    handoff_reason: str | None = None
    tokens_in: int = 0  # uso informado pelo provedor (medição de custo); 0 se não informado
    tokens_out: int = 0


class AiModel(Protocol):
    available: bool

    def reply(self, ctx: AiContext) -> AiReply: ...


@dataclass
class SimulatedAiModel:
    """Só dev/teste: regras fixas, sem modelo de verdade."""

    available: bool = True
    forced: AiReply | None = None
    calls: list[AiContext] = field(default_factory=list)

    def reply(self, ctx: AiContext) -> AiReply:
        self.calls.append(ctx)
        if self.forced is not None:
            return self.forced
        last = normalize(ctx.history[-1][1]) if ctx.history else ""
        offer = next(
            (o for o in ctx.offers if normalize(o.name) and normalize(o.name) in last),
            ctx.offers[0] if ctx.offers else None,
        )
        if offer is None:
            return AiReply("", handoff=True, handoff_reason="sem_ofertas")
        words = set(last.split())
        if words & {"link", "comprar", "quero", "pagar", "fechar"}:
            return AiReply("Perfeito! Aqui está o link para {oferta}: {link}", offer.id)
        if words & {"preco", "valor", "quanto", "custa"}:
            return AiReply("{oferta} custa {preco}. Quer que eu envie o link?", offer.id)
        return AiReply("Oi! Posso te ajudar com {oferta}? Me conta o que você procura.", offer.id)


class UnavailableAiModel:
    available = False

    def reply(self, ctx: AiContext) -> AiReply:
        raise RuntimeError("Nenhum modelo de IA real está habilitado nesta instalação.")


class FallbackAiModel:
    """Tenta o modelo principal e, se ele falhar de vez, o modelo reserva (mesma chave)."""

    def __init__(self, primary: AiModel, fallback: AiModel) -> None:
        self._primary = primary
        self._fallback = fallback
        self.available = primary.available

    def reply(self, ctx: AiContext) -> AiReply:
        try:
            return self._primary.reply(ctx)
        except Exception as exc:
            log.warning(
                "modelo principal falhou; usando reserva", extra={"ctx": {"erro": str(exc)[:120]}}
            )
            return self._fallback.reply(ctx)

    def _primary_fm_context(self, ctx: FmModelContext) -> FmModelContext:
        return ctx

    def reply_fm(self, ctx: FmModelContext) -> FmProposal:
        # A malformed/unsafe proposal is a semantic rejection, not a reason to
        # bypass the orchestrator's single corrective attempt via the reserve.
        primary = self._primary
        reserve = self._fallback
        if not isinstance(primary, FmCognitiveModel) or not primary.available:
            return FmProposal(problem="provider_error")
        result = primary.reply_fm(self._primary_fm_context(ctx))
        if (
            result.problem != "provider_error"
            or not isinstance(reserve, FmCognitiveModel)
            or not reserve.available
        ):
            return result
        if ctx.deadline is not None and time.monotonic() >= ctx.deadline:
            return result
        log.warning("modelo institucional principal indisponível; usando reserva")
        try:
            fallback = reserve.reply_fm(ctx)
        except Exception:
            # Keep known primary usage even if the reserve cannot return a
            # proposal. Missing provider telemetry must not be invented.
            log.warning("modelo institucional reserva indisponível")
            return result
        return replace(
            fallback,
            tokens_in=result.tokens_in + fallback.tokens_in,
            tokens_out=result.tokens_out + fallback.tokens_out,
        )

    def __getattr__(self, name: str) -> Any:  # transcribe, model, with_limits...: segue o principal
        return getattr(self._primary, name)


class InstitutionalFallbackAiModel(FallbackAiModel):
    """Reuse the existing fallback and isolate the second provider to institutional text."""

    # Leave room for the local response path within the 15-second target.
    # HTTP client timeouts bound individual operations, not wall-clock delivery.
    fm_turn_budget_seconds = 14.0
    _fm_primary_slice_seconds = 5.0

    def _primary_fm_context(self, ctx: FmModelContext) -> FmModelContext:
        if ctx.deadline is None:
            return ctx
        return replace(
            ctx, deadline=min(ctx.deadline, time.monotonic() + self._fm_primary_slice_seconds)
        )

    def __init__(self, primary: AiModel, fallback: AiModel, general: AiModel) -> None:
        super().__init__(primary, fallback)
        self._general = general

    def reply(self, ctx: AiContext) -> AiReply:
        from fm_seller.ai.gemini import ProviderUnavailable

        if not (ctx.fm_portfolio or ctx.fm_managed_web):
            return self._general.reply(ctx)
        try:
            return self._primary.reply(ctx)
        except ProviderUnavailable:
            log.warning("provedor institucional indisponível; usando reserva")
            return self._fallback.reply(ctx)


class InstitutionalPrimaryAiModel:
    """Temporary institutional text provider; general and audio scope stay separate."""

    def __init__(self, primary: AiModel, general: AiModel) -> None:
        self._primary = primary
        self._general = general
        self.available = primary.available

    def available_for(self, *, institutional: bool) -> bool:
        return self._primary.available if institutional else self._general.available

    def reply(self, ctx: AiContext) -> AiReply:
        from fm_seller.ai.gemini import AiModelError

        if ctx.fm_portfolio or ctx.fm_managed_web:
            return self._primary.reply(ctx)
        if not self._general.available:
            raise AiModelError("General provider unavailable")
        return self._general.reply(ctx)

    def reply_fm(self, ctx: FmModelContext) -> FmProposal:
        primary = self._primary
        if not isinstance(primary, FmCognitiveModel) or not primary.available:
            return FmProposal(problem="provider_error")
        return primary.reply_fm(ctx)

    def __getattr__(self, name: str) -> Any:
        # Never expose an institutional OpenAI model as an audio/general adapter.
        return getattr(self._general, name)


def build_ai_model(settings: Settings) -> AiModel:
    """Explicit institutional OpenAI mode; default Gemini behavior stays unchanged."""
    if settings.env == "test":
        return SimulatedAiModel()
    key = settings.ai_api_key.get_secret_value()
    general: AiModel = SimulatedAiModel() if settings.env == "dev" else UnavailableAiModel()
    if key:
        from fm_seller.ai.gemini import GeminiModel  # import tardio: evita ciclo com este módulo

        def make(name: str) -> GeminiModel:
            return GeminiModel(
                key,
                model=name,
                base_url=settings.ai_base_url,
                timeout=settings.ai_timeout_seconds,
                thinking_level=settings.ai_thinking_level,
                retries=settings.ai_retries,
            )

        primary = make(settings.ai_model)
        reserve = settings.ai_fallback_model.strip()
        general = primary
        if reserve and reserve != settings.ai_model:
            general = FallbackAiModel(primary, make(reserve))
        if settings.ai_openai_fallback_enabled:
            from fm_seller.ai.openai import OpenAIModel

            return InstitutionalFallbackAiModel(
                primary,
                OpenAIModel(
                    settings.ai_openai_api_key.get_secret_value(),
                    model=settings.ai_openai_model,
                    timeout=settings.ai_openai_timeout_seconds,
                ),
                general,
            )
    if settings.ai_openai_primary_enabled:
        from fm_seller.ai.openai import OpenAIModel

        return InstitutionalPrimaryAiModel(
            OpenAIModel(
                settings.ai_openai_api_key.get_secret_value(),
                model=settings.ai_openai_model,
                timeout=settings.ai_openai_timeout_seconds,
            ),
            general if key else UnavailableAiModel(),
        )
    return general
