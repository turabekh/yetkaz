from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.inventory.adjustments import StockAdjustmentService
from app.core.inventory.overview import StockOverviewService
from app.core.inventory.receiving import ReceivingService
from app.core.inventory.service import InventoryService
from app.core.inventory.stocktake import StocktakeService
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.inventory import SqlInventoryRepo
from app.infra.db.repos.receiving import SqlReceivingRepo
from app.infra.db.repos.stock_documents import SqlStockDocumentRepo
from app.infra.db.repos.stock_overview import SqlStockOverviewRepo
from app.infra.db.repos.stocktakes import SqlStocktakeRepo


def inventory_service_factory(clock: Clock) -> Callable[..., InventoryService]:
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> InventoryService:
        return InventoryService(SqlInventoryRepo(session), settings(session, context), clock)

    return build


def receiving_service_factory(clock: Clock) -> Callable[..., ReceivingService]:
    audit = audit_service_factory(clock)
    inventory = inventory_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> ReceivingService:
        return ReceivingService(
            SqlReceivingRepo(session), inventory(session, context), audit(session, context), clock
        )

    return build


def stock_adjustment_service_factory(clock: Clock) -> Callable[..., StockAdjustmentService]:
    audit = audit_service_factory(clock)
    inventory = inventory_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> StockAdjustmentService:
        return StockAdjustmentService(
            SqlStockDocumentRepo(session),
            inventory(session, context),
            audit(session, context),
            clock,
        )

    return build


def stocktake_service_factory(clock: Clock) -> Callable[..., StocktakeService]:
    audit = audit_service_factory(clock)
    inventory = inventory_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> StocktakeService:
        return StocktakeService(
            SqlStocktakeRepo(session), inventory(session, context), audit(session, context), clock
        )

    return build


def stock_overview_service_factory(clock: Clock) -> Callable[..., StockOverviewService]:
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> StockOverviewService:
        return StockOverviewService(SqlStockOverviewRepo(session), settings(session, context))

    return build
