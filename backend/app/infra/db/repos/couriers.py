from datetime import datetime
from typing import Any

from sqlalchemy import case, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError

from app.core.delivery.courier_card import CardMessage, CourierCardRepo, CourierChat
from app.core.delivery.couriers import ACTIVE, Courier, Delivery, DeliveryRepo
from app.core.delivery.dispatch import STUCK, Candidate, DispatchRepo
from app.core.delivery.errors import DeliveryAlreadyAssigned
from app.core.delivery.tracking import TrackingRepo, TrackingTarget
from app.infra.db.models import DeliveryRow, DeliveryZoneRow, OrderRow, UserRow

FIELDS = (
    "id",
    "store_id",
    "order_id",
    "courier_id",
    "status",
    "assigned_at",
    "assigned_by",
    "provider",
    "picked_up_at",
    "delivered_at",
    "failed_at",
    "problem_reason",
    "problem_note",
    "cash_expected",
    "cash_collected",
    "tracking_url",
    "external_id",
    "fee",
    "booking",
    "external_status",
    "external_version",
    "auto",
    "courier_name",
    "courier_phone",
    "link_token",
    "link_expires_at",
)
ACTIVE_ORDER_INDEX = "uq_deliveries_active_order"


def to_delivery(row: DeliveryRow) -> Delivery:
    return Delivery(**{name: getattr(row, name) for name in FIELDS})


class SqlDeliveryRepo(DeliveryRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def lock_order(self, store_id: str, order_id: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"delivery:{store_id}:{order_id}"},
        )

    def courier_query(self, store_id: str) -> Any:
        active = (
            select(func.count())
            .where(
                DeliveryRow.store_id == store_id,
                DeliveryRow.courier_id == UserRow.id,
                DeliveryRow.status.in_(ACTIVE),
            )
            .correlate(UserRow)
            .scalar_subquery()
        )
        return select(UserRow, active).where(
            UserRow.store_id == store_id,
            UserRow.active.is_(True),
            UserRow.roles.contains(["courier"]),
        )

    def courier_of(self, user: UserRow, active: int) -> Courier:
        return Courier(
            user.id,
            user.full_name or user.username,
            user.telegram_id is not None,
            int(active),
            bool(user.courier_on_shift),
        )

    async def set_on_shift(self, store_id: str, user_id: str, on_shift: bool) -> None:
        await self.session.execute(
            update(UserRow)
            .where(UserRow.store_id == store_id, UserRow.id == user_id)
            .values(courier_on_shift=on_shift)
        )

    async def couriers(self, store_id: str) -> list[Courier]:
        rows = await self.session.execute(
            self.courier_query(store_id).order_by(
                func.coalesce(UserRow.full_name, UserRow.username), UserRow.id
            )
        )
        return [self.courier_of(user, active) for user, active in rows.all()]

    async def courier(self, store_id: str, user_id: str) -> Courier | None:
        row = (
            await self.session.execute(self.courier_query(store_id).where(UserRow.id == user_id))
        ).first()
        return self.courier_of(row[0], row[1]) if row else None

    async def get(self, store_id: str, delivery_id: str) -> Delivery | None:
        row = await self.session.scalar(
            select(DeliveryRow)
            .where(DeliveryRow.store_id == store_id, DeliveryRow.id == delivery_id)
            .execution_options(populate_existing=True)
        )
        return to_delivery(row) if row else None

    async def by_link_token(self, token: str) -> Delivery | None:
        row = await self.session.scalar(
            select(DeliveryRow)
            .where(DeliveryRow.link_token == token)
            .execution_options(populate_existing=True)
        )
        return to_delivery(row) if row else None

    async def active_for_order(self, store_id: str, order_id: str) -> Delivery | None:
        row = await self.session.scalar(
            select(DeliveryRow)
            .where(
                DeliveryRow.store_id == store_id,
                DeliveryRow.order_id == order_id,
                DeliveryRow.status.in_(ACTIVE),
            )
            .execution_options(populate_existing=True)
        )
        return to_delivery(row) if row else None

    async def active_api(self, store_id: str) -> list[Delivery]:
        rows = await self.session.scalars(
            select(DeliveryRow)
            .where(
                DeliveryRow.store_id == store_id,
                DeliveryRow.booking == "api",
                DeliveryRow.status.in_(ACTIVE),
            )
            .order_by(DeliveryRow.assigned_at, DeliveryRow.id)
            .execution_options(populate_existing=True)
        )
        return [to_delivery(row) for row in rows]

    async def latest_for_order(self, store_id: str, order_id: str) -> Delivery | None:
        row = await self.session.scalar(
            select(DeliveryRow)
            .where(DeliveryRow.store_id == store_id, DeliveryRow.order_id == order_id)
            .order_by(DeliveryRow.assigned_at.desc(), DeliveryRow.id.desc())
            .limit(1)
        )
        return to_delivery(row) if row else None

    async def for_courier(
        self, store_id: str, courier_id: str, done_since: datetime
    ) -> list[Delivery]:
        is_active = DeliveryRow.status.in_(ACTIVE)
        rows = await self.session.scalars(
            select(DeliveryRow)
            .where(
                DeliveryRow.store_id == store_id,
                DeliveryRow.courier_id == courier_id,
                or_(
                    is_active,
                    DeliveryRow.delivered_at >= done_since,
                    DeliveryRow.failed_at >= done_since,
                ),
            )
            .order_by(case((is_active, 0), else_=1), DeliveryRow.assigned_at, DeliveryRow.id)
        )
        return [to_delivery(row) for row in rows]

    async def add(self, delivery: Delivery) -> None:
        self.session.add(DeliveryRow(**{name: getattr(delivery, name) for name in FIELDS}))
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if ACTIVE_ORDER_INDEX in str(exc.orig):
                raise DeliveryAlreadyAssigned() from exc
            raise
        await self.session.execute(
            update(OrderRow)
            .where(OrderRow.store_id == delivery.store_id, OrderRow.id == delivery.order_id)
            .values(dispatch_hold=None)
        )

    async def save(self, delivery: Delivery) -> None:
        row = await self.session.get(DeliveryRow, delivery.id)
        for name in FIELDS:
            setattr(row, name, getattr(delivery, name))
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if ACTIVE_ORDER_INDEX in str(exc.orig):
                raise DeliveryAlreadyAssigned() from exc
            raise


class SqlCourierCardRepo(CourierCardRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    def chat_of(self, row: UserRow | None) -> CourierChat | None:
        return CourierChat(row.id, row.telegram_id, row.locale) if row else None

    async def courier_chat(self, store_id: str, user_id: str) -> CourierChat | None:
        row = await self.session.scalar(
            select(UserRow).where(UserRow.store_id == store_id, UserRow.id == user_id)
        )
        return self.chat_of(row)

    async def courier_by_telegram(self, store_id: str, telegram_id: int) -> CourierChat | None:
        row = await self.session.scalar(
            select(UserRow)
            .where(
                UserRow.store_id == store_id,
                UserRow.telegram_id == telegram_id,
                UserRow.active.is_(True),
                UserRow.roles.contains(["courier"]),
            )
            .order_by(UserRow.created_at)
            .limit(1)
        )
        return self.chat_of(row)

    async def lock(self, store_id: str, delivery_id: str) -> None:
        await self.session.execute(
            select(DeliveryRow.id)
            .where(DeliveryRow.store_id == store_id, DeliveryRow.id == delivery_id)
            .with_for_update()
        )

    async def message(self, store_id: str, delivery_id: str) -> CardMessage | None:
        row = (
            await self.session.execute(
                select(DeliveryRow.telegram_chat_id, DeliveryRow.telegram_message_id).where(
                    DeliveryRow.store_id == store_id, DeliveryRow.id == delivery_id
                )
            )
        ).first()
        if row is None or row[0] is None or row[1] is None:
            return None
        return CardMessage(int(row[0]), int(row[1]))

    async def set_message(
        self, store_id: str, delivery_id: str, chat_id: int, message_id: int
    ) -> None:
        await self.session.execute(
            update(DeliveryRow)
            .where(DeliveryRow.store_id == store_id, DeliveryRow.id == delivery_id)
            .values(telegram_chat_id=chat_id, telegram_message_id=message_id)
        )


class SqlTrackingRepo(TrackingRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def target(self, store_id: str, delivery_id: str) -> TrackingTarget | None:
        row = (
            await self.session.execute(
                select(DeliveryRow, OrderRow.number, UserRow.telegram_id, UserRow.locale)
                .join(OrderRow, OrderRow.id == DeliveryRow.order_id)
                .join(UserRow, UserRow.id == OrderRow.customer_id)
                .where(DeliveryRow.store_id == store_id, DeliveryRow.id == delivery_id)
            )
        ).first()
        if row is None:
            return None
        delivery, number, telegram_id, locale = row
        return TrackingTarget(
            delivery.id,
            delivery.order_id,
            number,
            delivery.provider,
            delivery.status,
            delivery.tracking_url,
            delivery.tracking_notified_url,
            telegram_id,
            locale,
        )

    async def mark_notified(self, store_id: str, delivery_id: str, url: str) -> None:
        await self.session.execute(
            update(DeliveryRow)
            .where(DeliveryRow.store_id == store_id, DeliveryRow.id == delivery_id)
            .values(tracking_notified_url=url)
        )


class SqlDispatchRepo(DispatchRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def lock_store(self, store_id: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"dispatch:{store_id}"},
        )

    async def attempted(self, store_id: str, order_id: str) -> bool:
        found = await self.session.scalar(
            select(DeliveryRow.id)
            .where(DeliveryRow.store_id == store_id, DeliveryRow.order_id == order_id)
            .limit(1)
        )
        return found is not None

    async def candidates(self, store_id: str) -> list[Candidate]:
        active = (
            select(func.count())
            .where(
                DeliveryRow.store_id == store_id,
                DeliveryRow.courier_id == UserRow.id,
                DeliveryRow.status.in_(ACTIVE),
            )
            .correlate(UserRow)
            .scalar_subquery()
        )
        last = (
            select(func.max(DeliveryRow.assigned_at))
            .where(DeliveryRow.store_id == store_id, DeliveryRow.courier_id == UserRow.id)
            .correlate(UserRow)
            .scalar_subquery()
        )
        rows = await self.session.execute(
            select(UserRow, active, last)
            .where(
                UserRow.store_id == store_id,
                UserRow.active.is_(True),
                UserRow.roles.contains(["courier"]),
            )
            .order_by(UserRow.id)
        )
        return [
            Candidate(u.id, u.courier_on_shift, u.telegram_id is not None, int(n), at)
            for u, n, at in rows.all()
        ]

    async def yandex_only(self, store_id: str, zone_id: str | None) -> bool:
        if zone_id is None:
            return False
        value = await self.session.scalar(
            select(DeliveryZoneRow.yandex_only).where(
                DeliveryZoneRow.store_id == store_id, DeliveryZoneRow.id == zone_id
            )
        )
        return bool(value)

    async def waiting(self, store_id: str) -> list[str]:
        busy = select(DeliveryRow.id).where(
            DeliveryRow.order_id == OrderRow.id, DeliveryRow.status.in_(ACTIVE)
        )
        rows = await self.session.scalars(
            select(OrderRow.id)
            .where(
                OrderRow.store_id == store_id,
                OrderRow.status == "packed",
                ~busy.exists(),
                or_(OrderRow.dispatch_hold.is_(None), OrderRow.dispatch_hold.not_in(STUCK)),
            )
            .order_by(OrderRow.packed_at, OrderRow.id)
            .limit(50)
        )
        return list(rows.all())

    async def set_hold(self, store_id: str, order_id: str, hold: str | None) -> None:
        await self.session.execute(
            update(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
            .values(dispatch_hold=hold)
        )

    async def hold_if_waiting(self, store_id: str, order_id: str, hold: str) -> None:
        active = (
            select(DeliveryRow.id)
            .where(DeliveryRow.order_id == OrderRow.id, DeliveryRow.status.in_(ACTIVE))
            .exists()
        )
        await self.session.execute(
            update(OrderRow)
            .where(
                OrderRow.store_id == store_id,
                OrderRow.id == order_id,
                OrderRow.status == "packed",
                ~active,
            )
            .values(dispatch_hold=hold)
        )
