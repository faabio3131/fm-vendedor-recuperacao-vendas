from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, SecretStr

from fm_seller.api.deps import COOKIE, get_db, get_principal
from fm_seller.auth.google import GoogleVerifier
from fm_seller.config import Settings
from fm_seller.security import restricted
from fm_seller.services import login_with_google, revoke_all_sessions, revoke_session

router = APIRouter(prefix="/auth", tags=["autenticação"])


class GoogleLogin(BaseModel):
    id_token: str = Field(min_length=10, max_length=4096)


@router.post("/google")
def google_login(body: GoogleLogin, request: Request, response: Response) -> dict[str, str]:
    settings: Settings = request.app.state.settings
    verifier: GoogleVerifier = request.app.state.verifier
    identity = verifier.verify(body.id_token)
    token = login_with_google(get_db(request), settings, identity)
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {"status": "ok"}


@router.post("/logout-all")
def logout_all(request: Request, response: Response) -> dict[str, int]:
    """Encerra todas as sessões da pessoa (todos os aparelhos), inclusive esta."""
    principal = get_principal(request)
    closed = revoke_all_sessions(get_db(request), principal.user_id)
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(restricted.COOKIE, path="/v1")
    return {"closed": closed}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    token = request.cookies.get(COOKIE)
    if token:
        revoke_session(get_db(request), token)
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(restricted.COOKIE, path="/v1")
    return {"status": "ok"}


class RestrictedLogin(BaseModel):
    password: SecretStr


@router.post("/restricted/unlock")
def unlock_restricted(
    body: RestrictedLogin, request: Request, response: Response
) -> dict[str, int]:
    p = get_principal(request)
    session = request.cookies.get(COOKIE)
    assert session is not None
    token = restricted.unlock(get_db(request), p, session, body.password.get_secret_value())
    response.set_cookie(
        restricted.COOKIE,
        token,
        max_age=restricted.TTL_SECONDS,
        httponly=True,
        secure=request.app.state.settings.cookie_secure,
        samesite="lax",
        path="/v1",
    )
    return {"expires_in": restricted.TTL_SECONDS}


@router.post("/restricted/lock")
def lock_restricted(request: Request, response: Response) -> dict[str, str]:
    p = get_principal(request)
    restricted.lock(
        get_db(request), p, request.cookies.get(COOKIE), request.cookies.get(restricted.COOKIE)
    )
    response.delete_cookie(restricted.COOKIE, path="/v1")
    return {"status": "locked"}
