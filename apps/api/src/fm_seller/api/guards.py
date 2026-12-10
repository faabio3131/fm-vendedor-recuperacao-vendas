"""Defesas da borda da API: limite de taxa, tamanho de corpo e cabeçalhos de segurança.

Tudo aqui é independente de rota: a regra olha método e caminho. Ver docs/SEGURANCA.md.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import uuid
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from fm_seller.api.deps import COOKIE
from fm_seller.config import Settings
from fm_seller.security.ratelimit import RateLimiter

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
WEBHOOKS = ("/v1/webhooks/", "/v1/platform/webhooks/", "/v1/control-plane/")
FAILED_WEBHOOK = {400, 401, 403, 404}
Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]


_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


def request_id_for(header: str | None) -> str:
    """O ID do cabeçalho só vale se for curto e simples (nada que forje linha de log)."""
    return header if header and _REQUEST_ID.match(header) else uuid.uuid4().hex


def security_headers(cfg: Settings) -> dict[str, str]:
    """Cabeçalhos de uma API que só devolve JSON: nada embutível, nada interpretado como página."""
    headers = {
        "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Resource-Policy": "same-site",
    }
    if cfg.is_production_like:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return headers


def client_ip(request: Request, trust_proxy: bool, trusted_proxy_cidrs: str = "") -> str:
    """Só aceita XFF do peer autorizado. Seleciona o primeiro salto não confiável à direita."""
    peer = request.client.host if request.client else "desconhecido"
    if not trust_proxy or not trusted_proxy_cidrs.strip():
        return peer
    try:
        networks = tuple(
            ipaddress.ip_network(part.strip(), strict=False)
            for part in trusted_proxy_cidrs.split(",")
            if part.strip()
        )
        peer_ip = ipaddress.ip_address(peer)
        if not any(peer_ip in network for network in networks):
            return peer
        headers = request.headers.getlist("x-forwarded-for")
        if len(headers) != 1 or not headers[0].strip():
            return peer
        hops = [part.strip() for part in headers[0].split(",")]
        if not hops or len(hops) > 32:
            return peer
        addresses = [ipaddress.ip_address(part) for part in hops]
        # Ignore IPs de proxies confiáveis; o primeiro não confiável é o cliente real.
        for address in reversed(addresses):
            if not any(address in network for network in networks):
                return str(address)
    except ValueError:
        return peer
    return peer


def _account_key(request: Request, ip: str) -> str:
    token = request.cookies.get(COOKIE)
    if not token:
        return "ip:" + ip
    return "acct:" + hashlib.sha256(token.encode()).hexdigest()[:24]


def is_sensitive(request: Request) -> bool:
    """Exportação, apagamento, importação e planilha: pedido caro ou que mexe em dado pessoal."""
    path = request.url.path
    if path == "/v1/connections/evolution/connect" and request.method == "POST":
        return True  # QR tem segredo de pareamento temporário; aplicar limite sensível
    if path.startswith(("/v1/privacy", "/v1/admin", "/v1/auth/restricted")):
        return request.method in UNSAFE
    if path.endswith(".csv"):
        return True
    return request.method in UNSAFE and path.endswith("/import")


class Guards:
    def __init__(self, cfg: Settings, limiter: RateLimiter | None = None) -> None:
        self.cfg = cfg
        self.limiter = limiter or RateLimiter()

    def too_many(self, retry_after: int) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={
                "error": {
                    "code": "rate_limited",
                    "message": "Muitas tentativas. Tente de novo em alguns instantes.",
                }
            },
            headers={"Retry-After": str(retry_after)},
        )

    def before(self, request: Request) -> JSONResponse | None:
        """Devolve a resposta 429 se o pedido passou do limite; None se pode seguir."""
        cfg = self.cfg
        if not cfg.rate_limit_enabled:
            return None
        path = request.url.path
        ip = client_ip(request, cfg.trust_proxy, cfg.trusted_proxy_cidrs)
        lim = self.limiter
        if path.startswith(WEBHOOKS):
            fail_key, window = f"whfail:{ip}", 600
            if lim.count(fail_key, window) >= cfg.rate_webhook_fail_per_10min:
                return self.too_many(lim.retry_after(fail_key, window))
            ok, wait = lim.check(f"wh:{ip}", cfg.rate_webhook_per_min, 60)
            return None if ok else self.too_many(wait)
        if not path.startswith("/v1/") or path in ("/v1/health", "/v1/ready"):
            return None
        if path == "/v1/auth/google" and request.method == "POST":
            ok, wait = lim.check(f"login:{ip}", cfg.rate_login_per_5min, 300)
            if not ok:
                return self.too_many(wait)
        if path == "/v1/connections/evolution/qr" and request.method == "GET":
            # QR contém segredo temporário: impedir polling abusivo por sessão.
            ok, wait = lim.check("evoqr:" + _account_key(request, ip), 8, 60)
            if not ok:
                return self.too_many(wait)
        if path in WEB_CHAT_PATHS and request.method == "POST":
            # Sem cookie de conta: cada chamada real ao modelo tem custo, então o teto é por
            # IP e bem mais apertado que o limite genérico da API abaixo.
            ok, wait = lim.check(f"webchat:{ip}", cfg.web_chat_rate_per_min, 60)
            if not ok:
                return self.too_many(wait)
        if is_sensitive(request):
            ok, wait = lim.check(
                "sens:" + _account_key(request, ip), cfg.rate_sensitive_per_10min, 600
            )
            if not ok:
                return self.too_many(wait)
        ok, wait = lim.check(f"api:{ip}", cfg.rate_api_per_min, 60)
        return None if ok else self.too_many(wait)

    def after(self, request: Request, status: int) -> None:
        """Webhook recusado (segredo, assinatura, conexão ou corpo errado): falha do IP."""
        if (
            self.cfg.rate_limit_enabled
            and request.url.path.startswith(WEBHOOKS)
            and status in FAILED_WEBHOOK
        ):
            self.limiter.add(
                f"whfail:{client_ip(request, self.cfg.trust_proxy, self.cfg.trusted_proxy_cidrs)}"
            )


class BodyTooLarge(Exception):
    """Corpo passou do limite no meio da leitura (sem Content-Length ou em pedaços)."""


def _is_too_large(exc: BaseException) -> bool:
    """O erro pode chegar embrulhado num grupo de exceções (as tarefas internas do Starlette)."""
    if isinstance(exc, BodyTooLarge):
        return True
    if isinstance(exc, BaseExceptionGroup):
        return any(_is_too_large(e) for e in exc.exceptions)
    return False


class BodyLimitMiddleware:
    """Recusa corpo grande demais antes de ele ir inteiro para a memória (inclusive em pedaços)."""

    def __init__(self, app: Callable[..., Awaitable[None]], max_bytes: int, cfg: Settings) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.cfg = cfg

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        limit = self.max_bytes
        # Narrow, authenticated upload routes; other API requests keep the usual cap.
        if path == "/v1/seller/menu-import/preview":
            limit = max(limit, 8_000_000)
        elif path.startswith("/v1/seller/offers/") and path.endswith("/photos"):
            limit = max(limit, 3_000_000)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            await self._refuse(send)
            return
        seen = 0
        started = False

        async def tracked(message: MutableMapping[str, Any]) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        async def limited() -> MutableMapping[str, Any]:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    raise BodyTooLarge
            return message

        try:
            await self.app(scope, limited, tracked)
        except BaseException as exc:
            if started or not _is_too_large(exc):
                raise
            await self._refuse(send)

    async def _refuse(self, send: Send) -> None:
        body = json.dumps(
            {"error": {"code": "payload_too_large", "message": "Corpo grande demais."}}
        ).encode()
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"x-request-id", uuid.uuid4().hex.encode()),
        ]
        headers += [(k.lower().encode(), v.encode()) for k, v in security_headers(self.cfg).items()]
        await send({"type": "http.response.start", "status": 413, "headers": headers})
        await send({"type": "http.response.body", "body": body})


WEB_CHAT_PATHS = {"/v1/web/chat", "/v1/web/chat/v2"}


class WebChatCorsMiddleware:
    """CORS só para `/v1/web/chat`: não alarga o CORS global (que é o da origem única do
    painel). Fail-closed: sem origem autorizada, nenhum cabeçalho de CORS é adicionado e o
    navegador do visitante bloqueia a leitura da resposta sozinho."""

    def __init__(
        self, app: Callable[..., Awaitable[None]], allowed_origins: tuple[str, ...]
    ) -> None:
        self.app = app
        self.allowed = set(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") not in WEB_CHAT_PATHS:
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        origin = (headers.get(b"origin") or b"").decode()
        allowed = origin in self.allowed

        if scope["method"] == "OPTIONS":
            resp_headers = [(b"content-length", b"0")]
            if allowed:
                resp_headers += [
                    (b"access-control-allow-origin", origin.encode()),
                    (b"access-control-allow-methods", b"POST, OPTIONS"),
                    (b"access-control-allow-headers", b"content-type"),
                    (b"access-control-max-age", b"600"),
                    (b"vary", b"Origin"),
                ]
            await send({"type": "http.response.start", "status": 204, "headers": resp_headers})
            await send({"type": "http.response.body", "body": b""})
            return

        async def tagged(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start" and allowed:
                extra = [(b"access-control-allow-origin", origin.encode()), (b"vary", b"Origin")]
                message["headers"] = [*list(message.get("headers") or []), *extra]
            await send(message)

        await self.app(scope, receive, tagged)
