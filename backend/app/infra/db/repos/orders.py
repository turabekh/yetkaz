import hashlib
from collections import defaultdict
from dataclasses import replace
from typing import Any

from sqlalchemy import func, or_, select, text, update

from app.core.accounts.phone import SEPARATORS
from app.core.orders.placement import (
    FIRST_NUMBER,
    ApprovalRequest,
    Order,
    OrderEvent,
    OrderItem,
    OrderRepo,
)
from app.core.orders.status import (
    UNPACKED_STATUSES,
    OrderAdminRepo,
    OrderFilters,
    OrderSummary,
    PersonRef,
    TimelineEntry,
)
from app.infra.db.models import (
    DeliveryRow,
    OrderEventRow,
    OrderItemRow,
    OrderRow,
    ProductRow,
    SubstitutionRequestRow,
    UserRow,
)


def to_item(row: OrderItemRow) -> OrderItem:
    return OrderItem(
        id=row.id,
        store_id=row.store_id,
        order_id=row.order_id,
        product_id=row.product_id,
        name_uz=row.name_uz,
        name_ru=row.name_ru,
        unit=row.unit,
        step=row.step,
        is_weighed=row.is_weighed,
        requested_qty=row.requested_qty,
        unit_price=row.unit_price,
        line_total=row.line_total,
        sort=row.sort,
        status=row.status,
        picked_qty=row.picked_qty,
        weight_approval=row.weight_approval,
        substitute_for=row.substitute_for,
        returned_qty=row.returned_qty,
    )


def to_request(row: SubstitutionRequestRow) -> ApprovalRequest:
    return ApprovalRequest(
        id=row.id,
        store_id=row.store_id,
        order_id=row.order_id,
        order_item_id=row.order_item_id,
        kind=row.kind,
        proposed_qty=row.proposed_qty,
        proposed_line_total=row.proposed_line_total,
        status=row.status,
        created_by=row.created_by,
        created_at=row.created_at,
        answered_at=row.answered_at,
        answered_by=row.answered_by,
        substitute_product_id=row.substitute_product_id,
        substitute_unit_price=row.substitute_unit_price,
        expires_at=row.expires_at,
        telegram_chat_id=row.telegram_chat_id,
        telegram_message_id=row.telegram_message_id,
    )


async def with_substitutes(session: Any, requests: list[ApprovalRequest]) -> list[ApprovalRequest]:
    ids = {r.substitute_product_id for r in requests if r.substitute_product_id}
    if not ids:
        return requests
    stores = {r.store_id for r in requests}
    rows = await session.execute(
        select(
            ProductRow.id,
            ProductRow.store_id,
            ProductRow.name_uz,
            ProductRow.name_ru,
            ProductRow.unit,
        ).where(ProductRow.id.in_(ids), ProductRow.store_id.in_(stores))
    )
    names = {(row.store_id, row.id): row for row in rows}
    return [
        replace(
            r,
            substitute_name_uz=names[(r.store_id, r.substitute_product_id)].name_uz,
            substitute_name_ru=names[(r.store_id, r.substitute_product_id)].name_ru,
            substitute_unit=names[(r.store_id, r.substitute_product_id)].unit,
        )
        if (r.store_id, r.substitute_product_id) in names
        else r
        for r in requests
    ]


async def pending_requests(session: Any, order_ids: list[str]) -> dict[str, ApprovalRequest]:
    if not order_ids:
        return {}
    found = await session.scalars(
        select(SubstitutionRequestRow)
        .where(
            SubstitutionRequestRow.order_id.in_(order_ids),
            SubstitutionRequestRow.status == "pending",
        )
        .execution_options(populate_existing=True)
    )
    requests = [to_request(r) for r in found]
    return {r.order_item_id: r for r in await with_substitutes(session, requests)}


def to_order(row: OrderRow, items: list[OrderItem]) -> Order:
    return Order(
        id=row.id,
        store_id=row.store_id,
        number=row.number,
        customer_id=row.customer_id,
        status=row.status,
        source=row.source,
        substitution_policy=row.substitution_policy,
        payment_method=row.payment_method,
        payment_status=row.payment_status,
        address=dict(row.address),
        delivery_zone_id=row.delivery_zone_id,
        delivery_zone_name=row.delivery_zone_name,
        subtotal=row.subtotal,
        delivery_fee=row.delivery_fee,
        total=row.total,
        note=row.note,
        client_id=row.client_id,
        placed_at=row.placed_at,
        items=items,
        original_subtotal=row.original_subtotal,
        bag_count=row.bag_count,
        packed_at=row.packed_at,
        packed_by=row.packed_by,
        amount_paid=row.amount_paid,
        cancelled_at=row.cancelled_at,
        cancelled_by=row.cancelled_by,
        cancel_reason=row.cancel_reason,
    )


def unpacked(status: str) -> dict[str, None]:
    if status in UNPACKED_STATUSES:
        return {"bag_count": None, "packed_at": None, "packed_by": None}
    return {}


class SqlOrderRepo(OrderRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def lock_placement(self, store_id: str) -> None:
        # AI-CONTEXT: serialises same client_id retries and numbering; never FOR UPDATE stores.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"order_place:{store_id}"},
        )

    async def with_items(self, rows: list[OrderRow]) -> list[Order]:
        if not rows:
            return []
        found = await self.session.scalars(
            select(OrderItemRow)
            .where(OrderItemRow.order_id.in_([r.id for r in rows]))
            .order_by(OrderItemRow.sort)
            .execution_options(populate_existing=True)
        )
        asks = await pending_requests(self.session, [r.id for r in rows])
        grouped: dict[str, list[OrderItem]] = defaultdict(list)
        for item in found:
            grouped[item.order_id].append(replace(to_item(item), request=asks.get(item.id)))
        return [to_order(r, grouped[r.id]) for r in rows]

    async def by_client_id(self, store_id: str, client_id: str) -> Order | None:
        row = await self.session.scalar(
            select(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.client_id == client_id)
            .execution_options(populate_existing=True)
        )
        return (await self.with_items([row]))[0] if row else None

    async def next_number(self, store_id: str) -> int:
        current = await self.session.scalar(
            select(func.max(OrderRow.number)).where(OrderRow.store_id == store_id)
        )
        return FIRST_NUMBER if current is None else int(current) + 1

    async def add(self, order: Order, event: OrderEvent) -> None:
        self.session.add(
            OrderRow(
                id=order.id,
                store_id=order.store_id,
                number=order.number,
                customer_id=order.customer_id,
                status=order.status,
                source=order.source,
                substitution_policy=order.substitution_policy,
                payment_method=order.payment_method,
                payment_status=order.payment_status,
                address=order.address,
                delivery_zone_id=order.delivery_zone_id,
                delivery_zone_name=order.delivery_zone_name,
                subtotal=order.subtotal,
                delivery_fee=order.delivery_fee,
                total=order.total,
                note=order.note,
                client_id=order.client_id,
                placed_at=order.placed_at,
                original_subtotal=order.original_subtotal,
            )
        )
        await self.session.flush()
        self.session.add_all(
            [
                OrderItemRow(
                    id=i.id,
                    store_id=i.store_id,
                    order_id=i.order_id,
                    product_id=i.product_id,
                    name_uz=i.name_uz,
                    name_ru=i.name_ru,
                    unit=i.unit,
                    step=i.step,
                    is_weighed=i.is_weighed,
                    requested_qty=i.requested_qty,
                    picked_qty=i.picked_qty,
                    unit_price=i.unit_price,
                    line_total=i.line_total,
                    status=i.status,
                    sort=i.sort,
                )
                for i in order.items
            ]
        )
        self.session.add(
            OrderEventRow(
                id=event.id,
                store_id=event.store_id,
                order_id=event.order_id,
                from_status=event.from_status,
                to_status=event.to_status,
                event=event.event,
                actor_id=event.actor_id,
                note=event.note,
                created_at=event.created_at,
            )
        )
        await self.session.flush()

    async def get_for_customer(
        self, store_id: str, customer_id: str, order_id: str
    ) -> Order | None:
        row = await self.session.scalar(
            select(OrderRow).where(
                OrderRow.store_id == store_id,
                OrderRow.customer_id == customer_id,
                OrderRow.id == order_id,
            )
        )
        return (await self.with_items([row]))[0] if row else None

    async def list_for_customer(
        self, store_id: str, customer_id: str, limit: int, before: str | None
    ) -> list[Order]:
        query = select(OrderRow).where(
            OrderRow.store_id == store_id, OrderRow.customer_id == customer_id
        )
        if before is not None:
            query = query.where(OrderRow.id < before)
        rows = await self.session.scalars(query.order_by(OrderRow.id.desc()).limit(limit))
        return await self.with_items(list(rows))

    async def events(self, store_id: str, order_id: str) -> list[OrderEvent]:
        rows = await self.session.scalars(
            select(OrderEventRow)
            .where(OrderEventRow.store_id == store_id, OrderEventRow.order_id == order_id)
            .order_by(OrderEventRow.created_at, OrderEventRow.id)
        )
        return [
            OrderEvent(
                id=e.id,
                store_id=e.store_id,
                order_id=e.order_id,
                from_status=e.from_status,
                to_status=e.to_status,
                event=e.event,
                actor_id=e.actor_id,
                created_at=e.created_at,
                note=e.note,
            )
            for e in rows
        ]

    async def tracking_link(self, store_id: str, order_id: str) -> tuple[str, str] | None:
        row = (
            await self.session.execute(
                select(DeliveryRow.provider, DeliveryRow.tracking_url)
                .where(
                    DeliveryRow.store_id == store_id,
                    DeliveryRow.order_id == order_id,
                    DeliveryRow.provider == "yandex",
                    DeliveryRow.status.in_(("assigned", "picked_up", "delivered")),
                    DeliveryRow.tracking_url.is_not(None),
                )
                .order_by(DeliveryRow.assigned_at.desc(), DeliveryRow.id.desc())
                .limit(1)
            )
        ).first()
        return (row[0], row[1]) if row else None

    async def status_for_customer(
        self, store_id: str, customer_id: str, order_id: str
    ) -> tuple[str, int, str] | None:
        count = (
            select(func.count(OrderEventRow.id))
            .where(OrderEventRow.order_id == OrderRow.id)
            .scalar_subquery()
        )
        requests = (
            select(func.count(SubstitutionRequestRow.id))
            .where(SubstitutionRequestRow.order_id == OrderRow.id)
            .scalar_subquery()
        )
        answered = (
            select(func.count(SubstitutionRequestRow.id))
            .where(
                SubstitutionRequestRow.order_id == OrderRow.id,
                SubstitutionRequestRow.status != "pending",
            )
            .scalar_subquery()
        )
        link = (
            select(DeliveryRow.tracking_url)
            .where(
                DeliveryRow.store_id == OrderRow.store_id,
                DeliveryRow.order_id == OrderRow.id,
                DeliveryRow.provider == "yandex",
                DeliveryRow.status.in_(("assigned", "picked_up", "delivered")),
                DeliveryRow.tracking_url.is_not(None),
            )
            .order_by(DeliveryRow.assigned_at.desc(), DeliveryRow.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        row = (
            await self.session.execute(
                select(
                    OrderRow.status,
                    count,
                    requests,
                    answered,
                    OrderRow.total,
                    link,
                    OrderRow.amount_paid,
                ).where(
                    OrderRow.store_id == store_id,
                    OrderRow.customer_id == customer_id,
                    OrderRow.id == order_id,
                )
            )
        ).first()
        if row is None:
            return None
        status, events, asked, done, total, url, paid = row
        tag = hashlib.sha256(url.encode()).hexdigest()[:12] if url else "0"
        # AI-CONTEXT: A-128 version also tracks weight requests, totals, amount_paid, Yandex link.
        version = f"{int(events)}.{int(asked)}.{int(done)}.{int(total)}.{int(paid)}.{tag}"
        return status, int(events), version


def like_pattern(text_value: str) -> str:
    escaped = text_value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def person_ref(user: UserRow | None, with_roles: bool = False) -> PersonRef | None:
    if user is None:
        return None
    return PersonRef(
        user.id,
        user.full_name or user.username,
        user.phone,
        tuple(user.roles) if with_roles else (),
        user.locale,
    )


class SqlOrderAdminRepo(OrderAdminRepo):
    def __init__(self, session: Any) -> None:
        self.session = session
        self.orders = SqlOrderRepo(session)

    async def lock(self, store_id: str, order_id: str) -> Order | None:
        row = await self.session.scalar(
            select(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        return (await self.orders.with_items([row]))[0] if row else None

    async def expire_requests(self, store_id: str, order_id: str, at: Any) -> list[str]:
        expired = await self.session.execute(
            update(SubstitutionRequestRow)
            .where(
                SubstitutionRequestRow.store_id == store_id,
                SubstitutionRequestRow.order_id == order_id,
                SubstitutionRequestRow.status == "pending",
            )
            .values(status="expired", answered_at=at)
            .returning(SubstitutionRequestRow.id)
            .execution_options(synchronize_session="fetch")
        )
        ids = [str(row) for row in expired.scalars()]
        await self.session.execute(
            update(OrderItemRow)
            .where(
                OrderItemRow.store_id == store_id,
                OrderItemRow.order_id == order_id,
                OrderItemRow.weight_approval == "pending",
            )
            .values(weight_approval=None)
            .execution_options(synchronize_session="fetch")
        )
        return ids

    async def set_status(self, store_id: str, order_id: str, status: str) -> None:
        await self.session.execute(
            update(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
            .values(status=status, **unpacked(status))
            .execution_options(synchronize_session="fetch")
        )

    async def mark_returned(self, store_id: str, item_id: str, qty: Any) -> None:
        await self.session.execute(
            update(OrderItemRow)
            .where(OrderItemRow.store_id == store_id, OrderItemRow.id == item_id)
            .values(returned_qty=qty)
            .execution_options(synchronize_session="fetch")
        )

    async def set_cancelled(
        self, store_id: str, order_id: str, at: Any, by: str | None, reason: str | None
    ) -> None:
        await self.session.execute(
            update(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
            .values(cancelled_at=at, cancelled_by=by, cancel_reason=reason)
            .execution_options(synchronize_session="fetch")
        )

    async def add_event(self, event: OrderEvent) -> None:
        self.session.add(
            OrderEventRow(
                id=event.id,
                store_id=event.store_id,
                order_id=event.order_id,
                from_status=event.from_status,
                to_status=event.to_status,
                event=event.event,
                actor_id=event.actor_id,
                note=event.note,
                created_at=event.created_at,
            )
        )
        await self.session.flush()

    async def get(self, store_id: str, order_id: str) -> Order | None:
        row = await self.session.scalar(
            select(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
            .execution_options(populate_existing=True)
        )
        return (await self.orders.with_items([row]))[0] if row else None

    async def person(self, store_id: str, user_id: str) -> PersonRef | None:
        user = await self.session.scalar(
            select(UserRow).where(UserRow.store_id == store_id, UserRow.id == user_id)
        )
        return person_ref(user)

    async def timeline(self, store_id: str, order_id: str) -> list[TimelineEntry]:
        rows = await self.session.execute(
            select(OrderEventRow, UserRow)
            .outerjoin(UserRow, UserRow.id == OrderEventRow.actor_id)
            .where(OrderEventRow.store_id == store_id, OrderEventRow.order_id == order_id)
            .order_by(OrderEventRow.created_at.desc(), OrderEventRow.id.desc())
        )
        return [
            TimelineEntry(
                e.id,
                e.created_at,
                e.from_status,
                e.to_status,
                e.event,
                person_ref(u, with_roles=True),
                e.note,
            )
            for e, u in rows
        ]

    def filtered(self, query: Any, store_id: str, filters: OrderFilters) -> Any:
        query = query.where(OrderRow.store_id == store_id)
        if filters.placed_from is not None:
            query = query.where(OrderRow.placed_at >= filters.placed_from)
        if filters.placed_to is not None:
            query = query.where(OrderRow.placed_at < filters.placed_to)
        if filters.source:
            query = query.where(OrderRow.source == filters.source)
        if filters.payment_method:
            query = query.where(OrderRow.payment_method == filters.payment_method)
        if filters.payment_status:
            query = query.where(OrderRow.payment_status == filters.payment_status)
        q = (filters.q or "").strip()
        if q:
            digits = "".join(ch for ch in q if ch.isdigit())
            if digits and digits == SEPARATORS.sub("", q.lstrip("+#")):
                matches = [UserRow.phone.like(like_pattern(digits), escape="\\")]
                if len(digits) <= 12:
                    matches.append(OrderRow.number == int(digits))
                query = query.where(or_(*matches))
            else:
                query = query.where(UserRow.full_name.ilike(like_pattern(q), escape="\\"))
        return query

    async def search(
        self, store_id: str, filters: OrderFilters, limit: int, before: str | None
    ) -> list[OrderSummary]:
        item_count = (
            select(func.count(OrderItemRow.id))
            .where(OrderItemRow.order_id == OrderRow.id)
            .correlate(OrderRow)
            .scalar_subquery()
        )
        query = self.filtered(
            select(OrderRow, UserRow, item_count).join(UserRow, UserRow.id == OrderRow.customer_id),
            store_id,
            filters,
        )
        if filters.statuses:
            query = query.where(OrderRow.status.in_(filters.statuses))
        if before is not None:
            query = query.where(OrderRow.id < before)
        rows = await self.session.execute(query.order_by(OrderRow.id.desc()).limit(limit))
        return [
            OrderSummary(to_order(o, []), person_ref(u) or PersonRef(o.customer_id, None), int(n))
            for o, u, n in rows
        ]

    async def counts(self, store_id: str, filters: OrderFilters) -> dict[str, int]:
        query = self.filtered(
            select(OrderRow.status, func.count(OrderRow.id)).join(
                UserRow, UserRow.id == OrderRow.customer_id
            ),
            store_id,
            filters,
        ).group_by(OrderRow.status)
        rows = await self.session.execute(query)
        return {status: int(n) for status, n in rows}
