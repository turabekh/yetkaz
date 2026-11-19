from datetime import datetime

from pydantic import BaseModel

from app.core.fulfilment.packing import PackingSlip, SlipChange, SlipLine


class SlipCustomerOut(BaseModel):
    first_name: str | None
    phone: str | None


class SlipAddressOut(BaseModel):
    landmark: str | None
    street: str | None
    house: str | None
    phone: str | None


class SlipLineOut(BaseModel):
    id: str
    name_uz: str
    name_ru: str
    unit: str
    requested_qty: str
    final_qty: str
    unit_price: int
    line_total: int
    status: str
    substitute_for_name: str | None
    substitute_for_name_ru: str | None


class SlipChangeOut(BaseModel):
    kind: str
    item_id: str
    name: str
    name_ru: str
    unit: str
    from_qty: str
    to_qty: str
    substitute_name: str | None
    substitute_name_ru: str | None
    detail: str


class SlipOut(BaseModel):
    id: str
    number: int
    status: str
    placed_at: datetime
    customer: SlipCustomerOut
    address: SlipAddressOut
    note: str | None
    lines: list[SlipLineOut]
    changes: list[SlipChangeOut]
    original_subtotal: int | None
    subtotal: int
    delivery_fee: int
    total: int
    payment_method: str
    payment_status: str
    amount_to_collect: int
    bag_count: int | None
    packed_at: datetime | None
    packer_name: str | None


def slip_line_out(line: SlipLine) -> SlipLineOut:
    item = line.item
    return SlipLineOut(
        id=item.id,
        name_uz=item.name_uz,
        name_ru=item.name_ru,
        unit=item.unit,
        requested_qty=str(item.requested_qty),
        final_qty=str(line.final_qty),
        unit_price=item.unit_price,
        line_total=item.line_total,
        status=item.status,
        substitute_for_name=line.substitute_for_name_uz,
        substitute_for_name_ru=line.substitute_for_name_ru,
    )


def slip_change_out(change: SlipChange) -> SlipChangeOut:
    return SlipChangeOut(
        kind=change.kind,
        item_id=change.item_id,
        name=change.name_uz,
        name_ru=change.name_ru,
        unit=change.unit,
        from_qty=str(change.from_qty),
        to_qty=str(change.to_qty),
        substitute_name=change.substitute_name_uz,
        substitute_name_ru=change.substitute_name_ru,
        detail=change.detail,
    )


def slip_out(slip: PackingSlip) -> SlipOut:
    order = slip.order
    address = order.address
    return SlipOut(
        id=order.id,
        number=order.number,
        status=order.status,
        placed_at=order.placed_at,
        customer=SlipCustomerOut(first_name=slip.customer_first_name, phone=slip.customer_phone),
        address=SlipAddressOut(
            landmark=address.get("landmark"),
            street=address.get("street"),
            house=address.get("house"),
            phone=address.get("phone"),
        ),
        note=order.note,
        lines=[slip_line_out(line) for line in slip.lines],
        changes=[slip_change_out(change) for change in slip.changes],
        original_subtotal=order.original_subtotal,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total=order.total,
        payment_method=order.payment_method,
        payment_status=order.payment_status,
        amount_to_collect=slip.amount_to_collect,
        bag_count=order.bag_count,
        packed_at=order.packed_at,
        packer_name=slip.packer_name,
    )
