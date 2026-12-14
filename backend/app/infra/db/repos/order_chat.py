from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.core.orders.chat import ChatMessage, ChatOrder, OrderChatRepo, UnreadOrder
from app.infra.db.models import OrderMessageRow

ORDER_SQL = text(
    "SELECT o.id, o.number, o.customer_id, o.status,"
    " coalesce((SELECT max(e.created_at) FROM order_events e"
    " WHERE e.order_id = o.id AND e.to_status = o.status), o.cancelled_at, o.updated_at)"
    " AS status_changed_at"
    " FROM orders o WHERE o.store_id = :store_id AND o.id = :order_id"
)

ACTIVE_DELIVERY = (
    " EXISTS (SELECT 1 FROM deliveries d WHERE d.store_id = :store_id AND d.order_id = {order}"
    " AND d.courier_id = :courier_id AND d.status IN ('assigned', 'picked_up'))"
)

COURIER_HAS_SQL = text("SELECT" + ACTIVE_DELIVERY.format(order=":order_id"))

CUSTOMER_UNREAD_SQL = text(
    "SELECT m.order_id, count(*) AS unread FROM order_messages m"
    " JOIN orders o ON o.id = m.order_id"
    " WHERE m.store_id = :store_id AND o.customer_id = :customer_id"
    " AND m.order_id = ANY(CAST(:order_ids AS uuid[]))"
    " AND m.sender = 'store' AND m.read_at IS NULL GROUP BY m.order_id"
)

UNREAD_WHERE = " WHERE m.store_id = :store_id AND m.sender = 'customer' AND m.read_at IS NULL"
COURIER_ONLY = " AND" + ACTIVE_DELIVERY.format(order="m.order_id")


def staff_total_sql(courier: bool) -> Any:
    return text(
        "SELECT count(*) FROM order_messages m" + UNREAD_WHERE + (COURIER_ONLY if courier else "")
    )


def staff_orders_sql(courier: bool) -> Any:
    return text(
        "SELECT o.id AS order_id, o.number AS order_number,"
        " coalesce(u.full_name, u.phone) AS customer_name,"
        " count(*) AS unread, max(m.created_at) AS last_at,"
        " (SELECT l.body FROM order_messages l WHERE l.order_id = o.id AND l.sender = 'customer'"
        " ORDER BY l.created_at DESC, l.id DESC LIMIT 1) AS last_text"
        " FROM order_messages m JOIN orders o ON o.id = m.order_id"
        " JOIN users u ON u.id = o.customer_id"
        + UNREAD_WHERE
        + (COURIER_ONLY if courier else "")
        + " GROUP BY o.id, o.number, u.full_name, u.phone"
        " ORDER BY last_at DESC, o.number DESC LIMIT :limit"
    )


def message(row: OrderMessageRow) -> ChatMessage:
    return ChatMessage(
        id=str(row.id),
        store_id=str(row.store_id),
        order_id=str(row.order_id),
        sender=row.sender,
        sender_user_id=str(row.sender_user_id),
        kind=row.kind,
        body=row.body,
        audio_key=row.audio_key,
        audio_mime=row.audio_mime,
        audio_duration_ms=row.audio_duration_ms,
        client_id=row.client_id,
        created_at=row.created_at,
        read_at=row.read_at,
    )


class SqlOrderChatRepo(OrderChatRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def order(self, store_id: str, order_id: str) -> ChatOrder | None:
        result = await self.session.execute(ORDER_SQL, {"store_id": store_id, "order_id": order_id})
        row = result.first()
        if row is None:
            return None
        return ChatOrder(
            str(row.id), int(row.number), str(row.customer_id), row.status, row.status_changed_at
        )

    async def courier_has(self, store_id: str, order_id: str, courier_id: str) -> bool:
        found = await self.session.scalar(
            COURIER_HAS_SQL, {"store_id": store_id, "order_id": order_id, "courier_id": courier_id}
        )
        return bool(found)

    async def messages(self, store_id: str, order_id: str) -> list[ChatMessage]:
        result = await self.session.scalars(
            select(OrderMessageRow)
            .where(OrderMessageRow.store_id == store_id, OrderMessageRow.order_id == order_id)
            .order_by(OrderMessageRow.created_at, OrderMessageRow.id)
            .execution_options(populate_existing=True)
        )
        return [message(row) for row in result.all()]

    async def mark_read(self, store_id: str, order_id: str, sender: str, at: datetime) -> None:
        await self.session.execute(
            update(OrderMessageRow)
            .where(
                OrderMessageRow.store_id == store_id,
                OrderMessageRow.order_id == order_id,
                OrderMessageRow.sender == sender,
                OrderMessageRow.read_at.is_(None),
            )
            .values(read_at=at)
            .execution_options(synchronize_session=False)
        )

    async def get(self, store_id: str, order_id: str, message_id: str) -> ChatMessage | None:
        row = await self.session.scalar(
            select(OrderMessageRow)
            .where(
                OrderMessageRow.store_id == store_id,
                OrderMessageRow.order_id == order_id,
                OrderMessageRow.id == message_id,
            )
            .execution_options(populate_existing=True)
        )
        return message(row) if row is not None else None

    async def find(self, order_id: str, sender_user_id: str, client_id: str) -> ChatMessage | None:
        row = await self.session.scalar(
            select(OrderMessageRow)
            .where(
                OrderMessageRow.order_id == order_id,
                OrderMessageRow.sender_user_id == sender_user_id,
                OrderMessageRow.client_id == client_id,
            )
            .execution_options(populate_existing=True)
        )
        return message(row) if row is not None else None

    async def count_since(self, order_id: str, sender_user_id: str, since: datetime) -> int:
        found = await self.session.scalar(
            select(func.count())
            .select_from(OrderMessageRow)
            .where(
                OrderMessageRow.order_id == order_id,
                OrderMessageRow.sender_user_id == sender_user_id,
                OrderMessageRow.created_at > since,
            )
        )
        return int(found or 0)

    async def add(self, message: ChatMessage) -> ChatMessage:
        await self.session.execute(
            insert(OrderMessageRow)
            .values(
                id=message.id,
                store_id=message.store_id,
                order_id=message.order_id,
                sender=message.sender,
                sender_user_id=message.sender_user_id,
                kind=message.kind,
                body=message.body,
                audio_key=message.audio_key,
                audio_mime=message.audio_mime,
                audio_duration_ms=message.audio_duration_ms,
                client_id=message.client_id,
                created_at=message.created_at,
            )
            .on_conflict_do_nothing(index_elements=["order_id", "sender_user_id", "client_id"])
        )
        stored = await self.find(message.order_id, message.sender_user_id, message.client_id)
        return stored or message

    async def customer_unread(
        self, store_id: str, customer_id: str, order_ids: list[str]
    ) -> dict[str, int]:
        result = await self.session.execute(
            CUSTOMER_UNREAD_SQL,
            {"store_id": store_id, "customer_id": customer_id, "order_ids": order_ids},
        )
        return {str(row.order_id): int(row.unread) for row in result.all()}

    async def staff_unread_total(self, store_id: str, courier_id: str | None) -> int:
        params = {"store_id": store_id}
        if courier_id is not None:
            params["courier_id"] = courier_id
        found = await self.session.scalar(staff_total_sql(courier_id is not None), params)
        return int(found or 0)

    async def staff_unread_orders(
        self, store_id: str, courier_id: str | None, limit: int
    ) -> list[UnreadOrder]:
        params: dict[str, Any] = {"store_id": store_id, "limit": limit}
        if courier_id is not None:
            params["courier_id"] = courier_id
        result = await self.session.execute(staff_orders_sql(courier_id is not None), params)
        return [
            UnreadOrder(
                str(row.order_id),
                int(row.order_number),
                row.customer_name,
                int(row.unread),
                row.last_text,
                row.last_at,
            )
            for row in result.all()
        ]
