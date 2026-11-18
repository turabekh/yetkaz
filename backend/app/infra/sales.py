from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.sales.quick_sell import SaleService
from app.infra.accounts import audit_service_factory
from app.infra.db.repos.sales import SqlSaleRepo
from app.infra.inventory import inventory_service_factory


def sale_service_factory(clock: Clock) -> Callable[..., SaleService]:
    audit = audit_service_factory(clock)
    inventory = inventory_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> SaleService:
        return SaleService(
            SqlSaleRepo(session), inventory(session, context), audit(session, context), clock
        )

    return build
