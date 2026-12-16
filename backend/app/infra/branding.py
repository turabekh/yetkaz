from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.branding.ports import LogoProcessor
from app.core.branding.service import BrandService
from app.core.clock import Clock
from app.core.storage.ports import FileStorage
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.branding import SqlBrandRepo


def brand_service_factory(
    clock: Clock, storage: FileStorage, logos: LogoProcessor
) -> Callable[..., BrandService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> BrandService:
        return BrandService(
            SqlBrandRepo(session),
            settings(session, context),
            storage,
            logos,
            clock,
            audit(session, context),
        )

    return build
