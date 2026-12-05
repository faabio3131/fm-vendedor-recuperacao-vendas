"""Owner step-up. No password enrollment or reset via an existing browser session."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta

from fm_seller.db import Database
from fm_seller.errors import AppError, forbidden
from fm_seller.services import Principal, audit, hash_token

COOKIE = "fm_restricted"
TTL_SECONDS = 300


def derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=32768,
        r=8,
        p=3,
        maxmem=128 * 1024 * 1024,
        dklen=32,
    )


def valid_password(password: str) -> bool:
    return 12 <= len(password) <= 128 and len(password.encode("utf-8")) <= 512


def provision(db: Database, tenant_id: uuid.UUID, user_id: uuid.UUID, password: str) -> None:
    """Trusted provisioning CLI only; no session-authorized enrollment endpoint."""
    if not valid_password(password):
        raise ValueError("Use uma senha independente de 12 a 128 caracteres.")
    salt = secrets.token_bytes(16)
    digest = derive(password, salt)
    with db.tx(system=True) as conn:
        member = conn.execute(
            "SELECT role FROM memberships WHERE tenant_id=%s AND user_id=%s FOR UPDATE",
            (tenant_id, user_id),
        ).fetchone()
        if not member or member["role"] != "owner":
            raise ValueError("Vínculo de proprietário não encontrado.")
        conn.execute(
            "INSERT INTO restricted_owner_access(tenant_id,user_id,salt,password_hash) "
            "VALUES (%s,%s,%s,%s) ON CONFLICT (tenant_id,user_id) DO UPDATE SET "
            "salt=excluded.salt,password_hash=excluded.password_hash,failures=0,"
            "blocked_until=NULL,grant_session_hash=NULL,grant_token_hash=NULL,"
            "grant_expires_at=NULL",
            (tenant_id, user_id, salt, digest),
        )
        audit(conn, tenant_id=tenant_id, actor=user_id, action="restricted.credential_provisioned")


def require_owner(p: Principal) -> None:
    if p.role != "owner":
        raise forbidden("Área exclusiva do proprietário.")


def unlock(db: Database, p: Principal, session: str, password: str) -> str:
    require_owner(p)
    failure = AppError(403, "restricted_invalid", "Não foi possível desbloquear a área restrita.")
    result: str | None = None
    with db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
        row = conn.execute(
            "SELECT salt,password_hash,failures,blocked_until,now() AS db_now "
            "FROM restricted_owner_access WHERE tenant_id=%s AND user_id=%s FOR UPDATE",
            (p.tenant_id, p.user_id),
        ).fetchone()
        if row is None:
            raise AppError(403, "restricted_not_enrolled", "Área restrita ainda não ativada.")
        now = row["db_now"]
        if row["blocked_until"] and row["blocked_until"] > now:
            raise AppError(429, "restricted_locked", "Aguarde antes de tentar novamente.")
        if valid_password(password) and hmac.compare_digest(
            derive(password, bytes(row["salt"])), bytes(row["password_hash"])
        ):
            result = secrets.token_urlsafe(32)
            conn.execute(
                "UPDATE restricted_owner_access SET failures=0,blocked_until=NULL,"
                "grant_session_hash=%s,grant_token_hash=%s,grant_expires_at=%s "
                "WHERE tenant_id=%s AND user_id=%s",
                (
                    hash_token(session),
                    hash_token(result),
                    now + timedelta(seconds=TTL_SECONDS),
                    p.tenant_id,
                    p.user_id,
                ),
            )
            audit(conn, tenant_id=p.tenant_id, actor=p.user_id, action="restricted.unlocked")
        else:
            count = 1 if row["blocked_until"] else min(5, row["failures"] + 1)
            conn.execute(
                "UPDATE restricted_owner_access SET failures=%s,blocked_until=%s,"
                "grant_session_hash=NULL,grant_token_hash=NULL,grant_expires_at=NULL "
                "WHERE tenant_id=%s AND user_id=%s",
                (
                    count,
                    now + timedelta(minutes=15) if count == 5 else None,
                    p.tenant_id,
                    p.user_id,
                ),
            )
            audit(conn, tenant_id=p.tenant_id, actor=p.user_id, action="restricted.denied")
    if result is None:
        raise failure
    return result


def require_grant(db: Database, p: Principal, session: str | None, token: str | None) -> None:
    require_owner(p)
    if session and token:
        with db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            if conn.execute(
                "SELECT 1 FROM restricted_owner_access WHERE tenant_id=%s AND user_id=%s "
                "AND grant_session_hash=%s AND grant_token_hash=%s AND grant_expires_at>now()",
                (p.tenant_id, p.user_id, hash_token(session), hash_token(token)),
            ).fetchone():
                return
    raise AppError(403, "restricted_required", "Desbloqueie a área restrita com sua senha.")


def lock(db: Database, p: Principal, session: str | None, token: str | None) -> None:
    require_owner(p)
    if not session or not token:
        return
    with db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
        changed = conn.execute(
            "UPDATE restricted_owner_access SET grant_session_hash=NULL,grant_token_hash=NULL,"
            "grant_expires_at=NULL WHERE tenant_id=%s AND user_id=%s "
            "AND grant_session_hash=%s AND grant_token_hash=%s",
            (p.tenant_id, p.user_id, hash_token(session), hash_token(token)),
        ).rowcount
        if changed:
            audit(conn, tenant_id=p.tenant_id, actor=p.user_id, action="restricted.locked")


def main() -> None:
    """Run interactively on the trusted host after independent identity verification."""
    import argparse
    import getpass

    from fm_seller.config import get_settings

    parser = argparse.ArgumentParser(description="Ativar/rotacionar senha de área restrita")
    parser.add_argument("tenant_id", type=uuid.UUID)
    parser.add_argument("user_id", type=uuid.UUID)
    args = parser.parse_args()
    password = getpass.getpass("Nova senha independente: ")
    if password != getpass.getpass("Confirme a senha: "):
        raise SystemExit("Senhas não coincidem.")
    db = Database(get_settings().database_url)
    db.open()
    try:
        provision(db, args.tenant_id, args.user_id, password)
    finally:
        db.close()
    print("Área restrita ativada; autorizações anteriores revogadas.")


if __name__ == "__main__":
    main()
