from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.notifications.service import (
    Notification,
    NotificationRepo,
    NotificationStatus,
    NotifyTarget,
)
from app.infra.db.models import NotificationRow, OrderEventRow, OrderRow, UserRow


def to_notification(row: NotificationRow) -> Notification:
    return Notification(
        id=row.id,
        store_id=row.store_id,
        order_event_id=row.order_event_id,
        user_id=row.user_id,
        channel=row.channel,
        template_key=row.template_key,
        text=row.text,
        status=NotificationStatus(row.status),
        error=row.error,
        created_at=row.created_at,
        sent_at=row.sent_at,
    )


class SqlNotificationRepo(NotificationRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def target(self, store_id: str, event_id: str) -> NotifyTarget | None:
        row = (
            await self.session.execute(
                select(OrderEventRow, OrderRow, UserRow)
                .join(OrderRow, OrderRow.id == OrderEventRow.order_id)
                .join(UserRow, UserRow.id == OrderRow.customer_id)
                .where(OrderEventRow.store_id == store_id, OrderEventRow.id == event_id)
            )
        ).first()
        if row is None:
            return None
        event, order, user = row
        return NotifyTarget(
            event_id=event.id,
            event=event.event,
            order_id=order.id,
            order_number=order.number,
            order_total=order.total,
            to_status=event.to_status,
            note=event.note,
            customer_id=user.id,
            telegram_id=user.telegram_id,
            locale=user.locale,
        )

    async def for_event(self, store_id: str, event_id: str) -> Notification | None:
        row = await self.session.scalar(
            select(NotificationRow)
            .where(NotificationRow.store_id == store_id, NotificationRow.order_event_id == event_id)
            .execution_options(populate_existing=True)
        )
        return to_notification(row) if row else None

    async def save(self, notification: Notification) -> None:
        values = {
            "id": notification.id,
            "store_id": notification.store_id,
            "order_event_id": notification.order_event_id,
            "user_id": notification.user_id,
            "channel": notification.channel,
            "template_key": notification.template_key,
            "text": notification.text,
            "status": notification.status.value,
            "error": notification.error,
            "created_at": notification.created_at,
            "sent_at": notification.sent_at,
        }
        statement = insert(NotificationRow).values(**values)
        updated = {k: v for k, v in values.items() if k not in ("id", "store_id", "created_at")}
        await self.session.execute(
            statement.on_conflict_do_update(index_elements=["order_event_id"], set_=updated)
        )

    async def for_order(self, store_id: str, order_id: str) -> list[Notification]:
        rows = await self.session.scalars(
            select(NotificationRow)
            .join(OrderEventRow, OrderEventRow.id == NotificationRow.order_event_id)
            .where(NotificationRow.store_id == store_id, OrderEventRow.order_id == order_id)
            .order_by(NotificationRow.created_at)
        )
        return [to_notification(r) for r in rows]
