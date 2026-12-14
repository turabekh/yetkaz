from datetime import datetime

from pydantic import BaseModel

from app.core.delivery.couriers import Courier, DeliveryView


class CourierOut(BaseModel):
    id: str
    name: str | None
    telegram_linked: bool
    active_deliveries: int
    on_shift: bool


class CourierListOut(BaseModel):
    items: list[CourierOut]


class DeliveryPersonOut(BaseModel):
    id: str
    name: str | None
    phone: str | None


class DeliveryAddressOut(BaseModel):
    lat: str | None
    lng: str | None
    landmark: str | None
    street: str | None
    house: str | None
    phone: str | None


class DeliveryProblemOut(BaseModel):
    reason: str
    note: str | None


class DeliveryOut(BaseModel):
    id: str
    order_id: str
    order_number: int
    order_status: str
    provider: str
    status: str
    courier: DeliveryPersonOut | None
    courier_name: str | None = None
    courier_phone: str | None = None
    link_url: str | None = None
    customer_first_name: str | None
    customer_phone: str | None
    address: DeliveryAddressOut
    bag_count: int | None
    payment_method: str
    payment_status: str
    total: int
    amount_to_collect: int
    cash_expected: int | None
    cash_collected: int | None
    tracking_url: str | None = None
    external_id: str | None = None
    fee: int | None = None
    booking: str = "manual"
    auto: bool = False
    external_status: str | None = None
    problem: DeliveryProblemOut | None
    assigned_at: datetime
    picked_up_at: datetime | None
    delivered_at: datetime | None
    failed_at: datetime | None


class DeliveryListOut(BaseModel):
    items: list[DeliveryOut]
    cash_total: int
    on_shift: bool = False


def courier_out(courier: Courier) -> CourierOut:
    return CourierOut(
        id=courier.id,
        name=courier.name,
        telegram_linked=courier.telegram_linked,
        active_deliveries=courier.active_deliveries,
        on_shift=courier.on_shift,
    )


def first_name(name: str | None) -> str | None:
    return name.split()[0] if name and name.split() else None


def delivery_out(view: DeliveryView) -> DeliveryOut:
    d = view.delivery
    order = view.order
    a = order.address
    return DeliveryOut(
        id=d.id,
        order_id=order.id,
        order_number=order.number,
        order_status=order.status,
        provider=d.provider,
        status=d.status,
        courier=DeliveryPersonOut(id=view.courier.id, name=view.courier.name, phone=None)
        if view.courier
        else None,
        courier_name=d.courier_name or (view.courier.name if view.courier else None),
        courier_phone=d.courier_phone,
        link_url=view.link_url,
        customer_first_name=first_name(view.customer.name),
        customer_phone=a.get("phone") or view.customer.phone,
        address=DeliveryAddressOut(
            lat=a.get("lat"),
            lng=a.get("lng"),
            landmark=a.get("landmark"),
            street=a.get("street"),
            house=a.get("house"),
            phone=a.get("phone"),
        ),
        bag_count=order.bag_count,
        payment_method=order.payment_method,
        payment_status=order.payment_status,
        total=order.total,
        amount_to_collect=view.amount_to_collect,
        cash_expected=d.cash_expected,
        cash_collected=d.cash_collected,
        tracking_url=d.tracking_url,
        external_id=d.external_id,
        fee=d.fee,
        booking=d.booking,
        auto=d.auto,
        external_status=d.external_status,
        problem=DeliveryProblemOut(reason=d.problem_reason, note=d.problem_note)
        if d.problem_reason
        else None,
        assigned_at=d.assigned_at,
        picked_up_at=d.picked_up_at,
        delivered_at=d.delivered_at,
        failed_at=d.failed_at,
    )
