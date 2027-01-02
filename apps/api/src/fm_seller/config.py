"""Configuração por ambiente. Nenhum segredo fica no código."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_WEBHOOK_SECRET_CHARS = 32


def parse_web_chat_tenants(raw: str) -> dict[str, str]:
    """`site:uuid,site2:uuid2` -> {site: uuid}. `site` é um identificador simples do widget
    (não é segredo); o valor precisa ser um UUID de tenant canônico."""
    import uuid as _uuid

    out: dict[str, str] = {}
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        site, sep, tenant_id = part.partition(":")
        if not sep or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", site):
            raise ValueError("FM_WEB_CHAT_TENANTS: use site:uuid (identificador simples)")
        try:
            parsed = _uuid.UUID(tenant_id)
        except ValueError:
            raise ValueError(f"FM_WEB_CHAT_TENANTS: tenant inválido para '{site}'") from None
        if str(parsed) != tenant_id:
            raise ValueError(f"FM_WEB_CHAT_TENANTS: use o UUID canônico para '{site}'")
        if site in out:
            raise ValueError("FM_WEB_CHAT_TENANTS: site repetido")
        out[site] = tenant_id
    return out


def parse_web_chat_origins(raw: str) -> tuple[str, ...]:
    out: list[str] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        parsed = urlsplit(part)
        if parsed.scheme != "https" or not parsed.hostname or parsed.path not in ("", "/"):
            raise ValueError(f"FM_WEB_CHAT_ORIGINS: origem inválida '{part}' (use https://dominio)")
        out.append(part.rstrip("/"))
    return tuple(out)


def parse_webhook_secrets(raw: str) -> dict[str, str]:
    """`kid:segredo,kid2:segredo2` -> {kid: segredo}. Cada segredo precisa de 32+ caracteres."""
    out: dict[str, str] = {}
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        kid, sep, secret = part.partition(":")
        if not sep or not re.fullmatch(r"[A-Za-z0-9._-]{1,32}", kid):
            raise ValueError("FM_FMCOMMAND_WEBHOOK_SECRETS: use kid:segredo (kid simples)")
        if len(secret) < MIN_WEBHOOK_SECRET_CHARS:
            raise ValueError("FM_FMCOMMAND_WEBHOOK_SECRETS: cada segredo precisa de 32+ caracteres")
        if kid in out:
            raise ValueError("FM_FMCOMMAND_WEBHOOK_SECRETS: kid repetido")
        out[kid] = secret
    return out


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FM_", env_file=None, extra="ignore")

    env: Literal["dev", "test", "staging", "prod"] = "dev"

    # Conexão do app: papel SEM bypass de RLS.
    database_url: str = "postgresql://fm_app:dev_app_only@localhost:5432/fm_dev"
    # Conexão de migrations: dono das tabelas. Usada só pelo runner de migrations e pela CLI.
    database_admin_url: str = "postgresql://fm_owner:dev_owner_only@localhost:5432/fm_dev"

    # Chaves de cifragem de credenciais: "id:base64,id2:base64". A primeira é a ativa.
    secrets_keys: str = ""

    google_client_id: str = ""
    web_origin: str = "http://localhost:3000"
    public_base_url: str = "http://localhost:8000"

    # Segredos dos webhooks das compras do PRÓPRIO SaaS (Cakto/Hotmart da F&M). Vazio = desligado.
    platform_cakto_secret: str = ""
    platform_hotmart_hottok: str = ""

    # Modelo de IA do vendedor (chave da plataforma). Vazio: dev usa simulador; staging/prod
    # deixam as conversas com uma pessoa. Em `test` o simulador é sempre usado.
    ai_api_key: SecretStr = SecretStr("")
    ai_model: str = "gemini-3.8-flash"
    ai_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    ai_thinking_level: Literal["low", "medium", "high"] = "low"
    ai_timeout_seconds: float = Field(default=20.0, ge=1, le=60)
    # Falha passageira do provedor (503, 429, tempo esgotado): repete antes de desistir e, se
    # houver modelo reserva, tenta nele. Só depois disso a conversa vai para uma pessoa.
    ai_retries: int = Field(default=3, ge=0, le=5)
    ai_fallback_model: str = ""
    # Optional second provider for institutional text, never enabled by a key alone.
    ai_openai_fallback_enabled: bool = False
    # Explicit temporary institutional primary; does not require a Gemini key.
    ai_openai_primary_enabled: bool = False
    ai_openai_api_key: SecretStr = SecretStr("")
    ai_openai_model: str = ""
    ai_openai_timeout_seconds: float = Field(default=15.0, ge=1, le=30)
    # Áudio do cliente (WhatsApp): transcrito pelo mesmo modelo e tratado como texto. Desligado
    # por padrão: o áudio é enviado ao Google (suboperador já listado na política de privacidade).
    voice_transcription: bool = False
    voice_max_bytes: int = Field(default=2_000_000, ge=10_000, le=8_000_000)

    # Envio real pelo WhatsApp Cloud API. Desligado por padrão: só ligar depois de validar com uma
    # conta real (docs/PENDENCIAS_EXTERNAS.md). Em FM_ENV=test nunca é usado.
    whatsapp_live: bool = False
    meta_graph_base: str = "https://graph.facebook.com"
    meta_graph_version: str = "v26.0"
    meta_timeout_seconds: float = Field(default=15.0, ge=1, le=60)

    # Evolution API v2 / Baileys: QR e estado somente no backend. Desligado até homologação.
    evolution_enabled: bool = False
    evolution_api_base_url: str = ""
    evolution_api_key: SecretStr = SecretStr("")
    evolution_timeout_seconds: float = Field(default=8.0, ge=2.0, le=20.0)
    evolution_webhook_key: SecretStr = SecretStr("")
    evolution_send_enabled: bool = False
    # Emergency transport pause for all tenants; inbound webhooks remain enabled.
    evolution_outbound_paused: bool = False

    # Piloto interno, explicitamente restrito a UM tenant e UM destinatário.
    # Não ativa FM_EVOLUTION_SEND_ENABLED nem campanhas/recuperação.
    pilot_greeting_enabled: bool = False
    pilot_greeting_tenant_id: str = ""
    pilot_greeting_phone: str = ""
    # Extensão de demonstração assistida, mesmo tenant e único número do piloto.
    pilot_demo_enabled: bool = False
    # Explicit single-contact recovery test; no marketing for other customers.
    pilot_recovery_enabled: bool = False

    # Separate activation gate for the full v2 (WhatsApp and the institutional web chat).
    institutional_cognition_v2_enabled: bool = False
    # Owner decision 10/12/2026: v2 is the default on the FM institutional WhatsApp only.
    # FM_INSTITUTIONAL_COGNITION_V2_WHATSAPP=false is the server-side kill switch.
    institutional_cognition_v2_whatsapp: bool = True

    # Atendimento dos clientes do SaaS sem respostas prontas por palavra: a IA responde tudo com os
    # dados da própria conta. "" = desligado (motor atual); "*" = todas as contas de cliente;
    # ou IDs separados por vírgula. Voltar: remover o ID (ou esvaziar) e reiniciar.
    merchant_cognition_tenants: str = ""

    # Captura de eventos reais de checkout para conferir o formato (docs/OPERACAO.md). Desligada por
    # padrão; guarda o corpo cifrado, sem segredos, e apaga sozinha depois do prazo.
    capture_events: bool = False
    capture_ttl_hours: int = Field(default=72, ge=1, le=720)
    # Dias entre o pedido de exclusão da conta e o apagamento de tudo (o dono pode cancelar antes).
    tenant_deletion_grace_days: int = Field(default=30, ge=0, le=365)
    capture_keep: int = Field(default=100, ge=1, le=1000)

    # Primeira subida sem terminal (docs/STAGING_RENDER.md): `cli bootstrap`. Tudo opcional.
    bootstrap_app_password: SecretStr = SecretStr("")
    bootstrap_owner_email: str = ""
    bootstrap_tenant_name: str = ""

    session_ttl_hours: int = Field(default=24 * 14, ge=1)
    cookie_secure: bool = False
    # Limites contra abuso (docs/SEGURANCA.md). Contagem na memória do processo: com mais de uma
    # instância cada uma conta sozinha. Em teste e no e2e local fica desligado de propósito.
    rate_limit_enabled: bool = True
    # Só confia em X-Forwarded-For quando o peer TCP está numa rede explicitamente autorizada.
    # Sem CIDRs confiáveis, trust_proxy=True continua em modo fail-closed.
    trust_proxy: bool = False
    trusted_proxy_cidrs: str = ""
    max_body_bytes: int = Field(default=1_048_576, ge=1024)
    rate_login_per_5min: int = Field(default=60, ge=1)
    rate_api_per_min: int = Field(default=1200, ge=1)
    rate_sensitive_per_10min: int = Field(default=20, ge=1)
    rate_webhook_per_min: int = Field(default=1200, ge=1)
    rate_webhook_fail_per_10min: int = Field(default=30, ge=1)
    # Conexão com o FM Command (docs/FM_COMMAND_INTEGRACAO.md). Vazio = desligada (rotas dão 404).
    # Se preenchido, precisa ter ao menos 32 caracteres; valor aleatório próprio, nunca no git.
    fmcc_control_plane_token: str = ""

    # Canal "web": widget de chat embutido em site, mesma IA/ofertas/conhecimento do tenant.
    # Desligado por padrão. Cada site vira um tenant comum (ex: uso interno da própria FM nos
    # seus sites institucionais); nada de autenticação de usuário final, só origem (CORS) e
    # limite de taxa. "site:uuid,site2:uuid2" mapeia o identificador do widget para o tenant.
    web_chat_enabled: bool = False
    web_chat_tenants: str = ""
    # Origens https exatas autorizadas a chamar o widget (vírgula). Vazio com o canal ligado
    # bloqueia por padrão (fail-closed), não libera geral.
    web_chat_origins: str = ""
    web_chat_rate_per_min: int = Field(default=20, ge=1, le=600)

    # Billing Central do FM Command (ADR-0005, contrato fmcc.license.v1). TUDO desligado por padrão:
    # `off` não recebe nem consulta nada; `shadow` valida e registra sem alterar licença real;
    # `enforce` aplica a licença do Command (só depois da aprovação humana registrada).
    fmcommand_mode: Literal["off", "shadow", "enforce"] = "off"
    # Código canônico do produto no catálogo do Command (nunca inventado aqui).
    fmcommand_product_code: str = ""
    # Segredos de assinatura dos eventos: "kid:segredo,kid2:segredo2" (dois valem na rotação).
    fmcommand_webhook_secrets: str = ""
    # API de licenças do Command (somente leitura): base https e token de serviço.
    fmcommand_api_base_url: str = ""
    fmcommand_api_token: SecretStr = SecretStr("")
    fmcommand_reconcile_minutes: int = Field(default=15, ge=1, le=60)
    fmcommand_api_timeout_seconds: float = Field(default=10.0, ge=1, le=30)
    # Contingência: máximo 72 h (teto fixo, aprovado). Não renova sozinha.
    fmcommand_contingency_hours: int = Field(default=72, ge=1, le=72)
    # Sem reconciliação bem-sucedida por este tempo, o ops-check avisa.
    fmcommand_stale_after_minutes: int = Field(default=45, ge=5, le=1440)

    @model_validator(mode="after")
    def _evolution_pairing_config_is_safe(self) -> Settings:
        if not self.evolution_enabled:
            return self
        parsed = urlsplit(self.evolution_api_base_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
            or parsed.port not in (None, 443)
            or len(self.evolution_api_key.get_secret_value()) < 32
            or len(self.evolution_webhook_key.get_secret_value()) < 32
        ):
            raise ValueError(
                "FM_EVOLUTION_ENABLED requer URL HTTPS:443 sem path/credenciais "
                "e FM_EVOLUTION_API_KEY de 32+ caracteres"
            )
        return self

    @model_validator(mode="after")
    def _evolution_send_gate(self) -> Settings:
        if self.evolution_send_enabled and not self.evolution_enabled:
            raise ValueError("FM_EVOLUTION_SEND_ENABLED exige FM_EVOLUTION_ENABLED")
        return self

    @model_validator(mode="after")
    def _pilot_greeting_gate(self) -> Settings:
        if self.pilot_recovery_enabled and not self.pilot_demo_enabled:
            raise ValueError("Recuperacao piloto exige demonstracao exclusiva habilitada")
        if self.pilot_demo_enabled and not self.pilot_greeting_enabled:
            raise ValueError("Piloto de demonstração requer piloto exclusivo habilitado")
        if not self.pilot_greeting_enabled:
            return self
        import uuid

        if (
            self.env != "prod"
            or not self.evolution_enabled
            or self.whatsapp_live
            or not self.ai_api_key.get_secret_value()
            or not re.fullmatch(r"55[1-9][0-9]{9,11}", self.pilot_greeting_phone)
        ):
            raise ValueError(
                "Piloto exige produção, Evolution conectável, IA real e canal Meta separado"
            )
        try:
            parsed = uuid.UUID(self.pilot_greeting_tenant_id)
        except (ValueError, AttributeError):
            raise ValueError("FM_PILOT_GREETING_TENANT_ID inválido") from None
        if parsed.int == 0 or str(parsed) != self.pilot_greeting_tenant_id:
            raise ValueError("FM_PILOT_GREETING_TENANT_ID precisa ser UUID canônico")
        return self

    @model_validator(mode="after")
    def _openai_fallback_is_configured(self) -> Settings:
        if self.ai_openai_primary_enabled:
            if self.ai_openai_fallback_enabled:
                raise ValueError("OpenAI primary and fallback modes are mutually exclusive")
            if not self.ai_openai_api_key.get_secret_value().strip() or not re.fullmatch(
                r"[A-Za-z0-9_.:-]{1,100}", self.ai_openai_model
            ):
                raise ValueError("OpenAI primary requires its own key and explicit model")
            if self.voice_transcription and not self.ai_api_key.get_secret_value().strip():
                raise ValueError("Voice transcription still requires Gemini")
        if self.ai_openai_fallback_enabled and (
            not self.ai_api_key.get_secret_value().strip()
            or not self.ai_openai_api_key.get_secret_value().strip()
            or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", self.ai_openai_model)
        ):
            raise ValueError("Reserva OpenAI exige chaves separadas e modelo explícito")
        return self

    @model_validator(mode="after")
    def _fm_cognition_scope_is_safe(self) -> Settings:
        if not self.institutional_cognition_v2_enabled:
            return self
        import uuid

        try:
            parsed = uuid.UUID(self.pilot_greeting_tenant_id)
        except (ValueError, AttributeError):
            raise ValueError("FM cognition v2 requires canonical institutional tenant") from None
        if not parsed.int or str(parsed) != self.pilot_greeting_tenant_id:
            raise ValueError("FM cognition v2 requires canonical institutional tenant")
        if self.web_chat_enabled:
            mapping = parse_web_chat_tenants(self.web_chat_tenants)
            if mapping.get("fm") != str(parsed) or any(
                slug != "fm" and tid == str(parsed) for slug, tid in mapping.items()
            ):
                raise ValueError("FM cognition v2 requires reconciled institutional web mapping")
        return self

    @model_validator(mode="after")
    def _web_chat_config_is_safe(self) -> Settings:
        if not self.web_chat_enabled:
            return self
        if not self.web_chat_tenants or not self.web_chat_origins:
            raise ValueError("FM_WEB_CHAT_ENABLED exige FM_WEB_CHAT_TENANTS e FM_WEB_CHAT_ORIGINS")
        parse_web_chat_tenants(self.web_chat_tenants)
        parse_web_chat_origins(self.web_chat_origins)
        if (
            self.is_production_like
            and not self.ai_api_key.get_secret_value()
            and not self.ai_openai_primary_enabled
        ):
            raise ValueError(
                "FM_WEB_CHAT_ENABLED em staging/produção exige FM_AI_API_KEY "
                "ou modo OpenAI institucional explícito "
                "(sem IA real a conversa só serve para transferir para uma pessoa)"
            )
        return self

    @property
    def web_chat_tenant_map(self) -> dict[str, str]:
        return parse_web_chat_tenants(self.web_chat_tenants) if self.web_chat_tenants else {}

    @property
    def web_chat_allowed_origins(self) -> tuple[str, ...]:
        return parse_web_chat_origins(self.web_chat_origins) if self.web_chat_origins else ()

    @model_validator(mode="after")
    def _control_plane_token_is_strong(self) -> Settings:
        if self.fmcc_control_plane_token and len(self.fmcc_control_plane_token) < 32:
            raise ValueError("FM_FMCC_CONTROL_PLANE_TOKEN precisa ter ao menos 32 caracteres")
        return self

    @model_validator(mode="after")
    def _fmcommand_config_is_safe(self) -> Settings:
        """Config do Billing Central: nada pela metade. Desligado não exige nada."""
        if self.fmcommand_mode == "off":
            return self
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,63}", self.fmcommand_product_code):
            raise ValueError("FM_FMCOMMAND_PRODUCT_CODE precisa ser o código canônico do catálogo")
        if self.fmcommand_webhook_secrets:
            parse_webhook_secrets(self.fmcommand_webhook_secrets)
        if self.fmcommand_api_base_url:
            parsed = urlsplit(self.fmcommand_api_base_url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
            ):
                raise ValueError("FM_FMCOMMAND_API_BASE_URL precisa ser https, sem credencial")
            if len(self.fmcommand_api_token.get_secret_value()) < 32:
                raise ValueError("FM_FMCOMMAND_API_TOKEN precisa ter ao menos 32 caracteres")
        if self.fmcommand_mode == "enforce" and not (
            self.fmcommand_webhook_secrets and self.fmcommand_api_base_url
        ):
            raise ValueError(
                "FM_FMCOMMAND_MODE=enforce exige segredos de assinatura e a API de licenças"
            )
        return self

    @model_validator(mode="after")
    def _require_real_config_outside_dev(self) -> Settings:
        """Em staging/produção nada pode cair em padrão de desenvolvimento."""
        if not self.is_production_like:
            return self
        problems: list[str] = []
        if not self.secrets_keys:
            problems.append("FM_SECRETS_KEYS")
        if not self.google_client_id:
            problems.append("FM_GOOGLE_CLIENT_ID")
        if not self.cookie_secure:
            problems.append("FM_COOKIE_SECURE=true")
        if not self.web_origin.startswith("https://"):
            problems.append("FM_WEB_ORIGIN (https)")
        if not self.public_base_url.startswith("https://"):
            problems.append("FM_PUBLIC_BASE_URL (https)")
        for name, url in (
            ("FM_DATABASE_URL", self.database_url),
            ("FM_DATABASE_ADMIN_URL", self.database_admin_url),
        ):
            if "dev_" in url or "@localhost" in url:
                problems.append(name)
        if problems:
            raise ValueError("Configuração insegura para " + self.env + ": " + ", ".join(problems))
        return self

    @property
    def is_production_like(self) -> bool:
        return self.env in ("staging", "prod")


@lru_cache
def get_settings() -> Settings:
    return Settings()
