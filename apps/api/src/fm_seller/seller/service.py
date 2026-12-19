"""Ofertas, ajustes do vendedor IA e caixa de conversas."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from fm_seller import onboarding
from fm_seller.ai import usage
from fm_seller.ai.model import AiContext, OfferView, SimulatedAiModel
from fm_seller.ai.seller import asks_for_human, propose
from fm_seller.channels.manual_attendance import discard_automation, pause_conversation
from fm_seller.channels.outbound import enqueue_text
from fm_seller.channels.reply_policy import (
    connected_whatsapp_provider,
    human_reply_allowed,
    window_open,
)
from fm_seller.db import Database
from fm_seller.errors import AppError, bad_request, forbidden, not_found
from fm_seller.money import format_brl
from fm_seller.recovery.optout import is_opt_out
from fm_seller.recovery.service import mask_phone
from fm_seller.seller import photos
from fm_seller.services import EDIT_ROLES, Principal, audit, tenant_features

FEATURE = "ai.seller"
STATUSES = ("bot", "human", "closed", "personal")
SANDBOX_TURNS = 12
SANDBOX_CHARS = 500

# Motivo de transferência -> (como mostrar, o que o cliente pode fazer). Motivo que não está aqui
# (a IA pode escrever o próprio) vira "outro": o texto livre do modelo nunca é mostrado.
HANDOFF_REASONS: dict[str, tuple[str, str]] = {
    "consulta_desenvolvimento": (
        "Consulta de desenvolvimento solicitada",
        "Leia o histórico e encaminhe à equipe de desenvolvimento para avaliação de viabilidade.",
    ),
    "pediu_atendente": (
        "Cliente pediu uma pessoa",
        "Normal. Responda rápido para não perder a venda.",
    ),
    "sem_ofertas": ("Sem oferta ativa cadastrada", "Cadastre uma oferta ativa com preço e link."),
    "limite_do_plano": ("Limite mensal de respostas da IA", "Veja o uso em Meu plano."),
    "erro_do_modelo": (
        "A IA não conseguiu responder",
        "Costuma ser passageiro; se repetir, fale com o suporte.",
    ),
    "resposta_invalida": (
        "Resposta da IA recusada pelas regras",
        "O sistema barrou preço ou link fora do cadastro. Confira as descrições das ofertas.",
    ),
    "ia_desligada": ("Vendedor IA desligado", "Ligue em Vendedor IA > Ajustes."),
    "ia_indisponivel": ("Modelo de IA indisponível", "Fale com o suporte."),
    "limite_de_respostas": ("Muitas respostas seguidas", "Uma pessoa deve assumir a conversa."),
    "assinatura_inativa": ("Assinatura inativa", "Regularize em Meu plano."),
    "modelo_pediu": ("A IA pediu ajuda de uma pessoa", "Leia a conversa e continue de onde parou."),
    "operador_manual_temporario": ("Atendimento manual temporário", "A IA retorna após o prazo."),
    "contato_pessoal": ("Contato pessoal", "A IA permanece desativada para este contato."),
}
OTHER = ("Outro motivo", "")


def _valid_url(url: str) -> bool:
    parts = urlparse(url)
    return parts.scheme == "https" and bool(parts.hostname) and len(url) <= 500


def person_label(channel: str, phone: str | None, external_id: str | None) -> str:
    """Como mostrar quem é a pessoa: telefone mascarado ou o canal com o final do ID."""
    if channel == "whatsapp":
        return mask_phone(phone)
    name = "Messenger" if channel == "messenger" else "Instagram"
    return f"{name} ••••{external_id[-4:]}" if external_id else name


class SellerService:
    def __init__(self, db: Database, ai_available: bool) -> None:
        self._db = db
        self._ai_available = ai_available

    def _guard(self, p: Principal, *, edit: bool = False) -> None:
        _, _, features = tenant_features(self._db, p)
        if FEATURE not in features:
            raise AppError(403, "plan_required", "Seu plano atual não inclui o vendedor IA.")
        if edit and p.role not in EDIT_ROLES:
            raise forbidden("Só dono e administrador podem alterar isto.")

    def _tx(self, p: Principal) -> Any:
        return self._db.tx(tenant_id=p.tenant_id, user_id=p.user_id)

    # ---- ofertas
    @staticmethod
    def _offer(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(r["id"]),
            "name": r["name"],
            "brand": r.get("brand", ""),
            "category": r.get("category", ""),
            "description": r["description"],
            "price_cents": r["price_cents"],
            "payment_url": r["payment_url"],
            "active": r["active"],
            "photos": r.get("photos", []),
        }

    def offers(self, p: Principal) -> list[dict[str, Any]]:
        self._guard(p)
        with self._tx(p) as conn:
            rows = conn.execute(
                "SELECT id, name, brand, category, description, price_cents, "
                "payment_url, active FROM offers "
                "ORDER BY created_at"
            ).fetchall()
            images = photos.photo_summaries(conn, p.tenant_id)
        return [self._offer({**r, "photos": images.get(r["id"], [])}) for r in rows]

    def upload_offer_photo(self, p: Principal, offer_id: uuid.UUID, raw: bytes) -> dict[str, Any]:
        self._guard(p, edit=True)
        with self._tx(p) as conn:
            photo = photos.create_photo(conn, p.tenant_id, offer_id, raw)
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="offer.photo.added",
                target=str(offer_id),
            )
        return photo

    def get_offer_photo(self, p: Principal, offer_id: uuid.UUID, photo_id: uuid.UUID) -> bytes:
        self._guard(p)
        with self._tx(p) as conn:
            row = conn.execute(
                "SELECT ph.bytes FROM offer_photos ph JOIN offers o "
                "ON o.id=ph.offer_id AND o.tenant_id=ph.tenant_id "
                "WHERE ph.tenant_id=%s AND ph.offer_id=%s AND ph.id=%s",
                (p.tenant_id, offer_id, photo_id),
            ).fetchone()
        if row is None:
            raise not_found("Foto não encontrada.")
        return bytes(row["bytes"])

    def delete_offer_photo(self, p: Principal, offer_id: uuid.UUID, photo_id: uuid.UUID) -> None:
        self._guard(p, edit=True)
        with self._tx(p) as conn:
            removed = conn.execute(
                "DELETE FROM offer_photos WHERE tenant_id=%s AND offer_id=%s AND id=%s "
                "RETURNING id",
                (p.tenant_id, offer_id, photo_id),
            ).fetchone()
            if removed is None:
                raise not_found("Foto não encontrada.")
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="offer.photo.deleted",
                target=str(offer_id),
            )

    def _check_offer(self, name: str, description: str, price_cents: int, url: str) -> None:
        if not 1 <= len(name.strip()) <= 120:
            raise bad_request("invalid_name", "O nome deve ter de 1 a 120 caracteres.")
        if len(description) > 1000:
            raise bad_request("invalid_description", "A descrição passa de 1000 caracteres.")
        if price_cents < 0 or price_cents > 10_000_000_00:
            raise bad_request("invalid_price", "Preço inválido.")
        if not _valid_url(url):
            raise bad_request("invalid_url", "O link de pagamento precisa começar com https://.")

    def create_offer(
        self,
        p: Principal,
        name: str,
        description: str,
        price_cents: int,
        url: str,
        brand: str = "",
        category: str = "",
    ) -> dict[str, Any]:
        self._guard(p, edit=True)
        self._check_offer(name, description, price_cents, url)
        if len(category.strip()) > 80:
            raise bad_request("invalid_category", "Categoria muito longa.")
        if len(brand.strip()) > 120:
            raise bad_request("invalid_brand", "A marca pode ter até 120 caracteres.")
        with self._tx(p) as conn:
            row = conn.execute(
                "INSERT INTO offers (tenant_id, name, brand, category, description, "
                "price_cents, payment_url) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                "RETURNING id,name,brand,category,description,price_cents,payment_url,active",
                (
                    p.tenant_id,
                    name.strip(),
                    brand.strip(),
                    category.strip(),
                    description.strip(),
                    price_cents,
                    url,
                ),
            ).fetchone()
            assert row is not None
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="offer.created",
                target=name[:80],
            )
        return self._offer(row)

    def update_offer(
        self,
        p: Principal,
        offer_id: uuid.UUID,
        name: str,
        description: str,
        price_cents: int,
        url: str,
        active: bool,
        brand: str = "",
        category: str = "",
    ) -> dict[str, Any]:
        self._guard(p, edit=True)
        self._check_offer(name, description, price_cents, url)
        if len(category.strip()) > 80:
            raise bad_request("invalid_category", "Categoria muito longa.")
        if len(brand.strip()) > 120:
            raise bad_request("invalid_brand", "A marca pode ter até 120 caracteres.")
        with self._tx(p) as conn:
            row = conn.execute(
                "UPDATE offers SET name = %s, brand = %s, category = %s, "
                "description = %s, price_cents = %s, payment_url = %s, active = %s, "
                "updated_at = now() WHERE id = %s RETURNING id,name,brand,category,"
                "description,price_cents,payment_url,active",
                (
                    name.strip(),
                    brand.strip(),
                    category.strip(),
                    description.strip(),
                    price_cents,
                    url,
                    active,
                    offer_id,
                ),
            ).fetchone()
            if row is None:
                raise not_found("Oferta não encontrada.")
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="offer.updated",
                target=str(offer_id),
            )
        return self._offer(row)

    def delete_offer(self, p: Principal, offer_id: uuid.UUID) -> None:
        self._guard(p, edit=True)
        with self._tx(p) as conn:
            gone = conn.execute(
                "DELETE FROM offers WHERE id = %s RETURNING id", (offer_id,)
            ).fetchone()
            if gone is None:
                raise not_found("Oferta não encontrada.")
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="offer.deleted",
                target=str(offer_id),
            )

    def import_menu(
        self, p: Principal, entries: list[dict[str, Any]], payment_url: str
    ) -> dict[str, Any]:
        """Publish reviewed records atomically, never a raw model response."""
        from fm_seller.recovery.optout import normalize

        self._guard(p, edit=True)
        if not _valid_url(payment_url):
            raise bad_request(
                "menu_payment_url", "Cadastre um link HTTPS real para pedidos ou pagamento."
            )
        if not 1 <= len(entries) <= 80:
            raise bad_request("menu_items", "Selecione entre 1 e 80 produtos.")
        with self._tx(p) as conn:
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"fmav:menu-import:{p.tenant_id}",),
            )
            current = conn.execute(
                "SELECT name,category FROM offers WHERE tenant_id=%s",
                (p.tenant_id,),
            ).fetchall()
            existing = {(normalize(r["name"]), normalize(r["category"])) for r in current}
            if len(current) + len(entries) > 300:
                raise bad_request("menu_capacity", "Limite de 300 ofertas por loja.")
            added = 0
            duplicates = 0
            for item in entries:
                name = str(item["name"]).strip()
                description = str(item["description"]).strip()
                category = str(item["category"]).strip()
                price = item["price_cents"]
                if not isinstance(price, int) or isinstance(price, bool):
                    raise bad_request("menu_price", "Confirme todos os preços antes de publicar.")
                if len(category) > 80:
                    raise bad_request("menu_category", "Categoria inválida.")
                self._check_offer(name, description, price, payment_url)
                key = (normalize(name), normalize(category))
                if key in existing:
                    duplicates += 1
                    continue
                conn.execute(
                    "INSERT INTO offers(tenant_id,name,brand,category,description,"
                    "price_cents,payment_url,active) VALUES(%s,%s,'',%s,%s,%s,%s,true)",
                    (p.tenant_id, name, category, description, price, payment_url),
                )
                existing.add(key)
                added += 1
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="menu_import.published",
                target=f"{added} produtos",
            )
        return {"created": added, "duplicates": duplicates}

    # ---- base de conhecimento (perguntas e respostas que o cliente cadastra)
    KNOWLEDGE_MAX = 40

    @staticmethod
    def _knowledge(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(r["id"]),
            "question": r["question"],
            "answer": r["answer"],
            "active": r["active"],
        }

    def knowledge(self, p: Principal) -> list[dict[str, Any]]:
        self._guard(p)
        with self._tx(p) as conn:
            rows = conn.execute(
                "SELECT id, question, answer, active FROM knowledge_items ORDER BY created_at"
            ).fetchall()
        return [self._knowledge(r) for r in rows]

    def _check_knowledge(self, question: str, answer: str) -> None:
        if not 3 <= len(question.strip()) <= 200:
            raise bad_request("invalid_question", "A pergunta deve ter de 3 a 200 caracteres.")
        if not 1 <= len(answer.strip()) <= 700:
            raise bad_request("invalid_answer", "A resposta deve ter de 1 a 700 caracteres.")

    def create_knowledge(self, p: Principal, question: str, answer: str) -> dict[str, Any]:
        self._guard(p, edit=True)
        self._check_knowledge(question, answer)
        with self._tx(p) as conn:
            total = conn.execute("SELECT count(*) AS c FROM knowledge_items").fetchone()
            assert total is not None
            if total["c"] >= self.KNOWLEDGE_MAX:
                raise bad_request(
                    "knowledge_limit", f"Limite de {self.KNOWLEDGE_MAX} respostas cadastradas."
                )
            row = conn.execute(
                "INSERT INTO knowledge_items (tenant_id, question, answer) VALUES (%s, %s, %s) "
                "RETURNING id, question, answer, active",
                (p.tenant_id, question.strip(), answer.strip()),
            ).fetchone()
            assert row is not None
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="knowledge.created",
                target=question.strip()[:80],
            )
        return self._knowledge(row)

    def update_knowledge(
        self, p: Principal, item_id: uuid.UUID, question: str, answer: str, active: bool
    ) -> dict[str, Any]:
        self._guard(p, edit=True)
        self._check_knowledge(question, answer)
        with self._tx(p) as conn:
            row = conn.execute(
                "UPDATE knowledge_items SET question = %s, answer = %s, active = %s, "
                "updated_at = now() WHERE id = %s RETURNING id, question, answer, active",
                (question.strip(), answer.strip(), active, item_id),
            ).fetchone()
            if row is None:
                raise not_found("Resposta não encontrada.")
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="knowledge.updated",
                target=str(item_id),
            )
        return self._knowledge(row)

    def delete_knowledge(self, p: Principal, item_id: uuid.UUID) -> None:
        self._guard(p, edit=True)
        with self._tx(p) as conn:
            gone = conn.execute(
                "DELETE FROM knowledge_items WHERE id = %s RETURNING id", (item_id,)
            ).fetchone()
            if gone is None:
                raise not_found("Resposta não encontrada.")
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="knowledge.deleted",
                target=str(item_id),
            )

    # ---- ajustes
    def get_settings(self, p: Principal) -> dict[str, Any]:
        self._guard(p)
        with self._tx(p) as conn:
            row = conn.execute(
                "SELECT ai_enabled, ai_persona, manual_pause_minutes FROM tenant_settings"
            ).fetchone()
            offers = conn.execute("SELECT count(*) AS c FROM offers WHERE active").fetchone()
        assert offers is not None
        return {
            "ai_enabled": bool(row and row["ai_enabled"]),
            "ai_persona": row["ai_persona"] if row else "",
            "manual_pause_minutes": row["manual_pause_minutes"] if row else 15,
            "active_offers": offers["c"],
            "ai_available": self._ai_available,
        }

    def usage(self, p: Principal) -> dict[str, Any]:
        self._guard(p)
        with self._tx(p) as conn:
            row = conn.execute("SELECT timezone FROM tenant_settings").fetchone()
            return usage.summary(conn, p.tenant_id, row["timezone"] if row else "America/Sao_Paulo")

    def put_settings(
        self,
        p: Principal,
        ai_enabled: bool,
        ai_persona: str,
        manual_pause_minutes: int | None = None,
    ) -> dict[str, Any]:
        self._guard(p, edit=True)
        if len(ai_persona) > 600:
            raise bad_request("invalid_persona", "O tom de voz passa de 600 caracteres.")
        with self._tx(p) as conn:
            if ai_enabled:
                row = conn.execute("SELECT ai_enabled FROM tenant_settings").fetchone()
                if not (row and row["ai_enabled"]):
                    onboarding.require_for_ai(conn)
            conn.execute(
                "INSERT INTO tenant_settings (tenant_id, ai_enabled, ai_persona) "
                "VALUES (%s, %s, %s) "
                "ON CONFLICT (tenant_id) DO UPDATE SET ai_enabled = EXCLUDED.ai_enabled, "
                "ai_persona = EXCLUDED.ai_persona, updated_at = now()",
                (p.tenant_id, ai_enabled, ai_persona.strip()),
            )
            if manual_pause_minutes is not None:
                if not 1 <= manual_pause_minutes <= 240:
                    raise bad_request("invalid_manual_pause", "Informe de 1 a 240 minutos.")
                conn.execute(
                    "UPDATE tenant_settings SET manual_pause_minutes=%s WHERE tenant_id=%s",
                    (manual_pause_minutes, p.tenant_id),
                )
            audit(
                conn,
                tenant_id=p.tenant_id,
                actor=p.user_id,
                action="seller.settings",
                detail={"ai_enabled": ai_enabled, "manual_pause_minutes": manual_pause_minutes},
            )
        return self.get_settings(p)

    # ---- testar conversa (nada é gravado nem enviado)
    def sandbox(self, p: Principal, turns: list[tuple[str, str]]) -> dict[str, Any]:
        """Mostra o que o vendedor faria com uma conversa de teste. Só o simulador responde: não
        envia a ninguém, não grava, não conta no limite do plano e não chama modelo pago."""
        self._guard(p)
        if not turns or len(turns) > SANDBOX_TURNS:
            raise bad_request("invalid_turns", f"Mande de 1 a {SANDBOX_TURNS} mensagens.")
        for role, text in turns:
            if role not in ("customer", "assistant") or not 1 <= len(text.strip()) <= SANDBOX_CHARS:
                raise bad_request(
                    "invalid_turns", f"Cada mensagem deve ter de 1 a {SANDBOX_CHARS} caracteres."
                )
        if turns[-1][0] != "customer":
            raise bad_request("invalid_turns", "A última mensagem precisa ser do cliente.")
        last = turns[-1][1]
        with self._tx(p) as conn:
            settings = conn.execute("SELECT ai_enabled, ai_persona FROM tenant_settings").fetchone()
            rows = conn.execute(
                "SELECT id, name, description, price_cents, payment_url FROM offers "
                "WHERE active ORDER BY created_at LIMIT 20"
            ).fetchall()
        outcome, reason, text, offer_name = "reply", None, "", None
        if is_opt_out(last):
            outcome, reason = "silence", "opt_out"
        elif asks_for_human(last):
            outcome, reason = "handoff", "pediu_atendente"
        elif not rows:
            outcome, reason = "handoff", "sem_ofertas"
        else:
            registry = {
                str(o["id"]): (o["name"], format_brl(o["price_cents"]), o["payment_url"])
                for o in rows
            }
            ctx = AiContext(
                persona=(settings or {}).get("ai_persona", ""),
                customer_name="",
                offers=tuple(
                    OfferView(
                        str(o["id"]), o["name"], o["description"], format_brl(o["price_cents"])
                    )
                    for o in rows
                ),
                history=tuple((r, t.strip()) for r, t in turns),
            )
            proposal = propose(SimulatedAiModel(), ctx, registry)
            outcome, reason, text = proposal.kind, proposal.reason, proposal.text
            offer_name = next((n for n, _, link in registry.values() if link in text), None)
        label = HANDOFF_REASONS.get(reason or "", OTHER)[0] if outcome == "handoff" else None
        if outcome == "silence":
            label = "Pediu para não ser contatado: o sistema bloqueia o contato e não responde."
        return {
            "engine": "simulador",
            "outcome": outcome,
            "reason": reason,
            "reason_label": label,
            "text": text,
            "offer": offer_name,
            "ai_enabled": bool(settings and settings["ai_enabled"]),
        }

    # ---- por que as conversas passaram para uma pessoa
    def handoffs(self, p: Principal, days: int) -> dict[str, Any]:
        self._guard(p)
        since = datetime.now(UTC) - timedelta(days=days)
        with self._tx(p) as conn:
            rows = conn.execute(
                "SELECT handoff_reason AS reason, count(*) AS c FROM conversations "
                "WHERE handoff_reason IS NOT NULL AND last_message_at >= %s "
                "AND NOT EXISTS (SELECT 1 FROM conversations private "
                "WHERE private.tenant_id=conversations.tenant_id "
                "AND private.contact_id=conversations.contact_id AND private.personal_contact) "
                "GROUP BY handoff_reason",
                (since,),
            ).fetchall()
        grouped: dict[str, int] = {}
        for r in rows:
            key = r["reason"] if r["reason"] in HANDOFF_REASONS else "outro"
            grouped[key] = grouped.get(key, 0) + int(r["c"])
        items = [
            {
                "reason": key,
                "label": (HANDOFF_REASONS.get(key) or OTHER)[0],
                "tip": (HANDOFF_REASONS.get(key) or OTHER)[1],
                "count": count,
            }
            for key, count in sorted(grouped.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        return {"days": days, "total": sum(grouped.values()), "items": items}

    # ---- caixa de conversas
    def inbox(self, p: Principal, status: str | None, limit: int) -> list[dict[str, Any]]:
        self._guard(p)
        if status is not None and status not in STATUSES:
            raise bad_request("invalid_status", "Status inválido.")
        if status == "personal":
            raise forbidden("Conversas particulares ficam somente no WhatsApp.")
        with self._tx(p) as conn:
            rows = conn.execute(
                "SELECT cv.id, cv.status, cv.handoff_reason, cv.last_inbound_at, "
                "cv.last_message_at, EXISTS (SELECT 1 FROM conversations pv "
                "WHERE pv.tenant_id=cv.tenant_id AND pv.contact_id=cv.contact_id "
                "AND pv.personal_contact) AS personal_contact, cv.manual_pause_until, "
                "cv.channel, ct.name, ct.phone, cc.external_id, "
                "(SELECT body FROM messages m WHERE m.conversation_id = cv.id "
                "AND NOT m.staff_alert AND NOT (m.direction='in' AND m.author='system') "
                "ORDER BY m.created_at DESC LIMIT 1) AS preview "
                "FROM conversations cv JOIN contacts ct ON ct.id = cv.contact_id "
                "LEFT JOIN contact_channels cc ON cc.contact_id = ct.id "
                "AND cc.channel = cv.channel "
                "WHERE (%s::text IS NULL OR cv.status = %s) "
                "AND NOT EXISTS (SELECT 1 FROM conversations private "
                "WHERE private.tenant_id=cv.tenant_id AND private.contact_id=cv.contact_id "
                "AND private.personal_contact) "
                "AND NOT EXISTS (SELECT 1 FROM staff_handoff_settings sh "
                "WHERE sh.tenant_id=cv.tenant_id AND sh.conversation_id=cv.id) "
                "AND (EXISTS (SELECT 1 FROM messages m WHERE m.tenant_id=cv.tenant_id "
                "AND m.conversation_id=cv.id AND m.direction='in' AND m.author='customer') "
                "OR NOT EXISTS (SELECT 1 FROM messages m WHERE m.tenant_id=cv.tenant_id "
                "AND m.conversation_id=cv.id AND m.direction='in' AND m.author='system' "
                "AND m.body='')) "
                "ORDER BY (cv.status = 'human') DESC, cv.last_message_at DESC LIMIT %s",
                (status, status, max(1, min(limit, 100))),
            ).fetchall()
            provider = connected_whatsapp_provider(conn, p.tenant_id)
        now = datetime.now(UTC)
        return [
            {
                "id": str(r["id"]),
                "status": r["status"],
                "handoff_reason": r["handoff_reason"],
                "personal_contact": r["personal_contact"],
                "manual_pause_until": r["manual_pause_until"],
                "channel": r["channel"],
                "name": r["name"],
                "phone": person_label(r["channel"], r["phone"], r["external_id"]),
                "preview": (r["preview"] or "")[:160],
                "last_message_at": r["last_message_at"],
                "window_open": window_open(r["last_inbound_at"], now),
                "reply_allowed": human_reply_allowed(
                    r["channel"], r["last_inbound_at"], provider, now
                ),
            }
            for r in rows
        ]

    def messages(self, p: Principal, conv_id: uuid.UUID) -> dict[str, Any]:
        self._guard(p)
        with self._tx(p) as conn:
            conv = conn.execute(
                "SELECT cv.status, cv.channel, cv.last_inbound_at, "
                "EXISTS (SELECT 1 FROM conversations pv WHERE pv.tenant_id=cv.tenant_id "
                "AND pv.contact_id=cv.contact_id AND pv.personal_contact) AS personal_contact, "
                "cv.manual_pause_until, ct.name, ct.phone, "
                "cc.external_id FROM conversations cv "
                "JOIN contacts ct ON ct.id = cv.contact_id "
                "LEFT JOIN contact_channels cc ON cc.contact_id = ct.id "
                "AND cc.channel = cv.channel WHERE cv.id = %s "
                "AND NOT EXISTS (SELECT 1 FROM conversations private "
                "WHERE private.tenant_id=cv.tenant_id AND private.contact_id=cv.contact_id "
                "AND private.personal_contact) "
                "AND NOT EXISTS (SELECT 1 FROM staff_handoff_settings sh "
                "WHERE sh.tenant_id=cv.tenant_id AND sh.conversation_id=cv.id) FOR SHARE OF cv",
                (conv_id,),
            ).fetchone()
            if conv is None:
                raise not_found("Conversa não encontrada.")
            provider = (
                connected_whatsapp_provider(conn, p.tenant_id)
                if conv["channel"] == "whatsapp"
                else None
            )
            settings = conn.execute(
                "SELECT ai_enabled FROM tenant_settings WHERE tenant_id=%s",
                (p.tenant_id,),
            ).fetchone()
            suppressed = bool(
                conv["channel"] == "whatsapp"
                and conv["phone"]
                and conn.execute(
                    "SELECT 1 FROM suppressions WHERE tenant_id=%s AND identity=%s",
                    (p.tenant_id, conv["phone"]),
                ).fetchone()
            )
            rows = conn.execute(
                "SELECT id, direction, author, body, status, error, created_at FROM messages "
                "WHERE conversation_id = %s AND NOT staff_alert "
                "AND NOT (direction='in' AND author='system' AND body='') "
                "ORDER BY created_at DESC LIMIT 100",
                (conv_id,),
            ).fetchall()
        now = datetime.now(UTC)
        return {
            "status": conv["status"],
            "personal_contact": conv["personal_contact"],
            "manual_pause_until": conv["manual_pause_until"],
            "channel": conv["channel"],
            "name": conv["name"],
            "phone": person_label(conv["channel"], conv["phone"], conv["external_id"]),
            "window_open": window_open(conv["last_inbound_at"], now),
            "reply_allowed": not suppressed
            and human_reply_allowed(conv["channel"], conv["last_inbound_at"], provider, now),
            "evolution_manual_reply": (
                not suppressed
                and conv["channel"] == "whatsapp"
                and provider == "evolution"
                and conv["last_inbound_at"] is not None
                and not window_open(conv["last_inbound_at"], now)
            ),
            "ai_enabled": bool(settings and settings["ai_enabled"]),
            "messages": [
                {
                    "id": str(r["id"]),
                    "direction": r["direction"],
                    "author": r["author"],
                    "body": r["body"],
                    "status": r["status"],
                    "error": r["error"],
                    "created_at": r["created_at"],
                }
                for r in reversed(rows)
            ],
        }

    def reply(self, p: Principal, conv_id: uuid.UUID, body: str) -> dict[str, str]:
        self._guard(p)
        body = body.strip()
        if not 1 <= len(body) <= 1000:
            raise bad_request("invalid_body", "A mensagem deve ter de 1 a 1000 caracteres.")
        with self._tx(p) as conn:
            conv = conn.execute(
                "SELECT channel, last_inbound_at FROM conversations cv WHERE id = %s "
                "AND NOT EXISTS (SELECT 1 FROM conversations private "
                "WHERE private.tenant_id=cv.tenant_id AND private.contact_id=cv.contact_id "
                "AND private.personal_contact) "
                "AND NOT EXISTS (SELECT 1 FROM staff_handoff_settings sh "
                "WHERE sh.tenant_id=cv.tenant_id AND sh.conversation_id=cv.id) FOR UPDATE",
                (conv_id,),
            ).fetchone()
            if conv is None:
                raise not_found("Conversa não encontrada.")
            provider = (
                connected_whatsapp_provider(conn, p.tenant_id)
                if conv["channel"] == "whatsapp"
                else None
            )
            if not human_reply_allowed(
                conv["channel"], conv["last_inbound_at"], provider, datetime.now(UTC)
            ):
                if conv["channel"] != "whatsapp":
                    message = "A Meta não permite resposta livre fora da janela de 24 horas."
                elif provider == "whatsapp_cloud":
                    message = "WhatsApp Cloud: após 24 horas, só é possível usar template aprovado."
                else:
                    message = (
                        "Passaram mais de 24 horas. Para resposta manual pela Evolution, "
                        "verifique a conexão e se o contato já iniciou a conversa."
                    )
                raise bad_request("window_closed", message)
            if conv["channel"] == "whatsapp":
                blocked = conn.execute(
                    "SELECT 1 FROM suppressions s JOIN conversations cv "
                    "ON cv.tenant_id=s.tenant_id JOIN contacts ct "
                    "ON ct.id=cv.contact_id AND ct.tenant_id=cv.tenant_id "
                    "WHERE cv.id=%s AND s.tenant_id=%s AND s.identity=ct.phone",
                    (conv_id, p.tenant_id),
                ).fetchone()
                if blocked:
                    raise forbidden("Contato optou por não receber mensagens.")
            enqueue_text(conn, p.tenant_id, conv_id, "human", body)
            if provider == "evolution":
                pause_conversation(conn, p.tenant_id, conv_id)
            conn.execute(
                "UPDATE conversations SET status = 'human', last_message_at = now() WHERE id = %s",
                (conv_id,),
            )
        return {"status": "queued"}

    def set_status(self, p: Principal, conv_id: uuid.UUID, status: str) -> dict[str, str]:
        self._guard(p)
        if status not in STATUSES:
            raise bad_request("invalid_status", "Status inválido.")
        if status == "personal":
            self._guard(p, edit=True)
        with self._tx(p) as conn:
            before = conn.execute(
                "SELECT status, personal_contact, manual_pause_until, channel "
                "FROM conversations cv "
                "WHERE id = %s AND NOT EXISTS (SELECT 1 FROM conversations private "
                "WHERE private.tenant_id=cv.tenant_id AND private.contact_id=cv.contact_id "
                "AND private.personal_contact) FOR UPDATE",
                (conv_id,),
            ).fetchone()
            if before is None:
                raise not_found("Conversa não encontrada.")
            if status == "personal":
                if before["channel"] != "whatsapp":
                    raise bad_request("invalid_status", "Contato pessoal exige WhatsApp.")
                conn.execute(
                    "UPDATE conversations SET personal_contact=true, status='human', "
                    "manual_pause_until=NULL, handoff_reason='contato_pessoal' WHERE id=%s",
                    (conv_id,),
                )
                related = conn.execute(
                    "SELECT id FROM conversations WHERE tenant_id=%s AND contact_id="
                    "(SELECT contact_id FROM conversations WHERE id=%s) ORDER BY id",
                    (p.tenant_id, conv_id),
                ).fetchall()
                for row in related:
                    discard_automation(conn, p.tenant_id, row["id"])
                audit(
                    conn,
                    tenant_id=p.tenant_id,
                    actor=p.user_id,
                    action="conversation.personal",
                    target=str(conv_id),
                )
                return {"status": "human"}
            fresh_evolution_resume = (
                status == "bot"
                and before["status"] == "human"
                and before["channel"] == "whatsapp"
                and connected_whatsapp_provider(conn, p.tenant_id) == "evolution"
            )
            if status == "bot" and (
                fresh_evolution_resume
                or before["personal_contact"]
                or before["manual_pause_until"] is not None
            ):
                if conn.execute(
                    "SELECT 1 FROM messages WHERE tenant_id=%s AND conversation_id=%s "
                    "AND author='human' AND direction='out' "
                    "AND status IN ('queued','sending','uncertain')",
                    (p.tenant_id, conv_id),
                ).fetchone():
                    raise AppError(409, "human_send_pending", "Confirme o envio manual primeiro.")
                # Explicit return to automation starts a fresh turn. Preserve history,
                # but do not replay messages received during the previous human period.
                discard_automation(conn, p.tenant_id, conv_id)
            if status == "bot" and before["status"] != "bot":
                enabled = conn.execute(
                    "SELECT ai_enabled FROM tenant_settings WHERE tenant_id=%s",
                    (p.tenant_id,),
                ).fetchone()
                if not enabled or not enabled["ai_enabled"]:
                    raise AppError(
                        409,
                        "seller_ai_disabled",
                        "Ative o Vendedor IA nos Ajustes antes de devolver esta conversa.",
                    )
            conn.execute(
                "UPDATE conversations SET status = %s, manual_pause_until=NULL, "
                "personal_contact=CASE WHEN %s='bot' THEN false ELSE personal_contact END, "
                "handoff_reason=CASE WHEN %s='bot' OR "
                "handoff_reason='operador_manual_temporario' THEN NULL ELSE handoff_reason END "
                "WHERE id = %s",
                (status, status, status, conv_id),
            )
            if status == "bot" and before["status"] != "bot":
                # Handoff may have queued a bot notice while status was human.
                # Never release stale bot messages when the operator resumes automation.
                conn.execute(
                    "UPDATE messages SET status = 'failed', error = 'cancelado_na_retomada' "
                    "WHERE tenant_id = %s AND conversation_id = %s AND direction = 'out' "
                    "AND author = 'bot' AND status = 'queued'",
                    (p.tenant_id, conv_id),
                )
        return {"status": status}
