from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.catalog.categories import CategoryService
from app.core.catalog.products import ProductService
from app.core.clock import Clock
from app.infra.accounts import audit_service_factory
from app.infra.db.repos.catalog import (
    SqlCategoryRepo,
    SqlProductAliasRepo,
    SqlProductBarcodeRepo,
    SqlProductRepo,
)


def category_service_factory(clock: Clock) -> Callable[..., CategoryService]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> CategoryService:
        return CategoryService(SqlCategoryRepo(session), audit(session, context))

    return build


def product_service_factory(clock: Clock) -> Callable[..., ProductService]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> ProductService:
        return ProductService(
            SqlProductRepo(session),
            SqlProductAliasRepo(session),
            SqlCategoryRepo(session),
            audit(session, context),
            SqlProductBarcodeRepo(session),
        )

    return build
