import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Protocol

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.fulfilment.errors import (
    ApprovalNotFound,
    ApprovalNotPending,
    PickingActionConflict,
    PickingAlreadyClaimed,
    PickingAwaitingCustomer,
    PickingBarcodeNotInOrder,
    PickingItemNotFound,
    PickingNotClaimer,
    PickingNotOpen,
    PickingOrderNotFound,
    PickingReleaseForbidden,
    PickingStockNegative,
    PickingWeightInvalid,
    PickingWeightNotAllowed,
    PickingWeightRequired,
)
from app.core.ids import new_id
from app.core.inventory.entities import MovementDraft, MovementType, ReservationLine
from app.core.inventory.errors import InventoryNegativeNotAllowed
from app.core.inventory.ports import SettingsReader
from app.core.inventory.service import InventoryService
from app.core.orders.cart import line_total
from app.core.orders.machine import Actor, OrderEventKind, clean_reason
from app.core.orders.placement import ORDER_REF, ApprovalRequest, Order, OrderItem, OrderStatus
from app.core.orders.status import CUSTOMER_ONLY, OrderActor, OrderStatusService, PersonRef, owns

PICK_REF = "order_item"
UNPICK_REF = "order_item_unpick"
PICKERS = frozenset({Actor.PICKER, Actor.OPERATOR, Actor.ADMIN})
SUPERVISORS = frozenset({Actor.OPERATOR, Actor.ADMIN})
OPEN = frozenset(
    {
        OrderStatus.CONFIRMED.value,
        OrderStatus.PICKING.value,
        OrderStatus.AWAITING_CUSTOMER.value,
    }
)
WORKING = frozenset({OrderStatus.PICKING.value, OrderStatus.AWAITING_CUSTOMER.value})
ANSWERERS = frozenset({Actor.CUSTOMER, Actor.OPERATOR, Actor.ADMIN})
OVERWEIGHT_KEY = "picking.overweight_pct"
OVERWEIGHT = "overweight"
APPROVAL_PENDING = "pending"
APPROVED = "approved"
REJECTED = "rejected"
QTY_PLACES = Decimal("0.001")
PENDING = "pending"
PICKED = "picked"
DIGITS = re.compile(r"(\d+)")


class PickKind(StrEnum):
    PICK = "pick"
    UNPICK = "unpick"


@dataclass(frozen=True)
class QueueEntry:
    id: str
    number: int
    placed_at: datetime
    customer_first_name: str | None
    item_count: int
    picked_count: int
    status: str
    picker: PersonRef | None


@dataclass(frozen=True)
class PickLine:
    item: OrderItem
    shelf_location: str | None
    barcodes: tuple[str, ...] = ()

    @property
    def zone(self) -> str | None:
        return zone_of(self.shelf_location)


@dataclass(frozen=True)
class PickAction:
    id: str
    store_id: str
    order_id: str
    order_item_id: str
    picker_id: str | None
    client_action_id: str
    kind: str
    qty: Decimal
    created_at: datetime


@dataclass(frozen=True)
class PickList:
    order: Order
    customer_first_name: str | None
    picker: PersonRef | None
    lines: list[PickLine] = field(default_factory=list)
    overweight_pct: int = 0

    @property
    def done(self) -> int:
        return sum(1 for line in self.lines if line.item.status != PENDING)

    @property
    def total(self) -> int:
        return len(self.lines)


class PickingRepo(Protocol):
    async def queue(self, store_id: str, picker_id: str | None) -> list[QueueEntry]: ...

    async def picker_of(self, store_id: str, order_id: str) -> str | None: ...

    async def set_picker(
        self, store_id: str, order_id: str, picker_id: str | None, started_at: datetime | None
    ) -> None: ...

    async def person(self, store_id: str, user_id: str) -> PersonRef | None: ...

    async def lines(self, store_id: str, order_id: str) -> list[PickLine]: ...

    async def action(self, store_id: str, client_action_id: str) -> PickAction | None: ...

    async def add_action(self, action: PickAction) -> None: ...

    async def set_item(
        self,
        store_id: str,
        item_id: str,
        status: str,
        picked_qty: Decimal | None,
        line_total: int,
        weight_approval: str | None,
    ) -> None: ...

    async def set_totals(self, store_id: str, order_id: str, subtotal: int, total: int) -> None: ...

    async def add_request(self, request: ApprovalRequest) -> None: ...

    async def request(self, store_id: str, request_id: str) -> ApprovalRequest | None: ...

    async def answer_request(
        self, store_id: str, request_id: str, status: str, by: str | None, at: datetime
    ) -> None: ...

    async def pending_count(self, store_id: str, order_id: str) -> int: ...

    async def pending_item_by_barcode(
        self, store_id: str, order_id: str, code: str
    ) -> str | None: ...


def check_weight(item: OrderItem, weight: Decimal | None) -> None:
    if not item.is_weighed:
        if weight is not None:
            raise PickingWeightNotAllowed(fields={"qty": "not_weighed"})
        return
    if weight is None:
        raise PickingWeightRequired(fields={"qty": "required"})
    if not weight.is_finite() or weight <= 0 or weight != weight.quantize(QTY_PLACES):
        raise PickingWeightInvalid(fields={"qty": "invalid"})


def first_name(full_name: str | None) -> str | None:
    parts = (full_name or "").split()
    return parts[0] if parts else None


def zone_of(shelf: str | None) -> str | None:
    text = (shelf or "").strip()
    if not text:
        return None
    return text.split("-", 1)[0].strip() or text


def shelf_key(shelf: str | None) -> tuple:
    text = (shelf or "").strip()
    if not text:
        return (1,)
    parts = tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part.casefold())
        for part in DIGITS.split(text)
        if part
    )
    return (0, parts)


def sort_lines(lines: list[PickLine]) -> list[PickLine]:
    return sorted(lines, key=lambda line: (shelf_key(line.shelf_location), line.item.sort))


@dataclass
class PickingService:
    repo: PickingRepo
    status: OrderStatusService
    inventory: InventoryService
    audit: AuditService
    clock: Clock
    settings: SettingsReader

    async def queue(self, actor: OrderActor) -> list[QueueEntry]:
        return await self.repo.queue(actor.store_id, actor.user_id)

    async def locked(self, order_id: str, actor: OrderActor) -> Order:
        if not actor.actors & PICKERS:
            raise PickingNotClaimer()
        order = await self.status.orders.lock(actor.store_id, order_id)
        if order is None:
            raise PickingOrderNotFound()
        return order

    async def claim(self, order_id: str, actor: OrderActor) -> PickList:
        order = await self.locked(order_id, actor)
        picker = await self.repo.picker_of(actor.store_id, order_id)
        if order.status == OrderStatus.CONFIRMED.value:
            await self.status.transition(order_id, OrderEventKind.START_PICKING.value, actor)
        elif order.status != OrderStatus.PICKING.value:
            raise PickingNotOpen(fields={"status": order.status})
        elif picker == actor.user_id:
            return await self.pick_list(order_id, actor)
        elif picker is not None:
            raise PickingAlreadyClaimed()
        await self.repo.set_picker(actor.store_id, order_id, actor.user_id, self.clock.now())
        await self.audit.record(
            "picking.claim",
            "order",
            order_id,
            {"picker_id": picker},
            {"picker_id": actor.user_id},
            store_id=actor.store_id,
        )
        return await self.pick_list(order_id, actor)

    async def release(self, order_id: str, actor: OrderActor) -> None:
        if not actor.actors & SUPERVISORS:
            raise PickingReleaseForbidden()
        order = await self.locked(order_id, actor)
        if order.status != OrderStatus.PICKING.value:
            raise PickingNotOpen(fields={"status": order.status})
        picker = await self.repo.picker_of(actor.store_id, order_id)
        if picker is None:
            return
        await self.repo.set_picker(actor.store_id, order_id, None, None)
        await self.audit.record(
            "picking.release",
            "order",
            order_id,
            {"picker_id": picker},
            {"picker_id": None},
            store_id=actor.store_id,
        )

    async def pick_list(self, order_id: str, actor: OrderActor) -> PickList:
        if not actor.actors & PICKERS:
            raise PickingNotClaimer()
        order = await self.status.orders.get(actor.store_id, order_id)
        if order is None:
            raise PickingOrderNotFound()
        customer = await self.repo.person(actor.store_id, order.customer_id)
        picker_id = await self.repo.picker_of(actor.store_id, order_id)
        if order.status not in OPEN and (picker_id is None or picker_id != actor.user_id):
            raise PickingOrderNotFound()
        picker = await self.repo.person(actor.store_id, picker_id) if picker_id else None
        return PickList(
            order,
            first_name(customer.name if customer else None),
            picker,
            sort_lines(await self.repo.lines(actor.store_id, order_id)),
            await self.overweight_pct(actor.store_id),
        )

    async def line(self, order_id: str, item_id: str, actor: OrderActor) -> PickLine:
        found = next(
            (
                line
                for line in await self.repo.lines(actor.store_id, order_id)
                if line.item.id == item_id
            ),
            None,
        )
        if found is None:
            raise PickingItemNotFound()
        return found

    async def replayed(
        self, order_id: str, item_id: str | None, client_action_id: str, actor: OrderActor
    ) -> PickAction | None:
        done = await self.repo.action(actor.store_id, client_action_id)
        if done is None:
            return None
        if done.order_id != order_id or (item_id is not None and done.order_item_id != item_id):
            raise PickingActionConflict()
        return done

    async def change(
        self,
        kind: PickKind,
        order_id: str,
        item_id: str,
        client_action_id: str,
        actor: OrderActor,
        weight: Decimal | None = None,
    ) -> PickLine:
        order = await self.locked(order_id, actor)
        if await self.replayed(order_id, item_id, client_action_id, actor) is not None:
            return await self.line(order_id, item_id, actor)
        if order.status not in WORKING:
            raise PickingNotOpen(fields={"status": order.status})
        picker = await self.repo.picker_of(actor.store_id, order_id)
        if picker != actor.user_id and not actor.actors & SUPERVISORS:
            raise PickingNotClaimer()
        item = (await self.line(order_id, item_id, actor)).item
        picking = kind is PickKind.PICK and item.status == PENDING
        unpicking = kind is PickKind.UNPICK and item.status == PICKED
        if kind is PickKind.PICK:
            check_weight(item, weight)
        if picking and item.weight_approval == APPROVAL_PENDING:
            raise PickingAwaitingCustomer()
        if picking:
            qty = weight if weight is not None else item.requested_qty
        elif unpicking:
            qty = item.picked_qty if item.picked_qty is not None else item.requested_qty
        else:
            qty = Decimal("0.000")
        await self.repo.add_action(
            PickAction(
                new_id(),
                actor.store_id,
                order_id,
                item.id,
                actor.user_id,
                client_action_id,
                kind.value,
                qty,
                self.clock.now(),
            )
        )
        if picking and qty > await self.limit(item, actor.store_id):
            await self.ask(order, item, qty, actor)
        elif picking:
            await self.take(order, item, qty, None, actor)
            await self.record(kind, order, item, PICKED, qty, actor)
        elif unpicking:
            await self.inventory.post(
                actor.store_id,
                [MovementDraft(item.product_id, qty, MovementType.ADJUST, UNPICK_REF, item.id)],
                actor.user_id,
            )
            await self.inventory.reserve(
                actor.store_id,
                ORDER_REF,
                order_id,
                [ReservationLine(item.product_id, item.requested_qty)],
            )
            await self.repo.set_item(
                actor.store_id,
                item.id,
                PENDING,
                None,
                line_total(item.unit_price, item.requested_qty),
                None,
            )
            await self.record(kind, order, item, PENDING, None, actor)
        await self.retotal(order, actor)
        return await self.line(order_id, item_id, actor)

    async def limit(self, item: OrderItem, store_id: str) -> Decimal:
        pct = await self.overweight_pct(store_id)
        return item.requested_qty * (1 + Decimal(pct) / 100)

    async def overweight_pct(self, store_id: str) -> int:
        return int(await self.settings.get(OVERWEIGHT_KEY, store_id))

    async def take(
        self,
        order: Order,
        item: OrderItem,
        qty: Decimal,
        approval: str | None,
        actor: OrderActor,
    ) -> None:
        try:
            await self.inventory.post(
                actor.store_id,
                [MovementDraft(item.product_id, -qty, MovementType.SALE_ONLINE, PICK_REF, item.id)],
                actor.user_id,
            )
        except InventoryNegativeNotAllowed as exc:
            raise PickingStockNegative(fields={"product_id": item.product_id}) from exc
        await self.inventory.release(actor.store_id, ORDER_REF, order.id, item.product_id)
        await self.repo.set_item(
            actor.store_id, item.id, PICKED, qty, line_total(item.unit_price, qty), approval
        )

    async def ask(self, order: Order, item: OrderItem, qty: Decimal, actor: OrderActor) -> None:
        request = ApprovalRequest(
            new_id(),
            actor.store_id,
            order.id,
            item.id,
            OVERWEIGHT,
            qty,
            line_total(item.unit_price, qty),
            APPROVAL_PENDING,
            actor.user_id,
            self.clock.now(),
        )
        await self.repo.add_request(request)
        await self.repo.set_item(
            actor.store_id, item.id, PENDING, None, item.line_total, APPROVAL_PENDING
        )
        await self.audit.record(
            "picking.weight_request",
            "order_item",
            item.id,
            None,
            {
                "order_id": order.id,
                "number": order.number,
                "request_id": request.id,
                "requested_qty": str(item.requested_qty),
                "proposed_qty": str(qty),
                "proposed_line_total": request.proposed_line_total,
            },
            store_id=actor.store_id,
        )
        if order.status == OrderStatus.PICKING.value:
            await self.status.transition(order.id, OrderEventKind.ASK_CUSTOMER.value, actor)

    async def retotal(self, order: Order, actor: OrderActor) -> None:
        lines = await self.repo.lines(actor.store_id, order.id)
        subtotal = sum(line.item.line_total for line in lines)
        await self.repo.set_totals(
            actor.store_id, order.id, subtotal, subtotal + order.delivery_fee
        )

    async def answer(
        self,
        order_id: str,
        request_id: str,
        approve: bool,
        actor: OrderActor,
        note: str | None = None,
    ) -> ApprovalRequest:
        if not actor.actors & ANSWERERS:
            raise ApprovalNotFound()
        order = await self.status.orders.lock(actor.store_id, order_id)
        if order is None or not owns(order, actor):
            raise ApprovalNotFound()
        request = await self.repo.request(actor.store_id, request_id)
        if request is None or request.order_id != order_id:
            raise ApprovalNotFound()
        if request.status != APPROVAL_PENDING:
            raise ApprovalNotPending(fields={"status": request.status})
        if order.status != OrderStatus.AWAITING_CUSTOMER.value:
            raise PickingNotOpen(fields={"status": order.status})
        item = (await self.line(order_id, request.order_item_id, actor)).item
        decision = APPROVED if approve else REJECTED
        if approve:
            await self.take(order, item, request.proposed_qty, APPROVED, actor)
        else:
            await self.repo.set_item(
                actor.store_id, item.id, PENDING, None, item.line_total, REJECTED
            )
        now = self.clock.now()
        await self.repo.answer_request(actor.store_id, request.id, decision, actor.user_id, now)
        await self.retotal(order, actor)
        await self.audit.record(
            "order.weight_answer",
            "order",
            order.id,
            {"request_id": request.id, "status": APPROVAL_PENDING},
            {
                "request_id": request.id,
                "order_item_id": item.id,
                "status": decision,
                "proposed_qty": str(request.proposed_qty),
                "on_behalf": actor.actors != CUSTOMER_ONLY,
                "note": clean_reason(note),
            },
            store_id=actor.store_id,
        )
        if await self.repo.pending_count(actor.store_id, order_id) == 0:
            await self.status.transition(
                order_id, OrderEventKind.CUSTOMER_ANSWERED.value, actor, note
            )
        return replace(request, status=decision, answered_at=now, answered_by=actor.user_id)

    async def record(
        self,
        kind: PickKind,
        order: Order,
        item: OrderItem,
        status: str,
        picked_qty: Decimal | None,
        actor: OrderActor,
    ) -> None:
        context = {"order_id": order.id, "number": order.number, "product_id": item.product_id}

        def state(value: str, qty: Decimal | None) -> dict:
            return {**context, "status": value, "picked_qty": str(qty) if qty is not None else None}

        await self.audit.record(
            f"picking.{kind.value}",
            "order_item",
            item.id,
            state(item.status, item.picked_qty),
            state(status, picked_qty),
            store_id=actor.store_id,
        )

    async def pick(
        self,
        order_id: str,
        item_id: str,
        client_action_id: str,
        actor: OrderActor,
        weight: Decimal | None = None,
    ) -> PickLine:
        return await self.change(PickKind.PICK, order_id, item_id, client_action_id, actor, weight)

    async def unpick(
        self, order_id: str, item_id: str, client_action_id: str, actor: OrderActor
    ) -> PickLine:
        return await self.change(PickKind.UNPICK, order_id, item_id, client_action_id, actor)

    async def scan(
        self, order_id: str, code: str, client_action_id: str, actor: OrderActor
    ) -> PickLine:
        await self.locked(order_id, actor)
        done = await self.replayed(order_id, None, client_action_id, actor)
        if done is not None:
            return await self.line(order_id, done.order_item_id, actor)
        item_id = await self.repo.pending_item_by_barcode(actor.store_id, order_id, code.strip())
        if item_id is None:
            raise PickingBarcodeNotInOrder(fields={"code": "not_in_order"})
        return await self.pick(order_id, item_id, client_action_id, actor)
