"""Merchant orders: deterministic catalog pricing, per-tenant Asaas settlement.

No sensitive card numbers, CPF or provider secrets are persisted in orders or
returned to the browser. Provider sends funds directly to merchant's account.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fm_seller.channels.outbound import enqueue_text
from fm_seller.channels.reply_policy import connected_whatsapp_provider, window_open
from fm_seller.config import Settings
from fm_seller.db import Conn, Database
from fm_seller.errors import AppError, bad_request, forbidden, not_found
from fm_seller.events.normalize import PURCHASE_APPROVED, CheckoutEvent, normalize_phone_br
from fm_seller.merchant.asaas import (
    AsaasClient,
    ProviderRejected,
    ProviderUncertain,
    safe_invoice_url,
)
from fm_seller.merchant.fulfillment import create_order_in_tx, set_zone
from fm_seller.merchant.gateways import (
    LABELS,
    PROVIDERS,
    HostedGateway,
    payment_url,
    provider_client,
    verified_provider_charge,
)
from fm_seller.recovery.engine import handle_event
from fm_seller.security.crypto import SecretBox
from fm_seller.services import EDIT_ROLES, Principal, audit, tenant_features

log = logging.getLogger("fm_seller.merchant")
MAX_ITEMS = 20
MAX_TOTAL_CENTS = 10_000_000
PROVIDER_PENDING = {"PENDING", "OVERDUE", "AWAITING_RISK_ANALYSIS", "AUTHORIZED"}
PROVIDER_PAID = {"CONFIRMED", "RECEIVED"}
PROVIDER_REFUND = {"REFUNDED"}
PROVIDER_DISPUTE = {"CHARGEBACK_REQUESTED", "CHARGEBACK_DISPUTE"}
PROVIDER_REVIEW = {"PARTIALLY_REFUNDED", "REFUND_IN_PROGRESS", "CHARGEBACK_REVERSAL"}


def _text(value: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise bad_request("invalid_field", "Campo obrigatório inválido.")
    return value.strip()


def _cpf_valid(value: str) -> bool:
    numbers = re.sub(r"\D", "", value)
    if len(numbers) != 11 or len(set(numbers)) == 1:
        return False
    for i in (9, 10):
        result = (sum(int(v) * (i + 1 - j) for j, v in enumerate(numbers[:i])) * 10) % 11
        if result == 10:
            result = 0
        if result != int(numbers[i]):
            return False
    return True


def _cnpj_valid(value: str) -> bool:
    numbers = re.sub(r"\D", "", value)
    if len(numbers) != 14 or len(set(numbers)) == 1:
        return False
    for i, weights in (
        (12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]),
        (13, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]),
    ):
        residue = sum(int(x) * w for x, w in zip(numbers[:i], weights, strict=True)) % 11
        if (11 - residue if residue >= 2 else 0) != int(numbers[i]):
            return False
    return True


def _only_tax_id(raw: str) -> str:
    if len(raw) > 25:
        raise bad_request("invalid_tax_id", "CPF/CNPJ inválido.")
    result = re.sub(r"\D", "", raw)
    if not (_cpf_valid(result) or _cnpj_valid(result)):
        raise bad_request("invalid_tax_id", "CPF/CNPJ inválido.")
    return result


def _order_data(row: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "status": row["status"],
        "customer_name": row["customer_name"],
        "customer_phone": row["customer_phone"],
        "customer_email": row["customer_email"],
        "items_cents": row["items_cents"],
        "delivery_fee_cents": row["delivery_fee_cents"],
        "total_cents": row["total_cents"],
        "created_at": row["created_at"],
        "paid_at": row["paid_at"],
        "settled_at": row["settled_at"],
        "items": [
            {
                "name": x["product_name"],
                "quantity": x["quantity"],
                "unit_price_cents": x["unit_price_cents"],
                "line_cents": x["line_cents"],
            }
            for x in items
        ],
        "charge": (
            {
                "status": row["charge_status"],
                "invoice_url": row["invoice_url"],
                "mode": row["mode"],
                "provider": row["provider"],
            }
            if row.get("charge_status")
            else None
        ),
    }


def _close_recovery_after_paid(
    conn: Conn, tenant_id: uuid.UUID, oid: uuid.UUID, now: datetime
) -> None:
    """Only verified Asaas payment can close matched recovery cases.

    Match by buyer identity AND product, never by checkout link or model text.
    No separate notifications are enqueued here.
    """
    purchase = conn.execute(
        "SELECT customer_name,customer_phone,customer_email FROM merchant_orders "
        "WHERE tenant_id=%s AND id=%s",
        (tenant_id, oid),
    ).fetchone()
    if purchase is None:
        return
    phone = normalize_phone_br(purchase["customer_phone"])
    email = purchase["customer_email"] or None
    if not phone and not email:
        return
    items = conn.execute(
        "SELECT offer_id,product_name,line_cents FROM merchant_order_items "
        "WHERE tenant_id=%s AND order_id=%s",
        (tenant_id, oid),
    ).fetchall()
    for item in items:
        handle_event(
            conn,
            tenant_id,
            CheckoutEvent(
                kind=PURCHASE_APPROVED,
                source_event="merchant.asaas.confirmed",
                external_ref="av-" + str(oid),
                name=purchase["customer_name"],
                email=email,
                phone=phone,
                product_id=str(item["offer_id"]),
                product_name=item["product_name"],
                amount_cents=item["line_cents"],
                payment_url=None,
            ),
            now=now,
        )


def _notify_paid_for_chat(conn: Conn, tenant: uuid.UUID, oid: uuid.UUID) -> None:
    """One receipt of provider-confirmed payment, only in an eligible open session."""
    row = conn.execute(
        "SELECT c.conversation_id,cv.status,cv.last_inbound_at,ct.phone "
        "FROM merchant_conversation_carts c "
        "JOIN conversations cv ON cv.id=c.conversation_id "
        "AND cv.tenant_id=c.tenant_id "
        "JOIN contacts ct ON ct.id=cv.contact_id AND ct.tenant_id=cv.tenant_id "
        "WHERE c.tenant_id=%s AND c.order_id=%s",
        (tenant, oid),
    ).fetchone()
    if not row or row["status"] != "bot":
        return
    if not window_open(row["last_inbound_at"], datetime.now(UTC)):
        return
    if connected_whatsapp_provider(conn, tenant) is None:
        return
    if conn.execute(
        "SELECT 1 FROM suppressions WHERE tenant_id=%s AND identity=%s",
        (tenant, row["phone"]),
    ).fetchone():
        return
    # No price or additional content comes from an LLM or webhook payload.
    result = conn.execute(
        "SELECT provider FROM merchant_charges WHERE tenant_id=%s AND order_id=%s",
        (tenant, oid),
    ).fetchone()
    brand = LABELS.get(result["provider"], "provedor") if result else "provedor"
    enqueue_text(
        conn,
        tenant,
        row["conversation_id"],
        "bot",
        f"Pagamento confirmado pelo {brand}. Seu pedido foi registrado como pago. "
        "O estabelecimento dará continuidade ao atendimento. Obrigado!",
    )


class MerchantService:
    def __init__(
        self,
        db: Database,
        box: SecretBox,
        settings: Settings,
        provider: AsaasClient | None = None,
    ) -> None:
        self.db, self.box, self.settings = db, box, settings
        self.provider = provider or AsaasClient()

    def _client(self, name: str, *, webhook_url: str | None = None) -> AsaasClient | HostedGateway:
        return provider_client(name, asaas=self.provider, webhook_url=webhook_url)

    def guard(self, p: Principal, *, edit: bool = False) -> None:
        _, _, features = tenant_features(self.db, p)
        if "ai.seller" not in features:
            raise AppError(403, "plan_required", "Seu plano atual não permite pedidos financeiros.")
        if edit and p.role not in EDIT_ROLES:
            raise forbidden("Só proprietário e administrador podem operar cobranças.")

    def _account(
        self, conn: Conn, tenant_id: uuid.UUID, provider: str | None = None
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if provider is None:
            row = conn.execute(
                "SELECT * FROM merchant_accounts WHERE tenant_id=%s AND active=true",
                (tenant_id,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM merchant_accounts WHERE tenant_id=%s AND provider=%s",
                (tenant_id, provider),
            ).fetchone()
        if row is None or row["verified_at"] is None:
            raise AppError(
                409, "merchant_not_ready", "Conecte e verifique sua conta de pagamentos."
            )
        credentials = self.box.decrypt(
            row["credentials_encrypted"],
            tenant_id=str(tenant_id),
            provider="merchant:" + row["provider"],
        )
        return row, credentials

    def get_account(self, p: Principal) -> dict[str, Any]:
        self.guard(p)
        with self.db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            row = conn.execute(
                "SELECT provider,mode,public_id,verified_at,delivery_fee_cents "
                "FROM merchant_accounts WHERE tenant_id=%s AND active=true",
                (p.tenant_id,),
            ).fetchone()
            accounts = conn.execute(
                "SELECT provider,mode,verified_at,active FROM merchant_accounts "
                "WHERE tenant_id=%s ORDER BY provider",
                (p.tenant_id,),
            ).fetchall()
        entries = [
            {
                "provider": x["provider"],
                "mode": x["mode"],
                "verified": bool(x["verified_at"]),
                "active": x["active"],
            }
            for x in accounts
        ]
        if not row:
            return {
                "provider": "asaas",
                "configured": False,
                "verified": False,
                "accounts": entries,
            }
        return {
            "provider": row["provider"],
            "configured": True,
            "verified": bool(row["verified_at"]),
            "accounts": entries,
            "mode": row["mode"],
            "delivery_fee_cents": row["delivery_fee_cents"],
            "webhook_url": self.settings.public_base_url.rstrip("/")
            + "/v1/webhooks/merchant/"
            + row["provider"]
            + "/"
            + row["public_id"],
        }

    def configure(
        self,
        p: Principal,
        mode: str,
        access_token: str,
        webhook_token: str,
        delivery_fee_cents: int,
        provider: str = "asaas",
    ) -> dict[str, Any]:
        self.guard(p, edit=True)
        if provider not in PROVIDERS:
            raise bad_request("merchant_provider", "Provedor de pagamento inválido.")
        if mode not in ("sandbox", "production"):
            raise bad_request("payment_mode", "Ambiente financeiro inválido.")
        if len(access_token) < 20 or len(access_token) > 512:
            raise bad_request("access_token", "Chave da API inválida.")
        if not (32 <= len(webhook_token) <= 255) or any(c.isspace() for c in webhook_token):
            raise bad_request("webhook_token", "Use token independente com 32 a 255 caracteres.")
        if not (0 <= delivery_fee_cents <= 100_000):
            raise bad_request("delivery_fee", "Taxa de entrega inválida.")
        if hmac.compare_digest(access_token, webhook_token):
            raise bad_request("webhook_token", "Webhook precisa de um segredo diferente da API.")
        # Verification cannot be claimed from a simulated or failed response.
        try:
            verified = self._client(provider).verify_account(mode, access_token)
        except (ProviderRejected, ProviderUncertain):
            raise AppError(
                503, "provider_not_verified", "Não foi possível verificar a conta Asaas."
            ) from None
        if not verified:
            raise AppError(
                409,
                "merchant_unapproved",
                "A conta de pagamentos não foi validada pelo provedor.",
            )
        encrypted = self.box.encrypt(
            {"access_token": access_token, "webhook_token": webhook_token},
            tenant_id=str(p.tenant_id),
            provider="merchant:" + provider,
        )
        with self.db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                ("merchant-account:" + str(p.tenant_id),),
            )
            active = conn.execute(
                "SELECT count(*) AS count FROM merchant_charges ch "
                "JOIN merchant_orders o ON o.id=ch.order_id "
                "WHERE ch.tenant_id=%s AND ch.provider=%s AND o.status IN "
                "('charging','awaiting_payment','paid','disputed')",
                (p.tenant_id, provider),
            ).fetchone()
            if active and active["count"]:
                raise AppError(
                    409,
                    "merchant_account_locked",
                    "Não altere credenciais enquanto houver cobranças ou pagamentos vinculados.",
                )
            conn.execute(
                "UPDATE merchant_accounts SET active=false WHERE tenant_id=%s",
                (p.tenant_id,),
            )
            conn.execute(
                "INSERT INTO merchant_accounts(tenant_id,provider,mode,credentials_encrypted,"
                "public_id,verified_at,delivery_fee_cents,active) "
                "VALUES(%s,%s,%s,%s,%s,now(),%s,true) "
                "ON CONFLICT(tenant_id,provider) DO UPDATE SET mode=excluded.mode, "
                "credentials_encrypted=excluded.credentials_encrypted, "
                "verified_at=now(),delivery_fee_cents=excluded.delivery_fee_cents,"
                "active=true,updated_at=now()",
                (
                    p.tenant_id,
                    provider,
                    mode,
                    encrypted,
                    secrets.token_urlsafe(24),
                    delivery_fee_cents,
                ),
            )
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="merchant.account.configured",
                target=provider,
                detail={"mode": mode},
            )
        return self.get_account(p)

    def create_order(
        self,
        p: Principal,
        idempotency_key: str,
        customer_name: str,
        customer_phone: str,
        customer_email: str,
        lines: list[tuple[uuid.UUID, int]],
        *,
        method: str = "pickup",
        address: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.guard(p, edit=True)
        phone = re.sub(r"\D", "", customer_phone)
        with self.db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            if (
                p.role != "owner"
                and conn.execute(
                    "SELECT 1 FROM contacts ct JOIN conversations cv "
                    "ON cv.contact_id=ct.id AND cv.tenant_id=ct.tenant_id "
                    "WHERE ct.tenant_id=%s AND cv.personal_contact "
                    "AND (ct.phone=%s OR lower(ct.email)=NULLIF(%s,''))",
                    (p.tenant_id, normalize_phone_br(phone), customer_email.strip().lower()),
                ).fetchone()
            ):
                raise not_found("Pedido não disponível.")
            oid = create_order_in_tx(
                conn,
                tenant=p.tenant_id,
                actor=p.user_id,
                key=idempotency_key,
                name=customer_name,
                phone=phone,
                email=customer_email.strip().lower(),
                items=lines,
                method=method,
                address=address or {},
            )
        return self.order(p, oid)

    def delivery_zones(self, p: Principal) -> list[dict[str, Any]]:
        self.guard(p)
        with self.db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            rows = conn.execute(
                "SELECT id,name,cep_start,cep_end,fee_cents,active "
                "FROM merchant_delivery_zones WHERE tenant_id=%s "
                "ORDER BY cep_start LIMIT 100",
                (p.tenant_id,),
            ).fetchall()
        return [
            {
                "id": str(x["id"]),
                "name": x["name"],
                "start": f"{x['cep_start']:08d}",
                "end": f"{x['cep_end']:08d}",
                "fee_cents": x["fee_cents"],
                "active": x["active"],
            }
            for x in rows
        ]

    def save_delivery_zone(
        self,
        p: Principal,
        name: str,
        first: str,
        last: str,
        cents: int,
        zone_id: uuid.UUID | None = None,
    ) -> dict[str, str]:
        self.guard(p, edit=True)
        with self.db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            result = set_zone(conn, p.tenant_id, name, first, last, cents, zone_id=zone_id)
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="merchant.delivery.zone_saved",
                target=str(result),
            )
        return {"id": str(result)}

    def disable_delivery_zone(self, p: Principal, zone_id: uuid.UUID) -> dict[str, str]:
        self.guard(p, edit=True)
        with self.db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            row = conn.execute(
                "UPDATE merchant_delivery_zones SET active=false "
                "WHERE tenant_id=%s AND id=%s RETURNING id",
                (p.tenant_id, zone_id),
            ).fetchone()
            if not row:
                raise not_found("Área de entrega não encontrada.")
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="merchant.delivery.zone_disabled",
                target=str(zone_id),
            )
        return {"status": "disabled"}

    def order(self, p: Principal, oid: uuid.UUID) -> dict[str, Any]:
        self.guard(p)
        with self.db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            row = conn.execute(
                "SELECT o.*,c.status AS charge_status,c.invoice_url,c.provider,c.mode "
                "FROM merchant_orders o LEFT JOIN merchant_charges c "
                "ON c.order_id=o.id AND c.tenant_id=o.tenant_id "
                "WHERE o.tenant_id=%s AND o.id=%s "
                "AND (%s OR NOT EXISTS (SELECT 1 FROM contacts ct JOIN conversations cv "
                "ON cv.contact_id=ct.id AND cv.tenant_id=ct.tenant_id "
                "WHERE ct.tenant_id=o.tenant_id AND cv.personal_contact AND "
                "((ct.phone IS NOT NULL AND ct.phone<>'' AND "
                "ct.phone IN (o.customer_phone,'55'||o.customer_phone,"
                "regexp_replace(o.customer_phone,'^00',''))) "
                "OR (ct.email IS NOT NULL AND ct.email<>'' AND "
                "lower(ct.email)=lower(o.customer_email)))))",
                (p.tenant_id, oid, p.role == "owner"),
            ).fetchone()
            if row is None:
                raise not_found("Pedido não encontrado.")
            items = conn.execute(
                "SELECT * FROM merchant_order_items WHERE tenant_id=%s AND order_id=%s "
                "ORDER BY product_name",
                (p.tenant_id, oid),
            ).fetchall()
            fulfillment = conn.execute(
                "SELECT method,postal_code,street,street_number,neighborhood,city,"
                "state,complement,reference,confirmed_at FROM merchant_order_fulfillment "
                "WHERE tenant_id=%s AND order_id=%s",
                (p.tenant_id, oid),
            ).fetchone()
        result = _order_data(row, items)
        result["fulfillment"] = dict(fulfillment) if fulfillment is not None else None
        return result

    def orders(self, p: Principal) -> list[dict[str, Any]]:
        self.guard(p)
        with self.db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            ids = conn.execute(
                "SELECT id FROM merchant_orders o WHERE tenant_id=%s "
                "AND (%s OR NOT EXISTS (SELECT 1 FROM contacts ct JOIN conversations cv "
                "ON cv.contact_id=ct.id AND cv.tenant_id=ct.tenant_id "
                "WHERE ct.tenant_id=o.tenant_id AND cv.personal_contact AND "
                "((ct.phone IS NOT NULL AND ct.phone<>'' AND "
                "ct.phone IN (o.customer_phone,'55'||o.customer_phone,"
                "regexp_replace(o.customer_phone,'^00',''))) "
                "OR (ct.email IS NOT NULL AND ct.email<>'' AND "
                "lower(ct.email)=lower(o.customer_email)))))"
                " ORDER BY created_at DESC LIMIT 100",
                (p.tenant_id, p.role == "owner"),
            ).fetchall()
        return [self.order(p, x["id"]) for x in ids]

    def _bind_charge(self, p: Principal, oid: uuid.UUID, data: dict[str, Any]) -> None:
        self._bind_charge_internal(p.tenant_id, p.user_id, oid, data)

    def _bind_charge_internal(
        self, tenant_id: uuid.UUID, actor: uuid.UUID | None, oid: uuid.UUID, data: dict[str, Any]
    ) -> None:
        with self.db.tx(tenant_id=tenant_id, user_id=actor) as conn:
            row = conn.execute(
                "SELECT id,provider,external_reference,amount_cents,provider_payment_id "
                "FROM merchant_charges WHERE tenant_id=%s AND order_id=%s FOR UPDATE",
                (tenant_id, oid),
            ).fetchone()
            if row is None:
                raise not_found("Cobrança reservada não encontrada.")
            try:
                payment_id = verified_provider_charge(
                    row["provider"],
                    data,
                    row["external_reference"],
                    row["amount_cents"],
                    row["provider_payment_id"],
                )
                invoice = (
                    safe_invoice_url(data.get("invoiceUrl"))
                    if row["provider"] == "asaas"
                    else payment_url(row["provider"], data.get("invoiceUrl"))
                )
            except (AppError, ProviderUncertain):
                payment_id = None
                invoice = None
            if payment_id is None or invoice is None:
                conn.execute(
                    "UPDATE merchant_charges SET status='review',updated_at=now() WHERE id=%s",
                    (row["id"],),
                )
                conn.execute(
                    "UPDATE merchant_orders SET status='review',updated_at=now() WHERE id=%s",
                    (oid,),
                )
                audit(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    action="merchant.charge.mismatch",
                    target=str(oid),
                )
                return
            conn.execute(
                "UPDATE merchant_charges SET provider_payment_id=%s,invoice_url=%s,"
                "status=CASE WHEN status IN ('paid','refunded','disputed','review') "
                "THEN status ELSE 'pending' END,updated_at=now() WHERE id=%s",
                (payment_id, invoice, row["id"]),
            )
            conn.execute(
                "UPDATE merchant_orders SET status='awaiting_payment',updated_at=now() "
                "WHERE id=%s AND status='charging'",
                (oid,),
            )
            audit(
                conn,
                tenant_id=tenant_id,
                actor=actor,
                action="merchant.charge.linked",
                target=str(oid),
            )

    def charge(self, p: Principal, oid: uuid.UUID, cpf_cnpj: str) -> dict[str, Any]:
        self.guard(p, edit=True)
        self._charge_for_tenant(
            p.tenant_id, oid, cpf_cnpj, actor=p.user_id, allow_personal=p.role == "owner"
        )
        return self.order(p, oid)

    def _charge_for_tenant(
        self,
        tenant_id: uuid.UUID,
        oid: uuid.UUID,
        cpf_cnpj: str,
        *,
        actor: uuid.UUID | None = None,
        allow_personal: bool = False,
    ) -> None:
        tax_id = _only_tax_id(cpf_cnpj)  # Never stored, never included in audit.
        with self.db.tx(tenant_id=tenant_id, user_id=actor) as conn:
            order = conn.execute(
                "SELECT * FROM merchant_orders o WHERE tenant_id=%s AND id=%s "
                "AND (%s OR NOT EXISTS (SELECT 1 FROM contacts ct JOIN conversations cv "
                "ON cv.contact_id=ct.id AND cv.tenant_id=ct.tenant_id "
                "WHERE ct.tenant_id=o.tenant_id AND cv.personal_contact AND "
                "((ct.phone IS NOT NULL AND ct.phone<>'' AND "
                "ct.phone IN (o.customer_phone,'55'||o.customer_phone,"
                "regexp_replace(o.customer_phone,'^00',''))) "
                "OR (ct.email IS NOT NULL AND ct.email<>'' AND "
                "lower(ct.email)=lower(o.customer_email)))))"
                " FOR UPDATE",
                (tenant_id, oid, allow_personal),
            ).fetchone()
            if order is None:
                raise not_found("Pedido não encontrado.")
            if order["status"] != "pending":
                raise AppError(409, "charge_exists", "Pedido já possui cobrança ou está encerrado.")
            account, config = self._account(conn, tenant_id)
            ref = "av-" + str(oid)
            conn.execute(
                "INSERT INTO merchant_charges(tenant_id,order_id,provider,mode,"
                "external_reference,amount_cents) VALUES(%s,%s,%s,%s,%s,%s)",
                (tenant_id, oid, account["provider"], account["mode"], ref, order["total_cents"]),
            )
            conn.execute(
                "UPDATE merchant_orders SET status='charging',updated_at=now() WHERE id=%s",
                (oid,),
            )
            mode, token = account["mode"], str(config["access_token"])
            gateway = self._client(
                account["provider"],
                webhook_url=self.settings.public_base_url.rstrip("/")
                + "/v1/webhooks/merchant/"
                + account["provider"]
                + "/"
                + account["public_id"],
            )
            name, cents = order["customer_name"], order["total_cents"]
        try:
            customer = gateway.customer(mode, token, name, tax_id, ref)
            data = gateway.create_charge(
                mode,
                token,
                customer,
                ref,
                cents,
                (datetime.now(UTC) + timedelta(days=2)).date().isoformat(),
            )
            self._bind_charge_internal(tenant_id, actor, oid, data)
        except (ProviderRejected, ProviderUncertain):
            with self.db.tx(tenant_id=tenant_id, user_id=actor) as conn:
                conn.execute(
                    "UPDATE merchant_charges SET status='unknown',updated_at=now() "
                    "WHERE tenant_id=%s AND order_id=%s AND status='creating'",
                    (tenant_id, oid),
                )
            raise AppError(
                503,
                "charge_uncertain",
                "Criação não confirmada. Não repita: consulte a conciliação do pedido.",
            ) from None

    def reconcile(self, p: Principal, oid: uuid.UUID) -> dict[str, Any]:
        self.guard(p, edit=True)
        with self.db.tx(tenant_id=p.tenant_id, user_id=p.user_id) as conn:
            charge = conn.execute(
                "SELECT c.* FROM merchant_charges c JOIN merchant_orders o "
                "ON o.tenant_id=c.tenant_id AND o.id=c.order_id "
                "WHERE c.tenant_id=%s AND c.order_id=%s "
                "AND (%s OR NOT EXISTS (SELECT 1 FROM contacts ct JOIN conversations cv "
                "ON cv.contact_id=ct.id AND cv.tenant_id=ct.tenant_id "
                "WHERE ct.tenant_id=o.tenant_id AND cv.personal_contact AND "
                "((ct.phone IS NOT NULL AND ct.phone<>'' AND "
                "ct.phone IN (o.customer_phone,'55'||o.customer_phone,"
                "regexp_replace(o.customer_phone,'^00',''))) "
                "OR (ct.email IS NOT NULL AND ct.email<>'' AND "
                "lower(ct.email)=lower(o.customer_email)))))",
                (p.tenant_id, oid, p.role == "owner"),
            ).fetchone()
            if charge is None:
                raise not_found("Cobrança não encontrada.")
            account, config = self._account(conn, p.tenant_id, charge["provider"])
            if charge["mode"] != account["mode"]:
                raise AppError(409, "provider_mismatch", "Ambiente de cobrança divergente.")
            mode, key = account["mode"], str(config["access_token"])
            gateway = self._client(account["provider"])
        try:
            actual: dict[str, Any] | None
            if charge["provider_payment_id"]:
                actual = gateway.get_charge(mode, key, charge["provider_payment_id"])
            else:
                actual = gateway.find_charge(mode, key, charge["external_reference"])
            if actual is None:
                raise ProviderUncertain("Charge not found: cannot safely retry")
            if not charge["provider_payment_id"]:
                self._bind_charge(p, oid, actual)
            self.apply_status(
                p.tenant_id,
                actual,
                expected_oid=oid,
                actor=p.user_id,
            )
        except (ProviderRejected, ProviderUncertain):
            raise AppError(
                503,
                "reconcile_uncertain",
                "Não foi possível reconciliar. Nenhuma nova cobrança foi criada.",
            ) from None
        return self.order(p, oid)

    def apply_status(
        self,
        tenant_id: uuid.UUID,
        data: dict[str, Any],
        *,
        expected_oid: uuid.UUID | None = None,
        actor: uuid.UUID | None = None,
    ) -> str:
        with self.db.tx(tenant_id=tenant_id, user_id=actor) as conn:
            charge = conn.execute(
                "SELECT * FROM merchant_charges WHERE tenant_id=%s "
                "AND (provider_payment_id=%s OR "
                "(provider_payment_id IS NULL AND external_reference=%s)) FOR UPDATE",
                (tenant_id, data.get("id"), data.get("externalReference")),
            ).fetchone()
            if charge is None:
                return "unknown_charge"
            if expected_oid is not None and charge["order_id"] != expected_oid:
                raise AppError(409, "finance_mismatch", "Cobrança pertence a outro pedido.")
            try:
                verified_payment_id = verified_provider_charge(
                    charge["provider"],
                    data,
                    charge["external_reference"],
                    charge["amount_cents"],
                    charge["provider_payment_id"],
                )
            except (AppError, ProviderUncertain):
                conn.execute(
                    "UPDATE merchant_charges SET status='review',updated_at=now() WHERE id=%s",
                    (charge["id"],),
                )
                conn.execute(
                    "UPDATE merchant_orders SET status='review',updated_at=now() WHERE id=%s",
                    (charge["order_id"],),
                )
                audit(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    action="merchant.charge.mismatch",
                    target=str(charge["order_id"]),
                )
                return "review"
            # A webhook can arrive between POST /payments and _bind_charge().
            # Bind its verified provider ID before applying the financial state;
            # the later bind must not regress an already confirmed payment.
            if charge["provider_payment_id"] is None:
                conn.execute(
                    "UPDATE merchant_charges SET provider_payment_id=%s,updated_at=now() "
                    "WHERE id=%s AND provider_payment_id IS NULL",
                    (verified_payment_id, charge["id"]),
                )
            order = conn.execute(
                "SELECT status FROM merchant_orders WHERE tenant_id=%s AND id=%s FOR UPDATE",
                (tenant_id, charge["order_id"]),
            ).fetchone()
            if order is None:
                return "unknown_order"
            actual = str(data.get("status", ""))
            previous = order["status"]
            if previous in ("refunded", "disputed", "review", "canceled"):
                return "terminal"
            if (
                charge["provider"] == "asaas"
                and actual in PROVIDER_PAID
                and data.get("billingType") == "RECEIVED_IN_CASH"
            ):
                # Manually marked cash receipts are not proof of funds at Asaas.
                target = "review"
            elif actual in PROVIDER_REFUND:
                target = "refunded"
            elif actual in PROVIDER_DISPUTE:
                target = "disputed"
            elif actual in PROVIDER_REVIEW:
                target = "review"
            elif actual in PROVIDER_PAID:
                target = "paid"
            elif actual in PROVIDER_PENDING:
                target = "awaiting_payment" if previous != "paid" else "paid"
            else:
                return "ignored"
            conn.execute(
                "UPDATE merchant_orders SET status=%s,"
                "paid_at=CASE WHEN %s='paid' THEN COALESCE(paid_at,now()) ELSE paid_at END,"
                "settled_at=CASE WHEN %s='paid' AND %s='RECEIVED' "
                "THEN COALESCE(settled_at,now()) "
                "ELSE settled_at END, updated_at=now() WHERE id=%s",
                (target, target, target, actual, charge["order_id"]),
            )
            conn.execute(
                "UPDATE merchant_charges SET status=%s,updated_at=now() WHERE id=%s",
                ("pending" if target == "awaiting_payment" else target, charge["id"]),
            )
            if target == "paid" and previous != "paid":
                _close_recovery_after_paid(conn, tenant_id, charge["order_id"], datetime.now(UTC))
                _notify_paid_for_chat(conn, tenant_id, charge["order_id"])
            if target != previous:
                audit(
                    conn,
                    tenant_id=tenant_id,
                    actor=actor,
                    action="merchant.payment.status",
                    target=str(charge["order_id"]),
                    detail={"from": previous, "to": target, "provider_status": actual},
                )
            return target

    def receive_event(self, public_id: str, provided_token: str, raw_body: bytes) -> str:
        if len(raw_body) > 64_000:
            raise AppError(413, "payload_too_large", "Evento financeiro muito grande.")
        with self.db.tx(system=True) as conn:
            account = conn.execute(
                "SELECT tenant_id,credentials_encrypted FROM merchant_accounts "
                "WHERE public_id=%s AND provider='asaas' AND verified_at IS NOT NULL",
                (public_id,),
            ).fetchone()
        if account is None:
            raise not_found("Webhook financeiro não encontrado.")
        tenant_id = account["tenant_id"]
        secrets_ = self.box.decrypt(
            account["credentials_encrypted"],
            tenant_id=str(tenant_id),
            provider="merchant:asaas",
        )
        expected = str(secrets_.get("webhook_token", ""))
        if not expected or not provided_token or not hmac.compare_digest(expected, provided_token):
            raise AppError(401, "invalid_payment_webhook", "Autenticação do webhook inválida.")
        try:
            data = json.loads(raw_body)
        except ValueError:
            raise bad_request("bad_payment_event", "Evento financeiro inválido.") from None
        if not isinstance(data, dict):
            raise bad_request("bad_payment_event", "Evento financeiro inválido.")
        event_id = data.get("id")
        payment = data.get("payment")
        kind = data.get("event")
        if (
            not isinstance(event_id, str)
            or not 1 <= len(event_id) <= 160
            or not isinstance(payment, dict)
            or not isinstance(payment.get("id"), str)
            or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,90}", payment["id"])
            or not isinstance(kind, str)
            or not kind.startswith("PAYMENT_")
            or len(kind) > 100
        ):
            raise bad_request("bad_payment_event", "Evento financeiro inválido.")
        fingerprint = hashlib.sha256(raw_body).hexdigest()
        with self.db.tx(tenant_id=tenant_id) as conn:
            inserted = conn.execute(
                "INSERT INTO merchant_payment_events(tenant_id,provider,external_event_id,"
                "provider_payment_id,event_type,payload_sha256) "
                "VALUES(%s,'asaas',%s,%s,%s,%s) ON CONFLICT(tenant_id,provider,external_event_id) "
                "DO NOTHING RETURNING id",
                (tenant_id, event_id, payment["id"], kind, fingerprint),
            ).fetchone()
            if inserted is None:
                old = conn.execute(
                    "SELECT payload_sha256 FROM merchant_payment_events "
                    "WHERE tenant_id=%s AND provider='asaas' AND external_event_id=%s",
                    (tenant_id, event_id),
                ).fetchone()
                if old is None or old["payload_sha256"] != fingerprint:
                    raise AppError(
                        409, "webhook_conflict", "Identificador reutilizado com conteúdo diferente."
                    )
        return "accepted" if inserted else "duplicate"
