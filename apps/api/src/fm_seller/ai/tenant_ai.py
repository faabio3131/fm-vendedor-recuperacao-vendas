"""Institutional AI key saved on the panel ("Modelo de IA próprio").

Owner decision 10/12/2026: the FM tenant configures its OpenAI key from the panel
instead of server variables. Only the institutional FM v2 turn uses it; other
tenants and the general/audio adapters keep the platform model.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fm_seller.ai.fm_cognition import FmCognitiveModel, FmModelContext, FmProposal
from fm_seller.config import Settings
from fm_seller.db import Conn
from fm_seller.recovery.optout import normalize
from fm_seller.security.crypto import CryptoError, SecretBox

log = logging.getLogger(__name__)

PROVIDER_KEY = "ai_model"
# Proven with a real institutional call on 10/12/2026 (docs/CONTINUIDADE.md).
DEFAULT_OPENAI_MODEL = "gpt-6-luna"


def is_openai(provider_name: str) -> bool:
    name = " ".join(normalize(provider_name).split())
    return "openai" in name.replace(" ", "") or name.startswith("gpt") or name == "chatgpt"


def openai_model_name(config: dict[str, Any], settings: Settings | None) -> str:
    chosen = str(config.get("model") or "").strip()
    if chosen:
        return chosen
    configured = settings.ai_openai_model.strip() if settings is not None else ""
    return configured or DEFAULT_OPENAI_MODEL


def build_openai(config: dict[str, Any], settings: Settings | None) -> Any | None:
    """OpenAI adapter from a saved panel config, or None when it is not an OpenAI key."""
    from fm_seller.ai.openai import OpenAIModel

    key = str(config.get("api_key") or "").strip()
    if not key or not is_openai(str(config.get("provider_name") or "")):
        return None
    timeout = settings.ai_openai_timeout_seconds if settings is not None else 15.0
    try:
        return OpenAIModel(key, model=openai_model_name(config, settings), timeout=timeout)
    except ValueError:
        return None


def saved_openai(
    conn: Conn, box: SecretBox | None, tenant_id: uuid.UUID, settings: Settings | None
) -> Any | None:
    if box is None:
        return None
    row = conn.execute(
        "SELECT config_encrypted FROM connections WHERE tenant_id=%s AND provider=%s LIMIT 1",
        (tenant_id, PROVIDER_KEY),
    ).fetchone()
    if row is None:
        return None
    try:
        config = box.decrypt(
            row["config_encrypted"], tenant_id=str(tenant_id), provider=PROVIDER_KEY
        )
    except CryptoError:
        log.warning("chave de IA do painel ilegível")
        return None
    return build_openai(config, settings)


class PanelKeyFirstModel:
    """FM cognition: the panel OpenAI key first, the platform model as reserve.

    Everything except reply_fm (general replies, audio) stays on the platform model.
    """

    available = True

    def __init__(self, panel: FmCognitiveModel, platform: Any) -> None:
        self._panel = panel
        self._platform = platform

    def reply_fm(self, ctx: FmModelContext) -> FmProposal:
        first = self._panel.reply_fm(ctx)
        if first.problem != "provider_error":
            return first
        platform = self._platform
        if not isinstance(platform, FmCognitiveModel) or platform.available is not True:
            return first
        try:
            second = platform.reply_fm(ctx)
        except Exception:
            log.warning("reserva de IA da plataforma falhou")
            return first
        return FmProposal(
            output=second.output,
            tokens_in=first.tokens_in + second.tokens_in,
            tokens_out=first.tokens_out + second.tokens_out,
            problem=second.problem,
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._platform, name)
