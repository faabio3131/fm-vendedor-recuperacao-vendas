"""Testadores de conexão. Nunca declaram sucesso sem verificar de verdade.

- Em dev/teste: `SimulatedTester` confere só se os campos obrigatórios foram preenchidos.
- Em staging/produção, enquanto um adaptador real não existir, o resultado é honesto:
  "não foi possível verificar" e a conexão fica como "precisa de atenção".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from fm_seller.config import Settings
from fm_seller.providers.catalog import Provider


@dataclass(frozen=True)
class TestResult:
    __test__ = False  # evita coleta pelo pytest

    ok: bool
    message: str


class ConnectionTester(Protocol):
    def test(self, provider: Provider, config: dict[str, str]) -> TestResult: ...


class SimulatedTester:
    def test(self, provider: Provider, config: dict[str, str]) -> TestResult:
        missing = [f.label for f in provider.fields if f.required and not config.get(f.key)]
        if missing:
            return TestResult(False, "Faltam campos: " + ", ".join(missing))
        return TestResult(True, "Teste simulado: campos preenchidos (ambiente de desenvolvimento).")


class UnavailableTester:
    def test(self, provider: Provider, config: dict[str, str]) -> TestResult:
        return TestResult(
            False,
            f"A verificação automática de {provider.name} ainda não está disponível. "
            "A conexão não foi confirmada.",
        )


class MetaConnectionTester:
    """Teste real dos canais Meta: confere token e IDs na Graph API (leitura apenas).

    WhatsApp: número e conta. Messenger e Instagram: a página ou a conta. Outros provedores
    continuam sem verificação automática (resultado honesto: não confirmada).
    """

    def __init__(self, client: object, fallback: ConnectionTester | None = None) -> None:
        from fm_seller.channels.meta_api import MetaClient

        assert isinstance(client, MetaClient)
        self._client = client
        self._fallback = fallback or UnavailableTester()

    def test(self, provider: Provider, config: dict[str, str]) -> TestResult:
        if provider.key in ("messenger", "instagram_dm"):
            return self._test_social(provider, config)
        if provider.key != "whatsapp_cloud":
            return self._fallback.test(provider, config)
        from fm_seller.channels.meta_api import MetaRejected, MetaUncertain

        token = config.get("access_token", "")
        number, waba = config.get("phone_number_id", ""), config.get("waba_id", "")
        if not (token and number and waba):
            return TestResult(False, "Faltam o ID do número, o ID da conta ou o token.")
        try:
            phone = self._client.request(
                "GET", number, token, params={"fields": "display_phone_number,verified_name"}
            )
            self._client.request("GET", waba, token, params={"fields": "name"})
        except MetaRejected as exc:
            return TestResult(False, f"A Meta recusou: {exc.detail} (código {exc.code}).")
        except MetaUncertain:
            return TestResult(False, "Não foi possível falar com a Meta agora. Tente de novo.")
        shown = phone.get("display_phone_number") or number
        name = phone.get("verified_name")
        label = f"{shown} ({name})" if name else str(shown)
        return TestResult(True, f"Conectado ao número {label}.")

    def _test_social(self, provider: Provider, config: dict[str, str]) -> TestResult:
        from fm_seller.channels.meta_api import MetaRejected, MetaUncertain
        from fm_seller.channels.social import SOCIAL

        ch = SOCIAL[provider.key]
        token, account = config.get(ch.token_field, ""), config.get(ch.id_field, "")
        if not (token and account):
            return TestResult(False, "Faltam o ID da conta ou o token.")
        field = "name" if provider.key == "messenger" else "username"
        try:
            data = self._client.request("GET", account, token, params={"fields": field})
        except MetaRejected as exc:
            return TestResult(False, f"A Meta recusou: {exc.detail} (código {exc.code}).")
        except MetaUncertain:
            return TestResult(False, "Não foi possível falar com a Meta agora. Tente de novo.")
        shown = data.get(field) or account
        return TestResult(True, f"Conectado a {ch.label}: {shown}.")


_AI_OUTCOMES = {
    "http_401": "A OpenAI recusou a chave (401). Confira se copiou a chave inteira.",
    "http_403": "A OpenAI negou acesso (403). Confira as permissões da chave e do projeto.",
    "http_404": "A OpenAI não encontrou o modelo (404). Confira o campo Modelo.",
    "http_429": "A OpenAI recusou por limite ou falta de crédito (429). Confira o saldo.",
    "http_402": "A OpenAI recusou por falta de pagamento (402). Confira o saldo.",
    "timeout": "A OpenAI não respondeu a tempo. Tente de novo.",
    "network": "Não foi possível falar com a OpenAI agora. Tente de novo.",
}


class AiKeyTester:
    """Real check of the panel AI key (one tiny OpenAI call); others go to the fallback."""

    def __init__(self, settings: Settings, fallback: ConnectionTester) -> None:
        self._settings = settings
        self._fallback = fallback

    def test(self, provider: Provider, config: dict[str, str]) -> TestResult:
        if provider.key != "ai_model":
            return self._fallback.test(provider, config)
        from fm_seller.ai.tenant_ai import build_openai, is_openai, openai_model_name

        if not config.get("api_key"):
            return TestResult(False, "Falta a chave de API.")
        if not is_openai(config.get("provider_name", "")):
            return TestResult(
                False,
                "Por enquanto só a OpenAI tem verificação automática. "
                "Escreva OpenAI no campo Provedor do modelo.",
            )
        model = build_openai(config, self._settings)
        if model is None:
            return TestResult(False, "Chave ou modelo inválido.")
        ok, outcome = model.check()
        name = openai_model_name(config, self._settings)
        if ok:
            return TestResult(True, f"Conectado à OpenAI (modelo {name}).")
        return TestResult(
            False, _AI_OUTCOMES.get(outcome, f"A OpenAI não confirmou a conexão ({outcome}).")
        )


def build_tester(settings: Settings) -> ConnectionTester:
    simulated = settings.env in ("dev", "test")
    base: ConnectionTester = SimulatedTester() if simulated else UnavailableTester()
    if not simulated:
        base = AiKeyTester(settings, base)
    if settings.whatsapp_live and settings.env != "test":
        from fm_seller.channels.meta_api import MetaClient

        return MetaConnectionTester(
            MetaClient(
                base=settings.meta_graph_base,
                version=settings.meta_graph_version,
                timeout=settings.meta_timeout_seconds,
            ),
            fallback=base,
        )
    return base
