from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.fulfilment.picking import PickingService
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.picking import SqlPickingRepo
from app.infra.inventory import inventory_service_factory
from app.infra.order_placement import order_status_service_factory


def picking_service_factory(clock: Clock) -> Callable[..., PickingService]:
    status = order_status_service_factory(clock)
    inventory = inventory_service_factory(clock)
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> PickingService:
        return PickingService(
            repo=SqlPickingRepo(session),
            status=status(session, context),
            inventory=inventory(session, context),
            audit=audit(session, context),
            clock=clock,
            settings=settings(session, context),
        )

    return build
