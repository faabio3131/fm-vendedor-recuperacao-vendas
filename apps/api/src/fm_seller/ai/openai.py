"""OpenAI text adapter for the existing proposal contracts; no commercial side effects."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, replace
from typing import Any

import httpx
from opentelemetry import metrics

from fm_seller.ai.commercial_authority import CAP_BY_KEY
from fm_seller.ai.fm_cognition import (
    FM_RESPONSE_SCHEMA,
    MAX_RESPONSE_CHARS,
    FmModelContext,
    FmProposal,
    _safe_text,
    _unique_object,
    build_fm_system_prompt,
    parse_fm_provider_response,
)
from fm_seller.ai.gemini import (
    MAX_OUTPUT_TOKENS,
    RESPONSE_SCHEMA,
    AiModelError,
    build_system_prompt,
    parse_reply,
)
from fm_seller.ai.model import AiContext, AiReply

log = logging.getLogger(__name__)
counter = metrics.get_meter(__name__).create_counter("fm.openai.transport.attempts")
ENDPOINT = "https://api.openai.com/v1/chat/completions"


def _schema(node: dict[str, Any]) -> dict[str, Any]:
    """Translate the existing proposal schema to OpenAI strict JSON Schema."""
    kind = str(node["type"]).lower()
    nullable = node.get("nullable", False)
    result: dict[str, Any] = {"type": [kind, "null"] if nullable else kind}
    if "enum" in node:
        result["enum"] = list(node["enum"]) + ([None] if nullable else [])
    if kind == "object":
        properties = {key: _schema(value) for key, value in node["properties"].items()}
        result.update(properties=properties, required=list(properties), additionalProperties=False)
    if kind == "array":
        result["items"] = _schema(node["items"])
        if "maxItems" in node:
            result["maxItems"] = node["maxItems"]
    return result


def _count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


@dataclass(frozen=True)
class _Completion:
    text: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    problem: str | None = None
    outcome: str = "usage_unreported"

    def envelope(self) -> dict[str, Any]:
        # Reuse the existing backend proposal parsers rather than duplicating authority.
        candidates = (
            [{"finishReason": "STOP", "content": {"parts": [{"text": self.text}]}}]
            if self.text is not None
            else []
        )
        return {
            "candidates": candidates,
            "usageMetadata": {
                "promptTokenCount": self.tokens_in,
                "candidatesTokenCount": self.tokens_out,
            },
        }


def _decode(data: Any, schema: dict[str, Any]) -> _Completion:
    if not isinstance(data, dict):
        return _Completion(problem="invalid_model_contract")
    usage = data.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    reported = all(
        type(usage.get(key)) is int and usage[key] >= 0
        for key in ("prompt_tokens", "completion_tokens")
    )
    invalid = _Completion(
        tokens_in=_count(usage.get("prompt_tokens")),
        tokens_out=_count(usage.get("completion_tokens")),
        problem="invalid_model_contract",
        outcome="usage_reported" if reported else "usage_unreported",
    )
    choices = data.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        return invalid
    choice = choices[0]
    if not isinstance(choice, dict) or choice.get("finish_reason") != "stop":
        return invalid
    message = choice.get("message")
    if not isinstance(message, dict) or message.get("refusal") or message.get("tool_calls"):
        return invalid
    if message.get("function_call"):
        return invalid
    content = message.get("content")
    if not isinstance(content, str) or not content.strip() or len(content) > MAX_RESPONSE_CHARS:
        return invalid
    try:
        parsed = json.loads(content, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        return invalid
    if not isinstance(parsed, dict) or set(parsed) - set(schema["properties"]):
        return invalid
    return replace(invalid, text=content, problem=None)


class OpenAIModel:
    available = True

    def __init__(
        self,
        api_key: str,
        *,
        model: str,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key.strip() or not model.strip():
            raise ValueError("OpenAI reserve not configured")
        self._key = api_key
        self.model = model
        self._timeout = timeout
        self._transport = transport

    def _request(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        name: str,
        *,
        deadline: float | None = None,
    ) -> _Completion:
        started = time.monotonic()
        remaining = deadline - started if deadline is not None else self._timeout
        if remaining <= 0:
            return _Completion(problem="provider_error", outcome="deadline_exhausted")
        payload = {
            "model": self.model,
            "messages": messages,
            "max_completion_tokens": MAX_OUTPUT_TOKENS,
            "store": False,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": _schema(schema)},
            },
        }
        try:
            with httpx.Client(
                timeout=min(self._timeout, remaining),
                transport=self._transport,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = client.post(
                    ENDPOINT,
                    json=payload,
                    headers={"Authorization": f"Bearer {self._key}"},
                )
        except httpx.HTTPError as exc:
            result = _Completion(
                problem="provider_error",
                outcome="timeout" if isinstance(exc, httpx.TimeoutException) else "network",
            )
        else:
            if response.status_code != 200:
                problem = (
                    "provider_error"
                    if response.status_code in {401, 402, 403, 404, 408, 429, 500, 502, 503, 504}
                    else "invalid_model_contract"
                )
                result = _Completion(problem=problem, outcome=f"http_{response.status_code}")
            else:
                try:
                    result = _decode(response.json(), schema)
                except (ValueError, RecursionError):
                    result = _Completion(problem="invalid_model_contract")
        counter.add(1, {"model": self.model, "outcome": result.outcome})
        log.info(
            "openai institutional",
            extra={
                "ctx": {
                    "model": self.model,
                    "ms": round((time.monotonic() - started) * 1000),
                    "tokens_in": result.tokens_in,
                    "tokens_out": result.tokens_out,
                    "transport_attempts": 1,
                    "transport_outcomes": [result.outcome],
                    "usage_unreported_attempts": int(result.outcome != "usage_reported"),
                    "problem": result.problem,
                }
            },
        )
        return result

    def reply(self, ctx: AiContext) -> AiReply:
        if (
            not (ctx.fm_portfolio or ctx.fm_managed_web)
            or not ctx.history
            or ctx.history[-1][0] != "customer"
        ):
            raise AiModelError("OpenAI reserve requires institutional customer scope")
        projected = replace(
            ctx,
            customer_name="",
            persona=_safe_text(ctx.persona),
            offers=tuple(
                replace(o, name=_safe_text(o.name), description=_safe_text(o.description))
                for o in ctx.offers
            ),
            knowledge=tuple((_safe_knowledge_title(q), _safe_text(a)) for q, a in ctx.knowledge),
            history=tuple(
                (role, _safe_text(body, prior_assistant=role == "assistant"))
                for role, body in ctx.history[-12:]
            ),
        )
        messages = [{"role": "system", "content": build_system_prompt(projected)}]
        messages.extend(
            {"role": "user" if role == "customer" else "assistant", "content": body}
            for role, body in projected.history
        )
        result = self._request(messages, RESPONSE_SCHEMA, "fm_text_proposal")
        if result.problem:
            raise AiModelError(result.problem)
        reply = parse_reply(result.envelope())
        return replace(reply, tokens_in=result.tokens_in, tokens_out=result.tokens_out)

    def check(self) -> tuple[bool, str]:
        """One tiny real call for the panel connection test; never logs the key."""
        result = self._request(
            [{"role": "user", "content": 'Responda somente {"ok": true}.'}],
            {"type": "OBJECT", "properties": {"ok": {"type": "BOOLEAN"}}, "required": ["ok"]},
            "connection_check",
        )
        return result.problem is None, result.outcome

    def reply_fm(self, ctx: FmModelContext) -> FmProposal:
        result = self._request(
            [
                {"role": "system", "content": build_fm_system_prompt(ctx)},
                {"role": "user", "content": ctx.data_json},
            ],
            FM_RESPONSE_SCHEMA,
            "fm_cognition_v2",
            deadline=ctx.deadline,
        )
        if result.problem:
            return FmProposal(
                tokens_in=result.tokens_in, tokens_out=result.tokens_out, problem=result.problem
            )
        return parse_fm_provider_response(result.envelope())


def _safe_knowledge_title(text: str) -> str:
    """Keep registered capability IDs (e.g. iron.access) that look like domains.

    The legacy classifier contract requires FM_NEEDS IDs copied from these titles;
    only exact registered IDs survive, everything else is still minimized.
    """
    kept: list[str] = []

    def hold(match: re.Match[str]) -> str:
        kept.append(match.group(0))
        return f"FMCAPID{len(kept) - 1}X"

    held = _CAP_ID.sub(hold, text)
    safe = _safe_text(held)
    for index, key in enumerate(kept):
        safe = safe.replace(f"FMCAPID{index}X", key)
    return safe


_CAP_ID = re.compile(
    r"(?<![\w.])(?:"
    + "|".join(re.escape(k) for k in sorted(CAP_BY_KEY, key=len, reverse=True))
    + r")(?![\w-])"
)
