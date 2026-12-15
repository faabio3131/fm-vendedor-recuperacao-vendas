from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from fm_seller.api.deps import get_connection_service, get_db, get_restricted_principal
from fm_seller.channels.staff_handoff import (
    StaffHandoffStatus,
    get_staff_handoff,
    put_staff_handoff,
)
from fm_seller.db import Database
from fm_seller.errors import bad_request
from fm_seller.security.restricted import require_owner
from fm_seller.services import ConnectionService, Principal

router = APIRouter(prefix="/connections", tags=["conexões"])

Svc = Annotated[ConnectionService, Depends(get_connection_service)]
Who = Annotated[Principal, Depends(get_restricted_principal)]


class ConnectionIn(BaseModel):
    values: dict[str, str] = Field(default_factory=dict, max_length=20)


@router.get("")
def list_connections(svc: Svc, p: Who) -> list[dict[str, Any]]:
    return svc.list(p)


@router.get("/staff-handoff")
def get_staff_handoff_settings(
    db: Annotated[Database, Depends(get_db)], p: Who
) -> StaffHandoffStatus:
    return get_staff_handoff(db, p)


@router.put("/staff-handoff")
async def put_staff_handoff_settings(
    request: Request, db: Annotated[Database, Depends(get_db)], p: Who
) -> StaffHandoffStatus:
    require_owner(p)
    # Validate locally so malformed or unaccepted input is never reflected by 422.
    try:
        body: object = await request.json()
    except ValueError:
        raise bad_request("staff_destination_invalid", "Envie um objeto JSON válido.") from None
    return await run_in_threadpool(put_staff_handoff, db, p, body)


@router.put("/{provider}")
def put_connection(provider: str, body: ConnectionIn, svc: Svc, p: Who) -> dict[str, Any]:
    return svc.put(p, provider, body.values)


@router.post("/{provider}/test")
def test_connection(provider: str, svc: Svc, p: Who) -> dict[str, Any]:
    return svc.test(p, provider)


@router.delete("/{provider}")
def delete_connection(provider: str, svc: Svc, p: Who) -> dict[str, str]:
    svc.delete(p, provider)
    return {"status": "removed"}
