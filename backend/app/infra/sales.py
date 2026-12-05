from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.sales.quick_sell import SaleService
from app.core.sales.returns import PosService
from app.core.sales.shifts import ShiftService
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.sales import SqlReturnRepo, SqlSaleRepo, SqlShiftRepo
from app.infra.inventory import inventory_service_factory


def sale_service_factory(clock: Clock) -> Callable[..., SaleService]:
    audit = audit_service_factory(clock)
    inventory = inventory_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> SaleService:
        return SaleService(
            SqlSaleRepo(session),
            inventory(session, context),
            audit(session, context),
            clock,
            SqlShiftRepo(session),
            SqlReturnRepo(session),
        )

    return build


def shift_service_factory(clock: Clock) -> Callable[..., ShiftService]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> ShiftService:
        return ShiftService(SqlShiftRepo(session), audit(session, context), clock)

    return build


def pos_service_factory(clock: Clock) -> Callable[..., PosService]:
    audit = audit_service_factory(clock)
    inventory = inventory_service_factory(clock)
    sales = sale_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> PosService:
        return PosService(
            sales=sales(session, context),
            repo=SqlSaleRepo(session),
            returns=SqlReturnRepo(session),
            shifts=SqlShiftRepo(session),
            inventory=inventory(session, context),
            audit=audit(session, context),
            clock=clock,
            settings=settings(session, context),
        )

    return build
