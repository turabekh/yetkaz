from datetime import datetime
from typing import Any

from sqlalchemy import String, any_, cast, func, literal_column, select, text, update
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import aliased

from app.core.accounts.entities import Role
from app.core.voice.entities import VoiceStatus
from app.core.voice.operator import OperatorContact, QueueRow, queue_version
from app.infra.db.models import OrderRow, UserRow, VoiceRequestRow
from app.infra.db.repos.voice import to_request


class SqlOperatorRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def lock(self, store_id: str, request_id: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"voice_request:{store_id}:{request_id}"},
        )

    def rows(self, store_id: str) -> Any:
        customer = aliased(UserRow)
        operator = aliased(UserRow)
        orders = (
            select(func.count())
            .select_from(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.customer_id == customer.id)
            .scalar_subquery()
        )
        return (
            select(
                VoiceRequestRow,
                customer.full_name,
                customer.phone,
                customer.telegram_id,
                orders,
                operator.full_name,
                operator.username,
            )
            .join(customer, customer.id == VoiceRequestRow.user_id)
            .outerjoin(operator, operator.id == VoiceRequestRow.operator_id)
            .where(VoiceRequestRow.store_id == store_id)
            .execution_options(populate_existing=True)
        )

    def to_row(self, values: Any) -> QueueRow:
        row, name, phone, telegram_id, orders, op_name, op_username = values
        return QueueRow(
            request=to_request(row),
            customer_name=name,
            customer_phone=phone,
            customer_telegram_id=telegram_id,
            previous_orders=int(orders or 0),
            claimed_at=row.claimed_at,
            operator_name=op_name or op_username if row.operator_id else None,
        )

    async def queue(self, store_id: str) -> list[QueueRow]:
        result = await self.session.execute(
            self.rows(store_id)
            .where(VoiceRequestRow.status == VoiceStatus.NEEDS_OPERATOR.value)
            .order_by(VoiceRequestRow.created_at, VoiceRequestRow.id)
        )
        return [self.to_row(values) for values in result.all()]

    async def row(self, store_id: str, request_id: str) -> QueueRow | None:
        result = await self.session.execute(
            self.rows(store_id).where(VoiceRequestRow.id == request_id)
        )
        values = result.first()
        return self.to_row(values) if values else None

    async def set_claim(
        self, store_id: str, request_id: str, operator_id: str | None, at: datetime | None
    ) -> None:
        await self.session.execute(
            update(VoiceRequestRow)
            .where(VoiceRequestRow.store_id == store_id, VoiceRequestRow.id == request_id)
            .values(operator_id=operator_id, claimed_at=at, updated_at=VoiceRequestRow.updated_at)
        )

    async def set_parsed(
        self, store_id: str, request_id: str, parsed: dict[str, Any], now: datetime | None
    ) -> None:
        values: dict[str, Any] = {
            "parsed": parsed,
            "updated_at": VoiceRequestRow.updated_at if now is None else now,
        }
        await self.session.execute(
            update(VoiceRequestRow)
            .where(VoiceRequestRow.store_id == store_id, VoiceRequestRow.id == request_id)
            .values(**values)
        )

    async def operators(self, store_id: str) -> list[OperatorContact]:
        rows = await self.session.execute(
            select(UserRow.telegram_id, UserRow.locale)
            .where(
                UserRow.store_id == store_id,
                UserRow.active.is_(True),
                UserRow.telegram_id.is_not(None),
                Role.OPERATOR.value == any_(UserRow.roles),
            )
            .order_by(UserRow.id)
        )
        return [OperatorContact(int(tid), locale) for tid, locale in rows.all()]

    # AI-CONTEXT: claim and draft writes keep updated_at so the queue version ignores them.
    async def version(self, store_id: str) -> tuple[str, int]:
        result = await self.session.execute(
            select(
                func.count(),
                func.max(VoiceRequestRow.updated_at),
                func.coalesce(
                    func.string_agg(
                        func.coalesce(cast(VoiceRequestRow.operator_id, String), ""),
                        aggregate_order_by(literal_column("','"), VoiceRequestRow.id),
                    ),
                    "",
                ),
            ).where(
                VoiceRequestRow.store_id == store_id,
                VoiceRequestRow.status == VoiceStatus.NEEDS_OPERATOR.value,
            )
        )
        count, latest, operators = result.one()
        return queue_version(int(count), latest, operators), int(count)

    async def customer_locale(self, store_id: str, user_id: str) -> str | None:
        return await self.session.scalar(
            select(UserRow.locale).where(UserRow.store_id == store_id, UserRow.id == user_id)
        )
