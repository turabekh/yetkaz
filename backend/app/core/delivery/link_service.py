from dataclasses import dataclass

from app.core.delivery.couriers import (
    ACTIVE,
    OUTSIDE,
    OWN,
    Delivery,
    DeliveryService,
    DeliveryStatus,
    DeliveryView,
)
from app.core.delivery.errors import DeliveryIllegalState, DeliveryLinkInvalid
from app.core.delivery.link import LINK_ENABLED
from app.core.orders.machine import Actor
from app.core.orders.status import OrderActor

DEAD = frozenset({DeliveryStatus.REASSIGNED.value, DeliveryStatus.CANCELLED.value})
LINK_PROVIDERS = frozenset({OWN, OUTSIDE})
TOKEN_MAX = 64
VIA_LINK = "link"


@dataclass(frozen=True)
class LinkCard:
    view: DeliveryView
    store_name: str | None
    store_phone: str | None
    can_act: bool


@dataclass
class DeliveryLinkService:
    deliveries: DeliveryService

    async def find(self, token: str) -> Delivery:
        if not token or len(token) > TOKEN_MAX:
            raise DeliveryLinkInvalid()
        delivery = await self.deliveries.repo.by_link_token(token)
        if (
            delivery is None
            or delivery.provider not in LINK_PROVIDERS
            or delivery.status in DEAD
            or delivery.link_expires_at is None
            or delivery.link_expires_at <= self.deliveries.clock.now()
            or not await self.deliveries.setting(LINK_ENABLED, delivery.store_id)
        ):
            raise DeliveryLinkInvalid()
        return delivery

    def actor(self, delivery: Delivery) -> OrderActor:
        if delivery.provider == OWN:
            return OrderActor(delivery.store_id, delivery.courier_id, frozenset({Actor.COURIER}))
        return OrderActor(delivery.store_id, delivery.assigned_by, frozenset({Actor.OPERATOR}))

    async def text(self, key: str, store_id: str) -> str | None:
        value = await self.deliveries.setting(key, store_id)
        return value.strip() or None if isinstance(value, str) else None

    async def card_of(self, view: DeliveryView) -> LinkCard:
        store_id = view.delivery.store_id
        return LinkCard(
            view,
            await self.text("store.name", store_id),
            await self.text("store.phone", store_id),
            view.delivery.status in ACTIVE,
        )

    async def card(self, token: str) -> LinkCard:
        delivery = await self.find(token)
        return await self.card_of(await self.deliveries.view(delivery))

    async def mark(self, view: DeliveryView, action: str) -> LinkCard:
        delivery = view.delivery
        await self.deliveries.audit.record(
            f"delivery.link_{action}",
            "delivery",
            delivery.id,
            None,
            {
                "via": VIA_LINK,
                "order_id": delivery.order_id,
                "status": delivery.status,
                "provider": delivery.provider,
                "courier_id": delivery.courier_id,
                "courier_name": delivery.courier_name,
                "cash_collected": delivery.cash_collected,
                "problem_reason": delivery.problem_reason,
            },
            store_id=delivery.store_id,
        )
        return await self.card_of(view)

    def require(self, delivery: Delivery, status: DeliveryStatus) -> None:
        if delivery.status != status.value:
            raise DeliveryIllegalState(fields={"status": delivery.status})

    async def picked_up(self, token: str) -> LinkCard:
        delivery = await self.find(token)
        if delivery.provider != OWN:
            raise DeliveryIllegalState(fields={"status": delivery.status})
        self.require(delivery, DeliveryStatus.ASSIGNED)
        view = await self.deliveries.picked_up(delivery.id, self.actor(delivery))
        return await self.mark(view, "picked_up")

    async def delivered(self, token: str, cash_collected: int | None) -> LinkCard:
        delivery = await self.find(token)
        self.require(delivery, DeliveryStatus.PICKED_UP)
        view = await self.deliveries.delivered(delivery.id, cash_collected, self.actor(delivery))
        return await self.mark(view, "delivered")

    async def problem(self, token: str, reason: str, note: str | None) -> LinkCard:
        delivery = await self.find(token)
        self.require(delivery, DeliveryStatus.PICKED_UP)
        view = await self.deliveries.problem(delivery.id, reason, note, self.actor(delivery))
        return await self.mark(view, "problem")
