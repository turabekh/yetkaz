from datetime import datetime
from typing import Any

from sqlalchemy import and_, or_, select

from app.core.notifications.chat_alerts import CUSTOMER, ChatAlertMessage
from app.core.notifications.staff_alerts import StaffRecipient
from app.infra.db.models import DeliveryRow, OrderMessageRow, OrderRow, UserRow
from app.infra.db.repos.staff_alerts import SqlStaffAlertRepo

ACTIVE_DELIVERY = ("assigned", "picked_up")


class SqlChatAlertRepo(SqlStaffAlertRepo):
    def __init__(self, session: Any) -> None:
        super().__init__(session)

    async def message(self, store_id: str, message_id: str) -> ChatAlertMessage | None:
        row = (
            await self.session.execute(
                select(
                    OrderMessageRow.id,
                    OrderMessageRow.order_id,
                    OrderRow.number,
                    OrderMessageRow.sender,
                    OrderMessageRow.kind,
                    OrderMessageRow.body,
                    OrderMessageRow.created_at,
                    OrderMessageRow.read_at,
                )
                .join(OrderRow, OrderRow.id == OrderMessageRow.order_id)
                .where(OrderMessageRow.store_id == store_id, OrderMessageRow.id == message_id)
            )
        ).first()
        if row is None:
            return None
        return ChatAlertMessage(
            str(row.id),
            str(row.order_id),
            int(row.number),
            row.sender,
            row.kind,
            row.body,
            row.created_at,
            row.read_at,
        )

    async def unread_customer_message_between(
        self, store_id: str, order_id: str, since: datetime, before: ChatAlertMessage
    ) -> bool:
        found = await self.session.scalar(
            select(OrderMessageRow.id)
            .where(
                OrderMessageRow.store_id == store_id,
                OrderMessageRow.order_id == order_id,
                OrderMessageRow.sender == CUSTOMER,
                OrderMessageRow.read_at.is_(None),
                OrderMessageRow.created_at > since,
                or_(
                    OrderMessageRow.created_at < before.created_at,
                    and_(
                        OrderMessageRow.created_at == before.created_at,
                        OrderMessageRow.id < before.id,
                    ),
                ),
            )
            .limit(1)
        )
        return found is not None

    async def couriers(self, store_id: str, order_id: str) -> list[StaffRecipient]:
        rows = await self.session.execute(
            select(UserRow.id, UserRow.telegram_id, UserRow.locale)
            .join(DeliveryRow, DeliveryRow.courier_id == UserRow.id)
            .where(
                DeliveryRow.store_id == store_id,
                DeliveryRow.order_id == order_id,
                DeliveryRow.status.in_(ACTIVE_DELIVERY),
                UserRow.store_id == store_id,
                UserRow.active.is_(True),
                UserRow.telegram_id.is_not(None),
            )
            .order_by(UserRow.id)
        )
        return [StaffRecipient(str(uid), int(tid), locale) for uid, tid, locale in rows.all()]

    async def customer(self, store_id: str, order_id: str) -> StaffRecipient | None:
        row = (
            await self.session.execute(
                select(UserRow.id, UserRow.telegram_id, UserRow.locale)
                .join(OrderRow, OrderRow.customer_id == UserRow.id)
                .where(
                    OrderRow.store_id == store_id,
                    OrderRow.id == order_id,
                    UserRow.telegram_id.is_not(None),
                )
            )
        ).first()
        if row is None:
            return None
        return StaffRecipient(str(row.id), int(row.telegram_id), row.locale)
