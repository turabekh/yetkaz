from collections.abc import Callable
from typing import Any

from app.core.accounts.ports import LoginThrottle
from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.notifications.service import NotificationService, order_notify_handler
from app.core.notifications.staff_alerts import StaffAlertService
from app.core.orders.cart import CartService
from app.core.orders.cart_jobs import CartPruneScheduler, prune_guest_carts_handler
from app.core.telegram.service import CallbackService
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.auth.throttle import InMemoryLoginThrottle
from app.infra.catalog import storefront_service_factory
from app.infra.db.repos.carts import SqlCartRepo
from app.infra.db.repos.catalog import SqlProductRepo
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.notifications import SqlNotificationRepo
from app.infra.db.repos.staff_alerts import SqlStaffAlertRepo
from app.infra.db.repos.telegram import SqlCallbackRepo
from app.infra.inventory import inventory_service_factory


def cart_service_factory(clock: Clock, throttle: LoginThrottle) -> Callable[..., CartService]:
    storefront = storefront_service_factory(clock)
    inventory = inventory_service_factory(clock)
    settings = settings_service_factory(clock)
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> CartService:
        return CartService(
            storefront=storefront(session, context),
            products=SqlProductRepo(session),
            carts=SqlCartRepo(session),
            inventory=inventory(session, context),
            audit=audit(session, context),
            settings=settings(session, context),
            throttle=throttle,
            clock=clock,
        )

    return build


def cart_prune_scheduler_factory(clock: Clock) -> Callable[..., CartPruneScheduler]:
    def build(session: Any, context: AuditContext | None = None) -> CartPruneScheduler:
        return CartPruneScheduler(JobsService(SqlJobRepo(session), clock), clock)

    return build


def cart_prune_handler(clock: Clock) -> Handler:
    return prune_guest_carts_handler(
        cart_service_factory(clock, InMemoryLoginThrottle()), cart_prune_scheduler_factory(clock)
    )


def notification_service_factory(
    clock: Clock, messenger: Messenger
) -> Callable[..., NotificationService]:
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> NotificationService:
        return NotificationService(
            SqlNotificationRepo(session),
            settings(session, context),
            messenger,
            clock,
            lambda store_id: CallbackService(SqlCallbackRepo(session), clock, store_id),
        )

    return build


def order_notify_job(clock: Clock, messenger: Messenger) -> Handler:
    return order_notify_handler(notification_service_factory(clock, messenger))


def order_staff_alert_job(clock: Clock, messenger: Messenger) -> Handler:
    settings = settings_service_factory(clock)

    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        order_id = payload.get("order_id")
        if not isinstance(order_id, str) or context.unit_of_work is None:
            return
        async with context.unit_of_work() as session:
            await StaffAlertService(SqlStaffAlertRepo(session), settings(session), messenger).alert(
                context.store_id, order_id
            )

    return handle
