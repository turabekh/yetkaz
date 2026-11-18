from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.inventory.service import InventoryService
from app.infra.accounts import settings_service_factory
from app.infra.db.repos.inventory import SqlInventoryRepo


def inventory_service_factory(clock: Clock) -> Callable[..., InventoryService]:
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> InventoryService:
        return InventoryService(SqlInventoryRepo(session), settings(session, context), clock)

    return build
