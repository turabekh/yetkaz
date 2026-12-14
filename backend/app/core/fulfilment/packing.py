from dataclasses import dataclass, field
from decimal import Decimal

from app.core.orders.payment_due import amount_due
from app.core.orders.placement import Order, OrderItem

BAG_MIN = 1
BAG_MAX = 20
ZERO = Decimal("0.000")


@dataclass(frozen=True)
class SlipLine:
    item: OrderItem
    final_qty: Decimal
    substitute_for_name_uz: str | None
    substitute_for_name_ru: str | None


@dataclass(frozen=True)
class SlipChange:
    kind: str
    item_id: str
    name_uz: str
    name_ru: str
    unit: str
    from_qty: Decimal
    to_qty: Decimal
    substitute_name_uz: str | None = None
    substitute_name_ru: str | None = None

    @property
    def detail(self) -> str:
        if self.kind == "substituted":
            return self.substitute_name_uz or ""
        return f"{self.from_qty} → {self.to_qty}"


@dataclass(frozen=True)
class PackingSlip:
    order: Order
    customer_first_name: str | None
    customer_phone: str | None
    packer_name: str | None
    lines: list[SlipLine] = field(default_factory=list)
    changes: list[SlipChange] = field(default_factory=list)

    @property
    def amount_to_collect(self) -> int:
        return amount_to_collect(self.order)


def amount_to_collect(order: Order) -> int:
    return amount_due(order.total, order.amount_paid, order.status)


def final_qty(item: OrderItem) -> Decimal:
    if item.status == "picked":
        return item.picked_qty if item.picked_qty is not None else item.requested_qty
    return ZERO


def slip_lines(items: list[OrderItem]) -> tuple[list[SlipLine], list[SlipChange]]:
    by_id = {item.id: item for item in items}
    replaced_by = {item.substitute_for: item for item in items if item.substitute_for}
    lines: list[SlipLine] = []
    changes: list[SlipChange] = []
    for item in items:
        original = by_id.get(item.substitute_for) if item.substitute_for else None
        qty = final_qty(item)
        lines.append(
            SlipLine(
                item,
                qty,
                original.name_uz if original else None,
                original.name_ru if original else None,
            )
        )
        base = (item.id, item.name_uz, item.name_ru, item.unit, item.requested_qty)
        if item.status == "out":
            changes.append(SlipChange("out", *base, ZERO))
        elif item.status == "substituted":
            sub = replaced_by.get(item.id)
            changes.append(
                SlipChange(
                    "substituted",
                    *base,
                    ZERO,
                    sub.name_uz if sub else None,
                    sub.name_ru if sub else None,
                )
            )
        elif item.status == "picked" and original is None and qty != item.requested_qty:
            short = not item.is_weighed and qty < item.requested_qty
            changes.append(SlipChange("short" if short else "weight", *base, qty))
    return lines, changes


def valid_bag_count(value: int) -> bool:
    return not isinstance(value, bool) and BAG_MIN <= value <= BAG_MAX
