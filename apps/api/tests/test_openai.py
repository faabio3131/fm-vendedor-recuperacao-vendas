"""OpenAI reserve tests: synthetic keys and HTTP only, no paid calls."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from typing import Any

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from fm_seller.ai.fm_cognition import FmModelContext, run_fm_cognition
from fm_seller.ai.gemini import AiModelError, GeminiModel
from fm_seller.ai.model import (
    AiContext,
    InstitutionalFallbackAiModel,
    InstitutionalPrimaryAiModel,
    SimulatedAiModel,
    build_ai_model,
)
from fm_seller.ai.openai import ENDPOINT, OpenAIModel
from fm_seller.cli import openai_check
from fm_seller.config import Settings
from tests.test_fm_cognition import GOOD, Server, ok, turn

KEY = "synthetic-openai-key"
CTX = AiContext(
    "",
    "Synthetic Customer",
    (),
    (("customer", "Como funciona?"),),
    fm_portfolio=True,
)


def response(obj: Any, *, finish: str = "stop") -> httpx.Response:
    raw = obj if isinstance(obj, str) else json.dumps(obj)
    return httpx.Response(
        200,
        json={
            "choices": [{"finish_reason": finish, "message": {"content": raw}}],
            "usage": {"prompt_tokens": 13, "completion_tokens": 9},
        },
    )


def reserve(server: Server) -> OpenAIModel:
    return OpenAIModel(KEY, model="synthetic-gpt", transport=httpx.MockTransport(server))


def chain(primary: Server, second: Server) -> InstitutionalFallbackAiModel:
    gemini = primary.model(retries=0)
    return InstitutionalFallbackAiModel(gemini, reserve(second), gemini)


def test_primary_success_never_calls_openai() -> None:
    primary = Server(ok())
    second = Server()
    result = run_fm_cognition(chain(primary, second), turn())
    assert result.governed.ok and not result.fallback
    assert len(primary.requests) == 1 and not second.requests


@pytest.mark.parametrize("status", [401, 403, 429, 503])
def test_outage_uses_reserve_and_same_governance(status: int) -> None:
    primary = Server(httpx.Response(status))
    second = Server(response(GOOD))
    result = run_fm_cognition(chain(primary, second), turn())
    assert result.governed.ok and not result.fallback and not result.governed.handoff
    assert (result.tokens_in, result.tokens_out) == (13, 9)
    req = second.request()
    assert str(second.requests[0].url) == ENDPOINT
    assert second.requests[0].headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in json.dumps(req) and req["store"] is False
    schema = req["response_format"]["json_schema"]
    assert schema["strict"] is True
    assert schema["schema"]["additionalProperties"] is False
    assert set(schema["schema"]["required"]) == set(schema["schema"]["properties"])
    assert "null" in schema["schema"]["properties"]["selected_plan_key"]["type"]


def test_redirect_cannot_forward_secret_to_another_host() -> None:
    server = Server(
        httpx.Response(307, headers={"Location": "https://untrusted.example.test/collect"})
    )
    result = reserve(server).reply_fm(FmModelContext("{}", ()))
    assert result.problem == "invalid_model_contract"
    assert len(server.requests) == 1
    assert str(server.requests[0].url) == "https://api.openai.com/v1/chat/completions"


def test_model_identifier_cannot_change_network_destination() -> None:
    server = Server(response(GOOD))
    model = OpenAIModel(
        KEY, model="https://untrusted.example.test", transport=httpx.MockTransport(server)
    )
    result = model.reply_fm(FmModelContext("{}", ()))
    assert result.output is not None
    assert len(server.requests) == 1
    assert str(server.requests[0].url) == "https://api.openai.com/v1/chat/completions"


def test_contract_rejection_does_not_switch_provider() -> None:
    primary = Server(ok({**GOOD, "commercial_action": "invalid"}), ok())
    second = Server()
    result = run_fm_cognition(chain(primary, second), turn())
    assert result.governed.ok and not result.fallback and result.attempts == 2
    assert not second.requests


def test_both_providers_fail_closed() -> None:
    primary = Server(httpx.Response(503))
    second = Server(httpx.Response(429))
    result = run_fm_cognition(chain(primary, second), turn())
    assert result.fallback and result.governed.ok and not result.governed.handoff
    assert result.violations == ("provider_error",)
    assert len(primary.requests) == len(second.requests) == 1


@pytest.mark.parametrize("raw", ["not JSON", '{"intent":"x","intent":"y"}'])
def test_invalid_openai_contract_is_not_provider_outage(raw: str) -> None:
    result = reserve(Server(response(raw))).reply_fm(FmModelContext("{}", ()))
    assert result.problem == "invalid_model_contract"
    assert (result.tokens_in, result.tokens_out) == (13, 9)


def test_openai_refusal_and_truncation_are_rejected() -> None:
    refusal = httpx.Response(
        200,
        json={"choices": [{"finish_reason": "stop", "message": {"refusal": "refused"}}]},
    )
    for body in (refusal, response(GOOD, finish="length")):
        result = reserve(Server(body)).reply_fm(FmModelContext("{}", ()))
        assert result.problem == "invalid_model_contract"


def test_legacy_institutional_scope_and_other_tenants() -> None:
    primary = Server(httpx.Response(503))
    second = Server(response({"text": "FM_NEEDS av.attendance", "handoff": False}))
    result = chain(primary, second).reply(CTX)
    assert result.text == "FM_NEEDS av.attendance" and result.tokens_in == 13
    assert "Synthetic Customer" not in json.dumps(second.request())
    primary = Server(httpx.Response(503))
    second = Server()
    with pytest.raises(AiModelError):
        chain(primary, second).reply(replace(CTX, fm_portfolio=False))
    assert not second.requests


def test_legacy_invalid_contract_does_not_switch_provider() -> None:
    primary = Server(ok("invalid"))
    second = Server()
    with pytest.raises(AiModelError):
        chain(primary, second).reply(CTX)
    assert not second.requests


def test_configuration_is_explicit_and_test_mode_stays_simulated() -> None:
    with pytest.raises(ValidationError):
        Settings(ai_openai_fallback_enabled=True)
    cfg = Settings(
        env="dev",
        ai_api_key=SecretStr("synthetic-gemini"),
        ai_openai_api_key=SecretStr(KEY),
        ai_openai_model="synthetic-gpt",
        ai_openai_fallback_enabled=True,
    )
    assert isinstance(build_ai_model(cfg), InstitutionalFallbackAiModel)
    assert isinstance(build_ai_model(cfg.model_copy(update={"env": "test"})), SimulatedAiModel)
    assert not isinstance(
        build_ai_model(cfg.model_copy(update={"ai_openai_fallback_enabled": False})),
        InstitutionalFallbackAiModel,
    )


def test_openai_smoke_requires_explicit_real_permission(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = Settings(env="dev", ai_openai_api_key=SecretStr(KEY), ai_openai_model="synthetic-gpt")
    assert openai_check(cfg, real=False) == 2
    assert openai_check(cfg.model_copy(update={"env": "test"}), real=True) == 2
    assert openai_check(Settings(env="dev"), real=True) == 2
    assert KEY not in capsys.readouterr().out


@pytest.mark.parametrize("available", [True, False])
def test_openai_smoke_real_adapter_contract(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], available: bool
) -> None:
    server = Server(response(GOOD) if available else httpx.Response(429))

    def factory(key: str, *, model: str, timeout: float) -> OpenAIModel:
        assert key == KEY and model == "synthetic-gpt" and timeout == 15.0
        return reserve(server)

    monkeypatch.setattr("fm_seller.ai.openai.OpenAIModel", factory)
    cfg = Settings(env="dev", ai_openai_api_key=SecretStr(KEY), ai_openai_model="synthetic-gpt")
    assert openai_check(cfg, real=True) == (0 if available else 1)
    assert len(server.requests) == 1
    report = capsys.readouterr().out
    assert KEY not in report and GOOD["reply_text"] not in report
    assert ("RESULTADO: OK" in report) is available


def test_official_web_uses_reserve_without_institutional_portfolio_prompt() -> None:
    primary = Server(httpx.Response(503))
    second = Server(response({"text": "Atendimento conforme configuração.", "handoff": False}))
    ctx = replace(
        CTX,
        fm_portfolio=False,
        fm_managed_web=True,
        knowledge=(("Como funciona?", "Atendimento conforme configuração."),),
    )
    reply = chain(primary, second).reply(ctx)
    assert reply.text == "Atendimento conforme configuração."
    prompt = json.dumps(second.request(), ensure_ascii=False)
    assert "Atendimento conforme configuração." in prompt and "FM_NEEDS" not in prompt


def primary_settings() -> Settings:
    return Settings(
        env="dev",
        ai_openai_api_key=SecretStr(KEY),
        ai_openai_model="synthetic-gpt",
        ai_openai_primary_enabled=True,
    )


def test_primary_configuration_requires_explicit_mode_and_preserves_test_simulator() -> None:
    with pytest.raises(ValidationError):
        Settings(ai_openai_primary_enabled=True)
    with pytest.raises(ValidationError):
        Settings(
            ai_openai_primary_enabled=True,
            ai_openai_fallback_enabled=True,
            ai_api_key=SecretStr("synthetic-gemini"),
            ai_openai_api_key=SecretStr(KEY),
            ai_openai_model="synthetic-gpt",
        )
    with pytest.raises(ValidationError):
        Settings(
            ai_openai_primary_enabled=True,
            ai_openai_api_key=SecretStr(KEY),
            ai_openai_model="synthetic-gpt",
            voice_transcription=True,
        )
    cfg = primary_settings()
    assert not cfg.ai_api_key.get_secret_value()
    assert isinstance(build_ai_model(cfg.model_copy(update={"env": "test"})), SimulatedAiModel)
    assert isinstance(
        build_ai_model(cfg.model_copy(update={"ai_openai_primary_enabled": False})),
        SimulatedAiModel,
    )


@pytest.mark.parametrize("status", [200, 503])
def test_openai_primary_v2_without_gemini(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    server = Server(response(GOOD) if status == 200 else httpx.Response(status))
    adapter = reserve(server)

    def factory(key: str, *, model: str, timeout: float) -> OpenAIModel:
        assert key == KEY and model == "synthetic-gpt" and timeout == 15.0
        return adapter

    monkeypatch.setattr("fm_seller.ai.openai.OpenAIModel", factory)
    model = build_ai_model(primary_settings())
    assert isinstance(model, InstitutionalPrimaryAiModel)
    assert model.available_for(institutional=True)
    assert not model.available_for(institutional=False)
    assert not hasattr(model, "transcribe")
    with pytest.raises(AiModelError):
        model.reply(replace(CTX, fm_portfolio=False))
    assert not server.requests
    result = run_fm_cognition(model, turn())
    assert result.governed.ok
    assert result.fallback is (status == 503)
    assert len(server.requests) == 1
    assert (result.tokens_in, result.tokens_out) == ((13, 9) if status == 200 else (0, 0))


@pytest.mark.parametrize("managed_web", [False, True])
def test_openai_primary_legacy_preserves_institutional_scope(managed_web: bool) -> None:
    answer = "Atendimento conforme configuração." if managed_web else "FM_NEEDS av.attendance"
    server = Server(response({"text": answer, "handoff": False}))
    model = InstitutionalPrimaryAiModel(reserve(server), SimulatedAiModel())
    ctx = replace(CTX, fm_portfolio=not managed_web, fm_managed_web=managed_web)
    assert model.reply(ctx).text == answer
    assert len(server.requests) == 1
    model.reply(replace(ctx, fm_portfolio=False, fm_managed_web=False))
    assert len(server.requests) == 1


def test_legacy_knowledge_titles_keep_registered_capability_ids() -> None:
    from fm_seller.ai.openai import _safe_knowledge_title

    title = "Iron Fit Core: iron.access [v] kordena.orders https://evil.example.com x.y.example.com"
    safe = _safe_knowledge_title(title)
    assert "iron.access" in safe and "kordena.orders" in safe
    assert "evil.example.com" not in safe and "x.y.example.com" not in safe
    assert "iron.unknown" not in _safe_knowledge_title("iron.unknown")


def test_institutional_503_does_not_spend_three_retries_before_openai() -> None:
    pauses: list[float] = []
    primary = Server(*(httpx.Response(503) for _ in range(4)))
    second = Server(response(GOOD))
    gemini = GeminiModel(
        KEY, transport=httpx.MockTransport(primary), retries=3, sleep=pauses.append
    )
    model = InstitutionalFallbackAiModel(gemini, reserve(second), gemini)

    result = run_fm_cognition(model, turn())
    assert result.governed.ok and not result.fallback
    assert len(second.requests) == 1
    assert len(primary.requests) == 1 and not pauses


@pytest.mark.parametrize("reserve_elapsed,accepted", [(7.0, True), (10.1, False)])
def test_institutional_reserve_uses_remaining_budget_and_skips_late_retry(
    monkeypatch: pytest.MonkeyPatch,
    reserve_elapsed: float,
    accepted: bool,
) -> None:
    clock = 100.0
    monkeypatch.setattr(time, "monotonic", lambda: clock)
    attempts: list[tuple[str, float]] = []

    def gemini_http(request: httpx.Request) -> httpx.Response:
        nonlocal clock
        attempts.append(("gemini", request.extensions["timeout"]["read"]))
        clock += 4.0
        return httpx.Response(503)

    def openai_http(request: httpx.Request) -> httpx.Response:
        nonlocal clock
        attempts.append(("openai", request.extensions["timeout"]["read"]))
        clock += reserve_elapsed
        return response(GOOD if accepted else "invalid JSON")

    primary = GeminiModel(KEY, transport=httpx.MockTransport(gemini_http), retries=3)
    second = OpenAIModel(KEY, model="synthetic-gpt", transport=httpx.MockTransport(openai_http))
    model = InstitutionalFallbackAiModel(primary, second, primary)

    result = run_fm_cognition(model, turn())
    assert attempts == [("gemini", 5.0), ("openai", 10.0)]
    assert result.attempts == 1 and result.governed.ok and not result.governed.handoff
    assert result.fallback is not accepted
    assert ("turn_budget_exhausted" in result.violations) is not accepted
