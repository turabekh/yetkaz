from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.catalog.categories import CategoryService
from app.core.catalog.photos import PhotoService
from app.core.catalog.ports import ImageProcessor
from app.core.catalog.products import ProductService
from app.core.clock import Clock
from app.core.storage.memory import MemoryFileStorage
from app.core.storage.ports import FileStorage
from app.infra.accounts import audit_service_factory
from app.infra.db.repos.catalog import (
    SqlCategoryRepo,
    SqlProductAliasRepo,
    SqlProductBarcodeRepo,
    SqlProductPhotoRepo,
    SqlProductRepo,
)
from app.infra.storage.local import LocalFileStorage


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
            SqlProductPhotoRepo(session),
        )

    return build


def build_file_storage(kind: str, root: str) -> FileStorage:
    if kind == "memory":
        return MemoryFileStorage()
    return LocalFileStorage(root)


def photo_service_factory(
    clock: Clock, storage: FileStorage, images: ImageProcessor
) -> Callable[..., PhotoService]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> PhotoService:
        return PhotoService(
            SqlProductRepo(session),
            SqlProductPhotoRepo(session),
            storage,
            images,
            audit(session, context),
        )

    return build
