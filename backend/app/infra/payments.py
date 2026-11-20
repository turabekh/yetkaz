from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.orders.board import BoardService
from app.core.payments.service import PaymentService
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.board import SqlBoardRepo
from app.infra.db.repos.orders import SqlOrderAdminRepo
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


def board_service_factory(clock: Clock) -> Callable[..., BoardService]:
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> BoardService:
        return BoardService(
            repo=SqlBoardRepo(session),
            settings=settings(session, context),
            clock=clock,
        )

    return build
