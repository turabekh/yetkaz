from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.delivery.couriers import ActiveDeliveryCloser
from app.core.jobs.service import JobsService
from app.core.orders.buy_again import BuyAgainService
from app.core.orders.placement import OrderPlacementService
from app.core.orders.status import OrderStatusService
from app.infra.accounts import (
    audit_service_factory,
    flags_service_factory,
    settings_service_factory,
)
from app.infra.addresses import address_service_factory
from app.infra.auth.throttle import InMemoryLoginThrottle
from app.infra.db.repos.buy_again import SqlBuyAgainRepo
from app.infra.db.repos.couriers import SqlDeliveryRepo
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.notifications import SqlNotificationRepo
from app.infra.db.repos.orders import SqlOrderAdminRepo, SqlOrderRepo
from app.infra.delivery import delivery_zone_service_factory
from app.infra.inventory import inventory_service_factory
from app.infra.orders import cart_service_factory


def order_placement_service_factory(clock: Clock) -> Callable[..., OrderPlacementService]:
    cart = cart_service_factory(clock, InMemoryLoginThrottle())
    addresses = address_service_factory(clock)
    zones = delivery_zone_service_factory(clock)
    inventory = inventory_service_factory(clock)
    settings = settings_service_factory(clock)
    audit = audit_service_factory(clock)
    flags = flags_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> OrderPlacementService:
        return OrderPlacementService(
            orders=SqlOrderRepo(session),
            cart=cart(session, context),
            addresses=addresses(session, context),
            zones=zones(session, context),
            inventory=inventory(session, context),
            settings=settings(session, context),
            audit=audit(session, context),
            clock=clock,
            flags=flags(session, context),
            jobs=JobsService(SqlJobRepo(session), clock),
        )

    return build


def order_status_service_factory(clock: Clock) -> Callable[..., OrderStatusService]:
    inventory = inventory_service_factory(clock)
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> OrderStatusService:
        jobs = JobsService(SqlJobRepo(session), clock)
        return OrderStatusService(
            orders=SqlOrderAdminRepo(session),
            inventory=inventory(session, context),
            jobs=jobs,
            audit=audit(session, context),
            clock=clock,
            notifications=SqlNotificationRepo(session),
            deliveries=ActiveDeliveryCloser(SqlDeliveryRepo(session), jobs),
        )

    return build


def buy_again_service_factory(clock: Clock) -> Callable[..., BuyAgainService]:
    cart = cart_service_factory(clock, InMemoryLoginThrottle())

    def build(session: Any, context: AuditContext | None = None) -> BuyAgainService:
        cart_service = cart(session, context)
        return BuyAgainService(
            orders=SqlOrderRepo(session),
            cart=cart_service,
            repo=SqlBuyAgainRepo(session),
            settings=cart_service.settings,
            clock=clock,
        )

    return build
