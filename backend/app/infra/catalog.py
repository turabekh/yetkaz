from collections.abc import Callable
from typing import Any

from app.core.accounts.ports import LoginThrottle
from app.core.audit.entities import AuditContext
from app.core.catalog.aliases import AliasAdmin, AliasLearning
from app.core.catalog.categories import CategoryService
from app.core.catalog.customer_search import CustomerSearch
from app.core.catalog.photos import PhotoService
from app.core.catalog.ports import ImageProcessor
from app.core.catalog.product_import import ProductImportService
from app.core.catalog.products import ProductService
from app.core.catalog.storefront import StorefrontService
from app.core.clock import Clock
from app.core.storage.memory import MemoryFileStorage
from app.core.storage.ports import FileStorage
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.accounts import SqlStoreRepo
from app.infra.db.repos.aliases import SqlAliasRepo
from app.infra.db.repos.catalog import (
    SqlCategoryRepo,
    SqlProductAliasRepo,
    SqlProductBarcodeRepo,
    SqlProductImportRepo,
    SqlProductPhotoRepo,
    SqlProductRepo,
)
from app.infra.db.repos.storefront import SqlSearchRepo, SqlStorefrontRepo
from app.infra.inventory import inventory_service_factory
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


def product_import_service_factory(clock: Clock) -> Callable[..., ProductImportService]:
    audit = audit_service_factory(clock)
    products = product_service_factory(clock)
    categories = category_service_factory(clock)
    inventory = inventory_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> ProductImportService:
        return ProductImportService(
            products(session, context),
            categories(session, context),
            inventory(session, context),
            SqlProductImportRepo(session),
            audit(session, context),
        )

    return build


def storefront_service_factory(clock: Clock) -> Callable[..., StorefrontService]:
    inventory = inventory_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> StorefrontService:
        return StorefrontService(
            stores=SqlStoreRepo(session),
            categories=SqlCategoryRepo(session),
            products=SqlProductRepo(session),
            photos=SqlProductPhotoRepo(session),
            shelves=SqlStorefrontRepo(session),
            inventory=inventory(session, context),
            settings=settings(session, context),
        )

    return build


def customer_search_factory(clock: Clock, throttle: LoginThrottle) -> Callable[..., CustomerSearch]:
    storefront = storefront_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> CustomerSearch:
        return CustomerSearch(
            storefront=storefront(session, context),
            repo=SqlSearchRepo(session),
            settings=settings(session, context),
            throttle=throttle,
            clock=clock,
        )

    return build


def alias_learning_factory(clock: Clock) -> Callable[..., AliasLearning]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> AliasLearning:
        return AliasLearning(
            SqlAliasRepo(session), SqlProductRepo(session), audit(session, context), clock
        )

    return build


def alias_admin_factory(clock: Clock) -> Callable[..., AliasAdmin]:
    audit = audit_service_factory(clock)
    learning = alias_learning_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> AliasAdmin:
        return AliasAdmin(
            SqlAliasRepo(session),
            SqlProductRepo(session),
            learning(session, context),
            audit(session, context),
        )

    return build
