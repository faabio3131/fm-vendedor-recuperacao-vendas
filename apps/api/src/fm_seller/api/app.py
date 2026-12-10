"""Fábrica da aplicação FastAPI. Dependências entram por parâmetro (testável sem rede)."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from fm_seller import __version__
from fm_seller.ai.model import AiModel, build_ai_model
from fm_seller.api.guards import (
    WEB_CHAT_PATHS,
    BodyLimitMiddleware,
    Guards,
    WebChatCorsMiddleware,
    request_id_for,
    security_headers,
)
from fm_seller.api.routes import (
    admin,
    auth,
    captures,
    connections,
    control_plane,
    evolution,
    evolution_webhook,
    health,
    me,
    merchant,
    onboarding,
    plan,
    platform,
    privacy,
    recovery,
    reports,
    seller,
    social,
    web_chat,
    webhooks,
    whatsapp,
)
from fm_seller.auth.google import GoogleVerifier, build_verifier
from fm_seller.channels.templates_gateway import TemplateGateway, build_template_gateway
from fm_seller.config import Settings, get_settings
from fm_seller.db import Database
from fm_seller.errors import AppError
from fm_seller.events.ingest import EventHandler
from fm_seller.logging_setup import setup_logging
from fm_seller.merchant.asaas import AsaasClient
from fm_seller.providers.evolution_pairing import EvolutionPairingService
from fm_seller.providers.testers import ConnectionTester, build_tester
from fm_seller.recovery.engine import handle_event
from fm_seller.security.crypto import SecretBox
from fm_seller.services import ConnectionService

log = logging.getLogger("fm_seller.http")
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def create_app(
    settings: Settings | None = None,
    *,
    db: Database | None = None,
    verifier: GoogleVerifier | None = None,
    tester: ConnectionTester | None = None,
    box: SecretBox | None = None,
    event_handler: EventHandler | None = None,
    templates: TemplateGateway | None = None,
    ai_model: AiModel | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    setup_logging()
    database = db or Database(cfg.database_url)
    secret_box = box or SecretBox(cfg.secrets_keys)
    google = verifier or build_verifier(cfg.env, cfg.google_client_id)
    conn_tester = tester or build_tester(cfg)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if db is None:
            database.open()
        yield
        if db is None:
            database.close()

    # Em staging/produção a descrição da API (/docs, /openapi.json) não fica exposta.
    hide = cfg.is_production_like
    app = FastAPI(
        title="AtendeVendeIA",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if hide else "/docs",
        redoc_url=None if hide else "/redoc",
        openapi_url=None if hide else "/openapi.json",
    )
    guards = Guards(cfg)
    app.state.guards = guards
    fixed_headers = security_headers(cfg)
    app.state.settings = cfg
    app.state.db = database
    app.state.verifier = google
    app.state.connections = ConnectionService(database, cfg, secret_box, conn_tester)
    app.state.evolution_pairing = EvolutionPairingService(database, secret_box, cfg)
    app.state.box = secret_box
    app.state.merchant_provider = AsaasClient()
    app.state.event_handler = event_handler or handle_event
    app.state.templates = templates or build_template_gateway(cfg)
    app.state.ai_model = ai_model or build_ai_model(cfg)
    app.state.ai_check_at = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[cfg.web_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-Tenant-Id"],
    )

    @app.middleware("http")
    async def request_guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request_id_for(
            request.headers.get("x-request-id") or request.headers.get("x-correlation-id")
        )
        started = time.perf_counter()
        limited = guards.before(request)
        if limited is not None:
            limited.headers["x-request-id"] = request_id
            for name, value in fixed_headers.items():
                limited.headers[name] = value
            return limited
        if (
            request.method in UNSAFE
            and not request.url.path.startswith(("/v1/webhooks/", "/v1/platform/webhooks/"))
            and request.url.path not in WEB_CHAT_PATHS
        ):
            origin = request.headers.get("origin")
            if origin != cfg.web_origin:
                response: Response = JSONResponse(
                    status_code=403,
                    content={"error": {"code": "bad_origin", "message": "Origem não permitida."}},
                )
                response.headers["x-request-id"] = request_id
                for name, value in fixed_headers.items():
                    response.headers[name] = value
                return response
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        for name, value in fixed_headers.items():
            response.headers[name] = value
        if request.url.path.startswith("/v1/") and "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"  # nada de dado de cliente em cache
        guards.after(request, response.status_code)
        log.info(
            "request",
            extra={
                "ctx": {
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                }
            },
        )
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}}
        )

    app.add_middleware(BodyLimitMiddleware, max_bytes=cfg.max_body_bytes, cfg=cfg)
    app.add_middleware(WebChatCorsMiddleware, allowed_origins=cfg.web_chat_allowed_origins)
    app.include_router(health.router, prefix="/v1")
    app.include_router(auth.router, prefix="/v1")
    app.include_router(me.router, prefix="/v1")
    app.include_router(admin.router, prefix="/v1")
    app.include_router(control_plane.router, prefix="/v1")
    app.include_router(onboarding.router, prefix="/v1")
    app.include_router(plan.router, prefix="/v1")
    app.include_router(privacy.router, prefix="/v1")
    app.include_router(evolution.router, prefix="/v1")
    app.include_router(evolution_webhook.router, prefix="/v1")
    app.include_router(connections.router, prefix="/v1")
    app.include_router(captures.router, prefix="/v1")
    app.include_router(whatsapp.router, prefix="/v1")  # antes do genérico: rota específica
    for social_router in social.routers:
        app.include_router(social_router, prefix="/v1")
    app.include_router(webhooks.router, prefix="/v1")
    app.include_router(platform.router, prefix="/v1")
    app.include_router(recovery.router, prefix="/v1")
    app.include_router(merchant.router, prefix="/v1")
    app.include_router(merchant.webhook_router, prefix="/v1")
    app.include_router(reports.router, prefix="/v1")
    app.include_router(seller.router, prefix="/v1")
    app.include_router(web_chat.router, prefix="/v1")
    return app
