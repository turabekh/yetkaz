from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.orders.board import BoardService
from app.core.orders.new_orders import NewOrdersService
from app.core.payments.click import ClickCallbacks
from app.core.payments.payme import PaymeCallbacks
from app.core.payments.service import PaymentService
from app.infra.accounts import (
    audit_service_factory,
    flags_service_factory,
    settings_service_factory,
)
from app.infra.db.repos.board import SqlBoardRepo
from app.infra.db.repos.click import SqlClickRepo
from app.infra.db.repos.new_orders import SqlNewOrdersRepo
from app.infra.db.repos.orders import SqlOrderAdminRepo
from app.infra.db.repos.payme import SqlPaymeRepo
from app.infra.db.repos.payments import SqlPaymentRepo


def payment_service_factory(clock: Clock) -> Callable[..., PaymentService]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> PaymentService:
        return PaymentService(
            repo=SqlPaymentRepo(session),
            orders=SqlOrderAdminRepo(session),
            audit=audit(session, context),
            clock=clock,
        )

    return build


def new_orders_service_factory() -> Callable[..., NewOrdersService]:
    def build(session: Any) -> NewOrdersService:
        return NewOrdersService(repo=SqlNewOrdersRepo(session))

    return build


def board_service_factory(clock: Clock) -> Callable[..., BoardService]:
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> BoardService:
        return BoardService(
            repo=SqlBoardRepo(session),
            settings=settings(session, context),
            clock=clock,
        )

    return build


def click_callbacks_factory(clock: Clock) -> Callable[..., ClickCallbacks]:
    payments = payment_service_factory(clock)
    settings = settings_service_factory(clock)
    flags = flags_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> ClickCallbacks:
        return ClickCallbacks(
            repo=SqlClickRepo(session),
            orders=SqlOrderAdminRepo(session),
            payments=payments(session, context),
            settings=settings(session, context),
            flags=flags(session, context),
            clock=clock,
        )

    return build


def payme_callbacks_factory(clock: Clock) -> Callable[..., PaymeCallbacks]:
    payments = payment_service_factory(clock)
    settings = settings_service_factory(clock)
    flags = flags_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> PaymeCallbacks:
        return PaymeCallbacks(
            repo=SqlPaymeRepo(session),
            orders=SqlOrderAdminRepo(session),
            payments=payments(session, context),
            settings=settings(session, context),
            flags=flags(session, context),
            clock=clock,
        )

    return build
