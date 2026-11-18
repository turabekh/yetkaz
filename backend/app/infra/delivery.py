from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.delivery.quotes import CartDeliveryService
from app.core.delivery.zones import DeliveryZoneService
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.addresses import address_service_factory
from app.infra.auth.throttle import InMemoryLoginThrottle
from app.infra.db.repos.delivery import SqlDeliveryZoneRepo
from app.infra.orders import cart_service_factory


def delivery_zone_service_factory(clock: Clock) -> Callable[..., DeliveryZoneService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> DeliveryZoneService:
        return DeliveryZoneService(
            SqlDeliveryZoneRepo(session), audit(session, context), settings(session, context), clock
        )

    return build


def cart_delivery_service_factory(clock: Clock) -> Callable[..., CartDeliveryService]:
    zones = delivery_zone_service_factory(clock)
    addresses = address_service_factory(clock)
    cart = cart_service_factory(clock, InMemoryLoginThrottle())

    def build(session: Any, context: AuditContext | None = None) -> CartDeliveryService:
        return CartDeliveryService(
            zones(session, context), addresses(session, context), cart(session, context)
        )

    return build
