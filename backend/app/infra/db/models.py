from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.catalog.search import UZ_APOSTROPHE
from app.infra.db.base import Base, IdMixin, StoreScopedMixin, TimestampMixin

SEARCH_PLAIN_SQL = f"replace(search_text, '{UZ_APOSTROPHE}', '')"


class StoreRow(IdMixin, TimestampMixin, Base):
    __tablename__ = "stores"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class StoreBrandRow(Base):
    __tablename__ = "store_brand"
    __table_args__ = (CheckConstraint("logo_version >= 0", name="logo_version"),)

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("stores.id", ondelete="RESTRICT"), primary_key=True
    )
    logo_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    logo_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StoreDomainRow(IdMixin, Base):
    __tablename__ = "store_domains"
    __table_args__ = (CheckConstraint("host = lower(host) AND host <> ''", name="host"),)

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    host: Mapped[str] = mapped_column(String(253), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PlatformAdminRow(IdMixin, Base):
    __tablename__ = "platform_admins"
    __table_args__ = (
        CheckConstraint("username = lower(username) AND username <> ''", name="username"),
    )

    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


USER_CUSTOMER_HAS_CONTACT = (
    "NOT ('customer' = ANY(roles)) OR phone IS NOT NULL OR telegram_id IS NOT NULL"
)
USER_IS_CUSTOMER = "'customer' = ANY(roles)"
# AI-CONTEXT: mirrors STAFF_ROLES; a new staff role needs a migration updating this check.
USER_STAFF_HAS_USERNAME = (
    "NOT (roles && ARRAY['owner','admin','operator','picker','courier','cashier']"
    "::varchar[]) OR username IS NOT NULL"
)


class UserRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("store_id", "username"),
        UniqueConstraint("store_id", "phone"),
        CheckConstraint(USER_CUSTOMER_HAS_CONTACT, name="customer_has_contact"),
        Index(
            "uq_users_customer_telegram_id",
            "store_id",
            "telegram_id",
            unique=True,
            postgresql_where=literal_column(USER_IS_CUSTOMER),
        ),
        CheckConstraint(USER_STAFF_HAS_USERNAME, name="staff_has_username"),
    )

    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    roles: Mapped[list[str]] = mapped_column(ARRAY(String(16)), nullable=False, default=list)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    locale: Mapped[str] = mapped_column(String(8), nullable=False, default="uz")
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(16), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    courier_on_shift: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class RefreshTokenRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "refresh_tokens"

    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLogRow(IdMixin, Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_store_id_created_at_id", "store_id", "created_at", "id"),
        Index("ix_audit_log_entity_entity_id", "entity", "entity_id"),
    )

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    actor_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    impersonator_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    before: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ConfigValueRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "config_values"
    __table_args__ = (UniqueConstraint("store_id", "key"),)

    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[Any] = mapped_column(JSONB(none_as_null=False), nullable=False)
    updated_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class FeatureFlagRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "feature_flags"
    __table_args__ = (UniqueConstraint("store_id", "key"),)

    key: Mapped[str] = mapped_column(String(100), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class JobRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_status_run_at", "status", "run_at"),
        Index("ix_jobs_status_locked_at", "status", "locked_at"),
        Index(
            "uq_jobs_store_id_dedupe_key_pending",
            "store_id",
            "dedupe_key",
            unique=True,
            postgresql_where=literal_column("status = 'queued' AND dedupe_key IS NOT NULL"),
        ),
    )

    kind: Mapped[str] = mapped_column(String(100), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), nullable=True)


class WorkerHeartbeatRow(Base):
    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    poll_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)


class CategoryRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("store_id", "parent_id", "name_uz", postgresql_nulls_not_distinct=True),
    )

    parent_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    name_uz: Mapped[str] = mapped_column(String(200), nullable=False)
    name_ru: Mapped[str] = mapped_column(String(200), nullable=False)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ProductRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("store_id", "name_uz"),
        CheckConstraint("unit IN ('piece', 'kg', 'l', 'pack')", name="unit"),
        CheckConstraint("step > 0", name="step_positive"),
        CheckConstraint("price >= 0", name="price_not_negative"),
        Index(
            "ix_products_search_text_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
        Index(
            "ix_products_search_plain_trgm",
            "search_plain",
            postgresql_using="gin",
            postgresql_ops={"search_plain": "gin_trgm_ops"},
        ),
        Index("ix_products_store_id_active", "store_id", "active"),
    )

    category_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    name_uz: Mapped[str] = mapped_column(String(200), nullable=False)
    name_ru: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(8), nullable=False)
    step: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    is_weighed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_cost: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    shelf_location: Mapped[str | None] = mapped_column(String(64), nullable=True)
    track_expiry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    low_stock_threshold: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    search_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    search_plain: Mapped[str | None] = mapped_column(
        Text, Computed(SEARCH_PLAIN_SQL, persisted=True)
    )


class ProductAliasRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "product_aliases"
    __table_args__ = (
        CheckConstraint("source IN ('manual', 'learned')", name="source"),
        CheckConstraint("hits >= 0", name="hits_not_negative"),
        Index("ix_product_aliases_store_id_last_used_at", "store_id", "last_used_at"),
        Index(
            "uq_product_aliases_store_id_product_id_lower_text",
            "store_id",
            "product_id",
            func.lower(literal_column("text")),
            unique=True,
        ),
    )

    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    text: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(8), nullable=False, default="manual")
    hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductBarcodeRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "product_barcodes"
    __table_args__ = (UniqueConstraint("store_id", "code"),)

    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)


class ProductPhotoRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "product_photos"
    __table_args__ = (
        CheckConstraint("width > 0 AND height > 0", name="size_positive"),
        Index("ix_product_photos_product_id_sort", "product_id", "sort"),
    )

    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    full_key: Mapped[str] = mapped_column(String(255), nullable=False)
    thumb_key: Mapped[str] = mapped_column(String(255), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


MOVEMENT_TYPES = "'receipt', 'sale_online', 'sale_instore', 'writeoff', 'return', 'adjust'"


class StockMovementRow(IdMixin, Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint(f"type IN ({MOVEMENT_TYPES})", name="type"),
        CheckConstraint(
            "(type IN ('receipt', 'return') AND qty > 0)"
            " OR (type IN ('sale_online', 'sale_instore', 'writeoff') AND qty < 0)"
            " OR (type = 'adjust' AND qty <> 0)",
            name="qty_sign",
        ),
        CheckConstraint("unit_cost IS NULL OR unit_cost >= 0", name="unit_cost_not_negative"),
        Index(
            "ix_stock_movements_store_id_product_id_created_at",
            "store_id",
            "product_id",
            "created_at",
        ),
        Index("ix_stock_movements_ref_type_ref_id", "ref_type", "ref_id"),
        Index("ix_stock_movements_store_id_product_id_seq", "store_id", "product_id", "seq"),
        UniqueConstraint("seq", name="uq_stock_movements_seq"),
    )

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    ref_type: Mapped[str] = mapped_column(String(32), nullable=False)
    ref_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    unit_cost: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StockLevelRow(Base):
    __tablename__ = "stock_levels"
    __table_args__ = (CheckConstraint("reserved >= 0", name="reserved_not_negative"),)

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    )
    on_hand: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False, server_default="0")
    reserved: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StockReservationRow(IdMixin, Base):
    __tablename__ = "stock_reservations"
    __table_args__ = (
        CheckConstraint("qty > 0", name="qty_positive"),
        Index("ix_stock_reservations_store_id_ref_type_ref_id", "store_id", "ref_type", "ref_id"),
        Index(
            "uq_stock_reservations_open_ref_product",
            "store_id",
            "ref_type",
            "ref_id",
            "product_id",
            unique=True,
            postgresql_where=literal_column("released_at IS NULL"),
        ),
    )

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    ref_type: Mapped[str] = mapped_column(String(32), nullable=False)
    ref_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductImportRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "product_imports"

    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    rows: Mapped[int] = mapped_column(Integer, nullable=False)
    created: Mapped[int] = mapped_column(Integer, nullable=False)
    updated: Mapped[int] = mapped_column(Integer, nullable=False)
    opening_lines: Mapped[int] = mapped_column(Integer, nullable=False)


class SupplierRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        Index(
            "uq_suppliers_store_id_lower_name",
            "store_id",
            func.lower(literal_column("name")),
            unique=True,
        ),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ReceiptRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "receipts"
    __table_args__ = (
        UniqueConstraint("store_id", "number"),
        CheckConstraint("status IN ('draft', 'posted', 'reversed')", name="status"),
        CheckConstraint("number > 0", name="number_positive"),
        Index("ix_receipts_store_id_created_at", "store_id", "created_at"),
        Index("ix_receipts_store_id_status", "store_id", "status"),
    )

    number: Mapped[int] = mapped_column(Integer, nullable=False)
    supplier_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    posted_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reverses_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("receipts.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )
    reversed_by_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("receipts.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )
    created_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class ReceiptLineRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "receipt_lines"
    __table_args__ = (
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("unit_cost >= 0", name="unit_cost_not_negative"),
    )

    receipt_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("receipts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_cost: Mapped[int] = mapped_column(BigInteger, nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class StockDocumentRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "stock_documents"
    __table_args__ = (
        CheckConstraint("kind IN ('writeoff', 'adjustment')", name="kind"),
        CheckConstraint(
            "reason IS NULL OR reason IN ('damaged', 'expired', 'lost', 'other')", name="reason"
        ),
        CheckConstraint(
            "(kind = 'writeoff' AND reason IS NOT NULL AND qty < 0)"
            " OR (kind = 'adjustment' AND reason IS NULL AND qty <> 0)",
            name="kind_shape",
        ),
        Index("ix_stock_documents_store_id_created_at", "store_id", "created_at"),
    )

    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class StocktakeRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "stocktakes"
    __table_args__ = (
        UniqueConstraint("store_id", "number"),
        CheckConstraint("status IN ('counting', 'posted', 'cancelled')", name="status"),
        CheckConstraint("scope IN ('all', 'category')", name="scope"),
        CheckConstraint(
            "(scope = 'all' AND category_id IS NULL AND category_name IS NULL)"
            " OR (scope = 'category' AND category_name IS NOT NULL)",
            name="scope_shape",
        ),
        CheckConstraint("number > 0", name="number_positive"),
        Index(
            "uq_stocktakes_store_id_counting",
            "store_id",
            unique=True,
            postgresql_where=literal_column("status = 'counting'"),
        ),
    )

    number: Mapped[int] = mapped_column(Integer, nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    category_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    category_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="counting")
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    posted_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class StocktakeLineRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "stocktake_lines"
    __table_args__ = (
        UniqueConstraint("stocktake_id", "product_id"),
        CheckConstraint("counted IS NULL OR counted >= 0", name="counted_not_negative"),
    )

    stocktake_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("stocktakes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    expected: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    counted: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    counted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    counted_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    on_hand_at_count: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    applied_difference: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    applied_value: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class StockAlertRunRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "stock_alert_runs"
    __table_args__ = (
        Index("ix_stock_alert_runs_store_id_generated_at", "store_id", "generated_at"),
    )

    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    low_count: Mapped[int] = mapped_column(Integer, nullable=False)
    expiring_count: Mapped[int] = mapped_column(Integer, nullable=False)
    summary_sent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_failed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    low: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    expiring: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)


class SaleRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "sales"
    __table_args__ = (
        UniqueConstraint("store_id", "number"),
        UniqueConstraint("store_id", "client_id"),
        CheckConstraint("status IN ('completed', 'voided')", name="status"),
        CheckConstraint("payment_method IN ('cash', 'card', 'split')", name="payment_method"),
        CheckConstraint(
            "cash_tendered IS NULL OR cash_tendered >= 0", name="cash_tendered_not_negative"
        ),
        Index("ix_sales_store_id_shift_id", "store_id", "shift_id"),
        CheckConstraint("number > 0", name="number_positive"),
        CheckConstraint("total >= 0", name="total_not_negative"),
        Index("ix_sales_store_id_completed_at", "store_id", "completed_at"),
        Index(
            "ix_sales_store_id_cashier_id_completed_at", "store_id", "cashier_id", "completed_at"
        ),
    )

    number: Mapped[int] = mapped_column(Integer, nullable=False)
    client_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="completed")
    payment_method: Mapped[str] = mapped_column(String(8), nullable=False)
    total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cashier_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    void_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    shift_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("pos_shifts.id", ondelete="RESTRICT"), nullable=True
    )
    cash_tendered: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class SalePaymentRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "sale_payments"
    __table_args__ = (
        UniqueConstraint("sale_id", "method"),
        CheckConstraint("method IN ('cash', 'card')", name="method"),
        CheckConstraint("amount >= 0", name="amount_not_negative"),
    )

    sale_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    method: Mapped[str] = mapped_column(String(8), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)


class PosShiftRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "pos_shifts"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'closed')", name="status"),
        CheckConstraint("opening_cash >= 0", name="opening_cash_not_negative"),
        CheckConstraint(
            "closing_cash IS NULL OR closing_cash >= 0", name="closing_cash_not_negative"
        ),
        Index(
            "uq_pos_shifts_one_open_per_cashier",
            "store_id",
            "cashier_id",
            unique=True,
            postgresql_where=literal_column("status = 'open'"),
        ),
        Index("ix_pos_shifts_store_id_opened_at", "store_id", "opened_at"),
    )

    cashier_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(8), nullable=False, default="open")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    opening_cash: Mapped[int] = mapped_column(BigInteger, nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    closing_cash: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    expected_cash: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    difference: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class SaleLineRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "sale_lines"
    __table_args__ = (
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_not_negative"),
        CheckConstraint("line_total >= 0", name="line_total_not_negative"),
    )

    sale_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("sales.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_cost: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class SaleReturnRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "sale_returns"
    __table_args__ = (
        UniqueConstraint("store_id", "number"),
        UniqueConstraint("store_id", "client_id"),
        CheckConstraint("refund_method IN ('cash', 'card')", name="refund_method"),
        CheckConstraint("total >= 0", name="total_not_negative"),
        CheckConstraint("number > 0", name="number_positive"),
        Index("ix_sale_returns_store_id_created_at", "store_id", "created_at"),
    )

    number: Mapped[int] = mapped_column(Integer, nullable=False)
    sale_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("sales.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    shift_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("pos_shifts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    cashier_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    client_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    refund_method: Mapped[str] = mapped_column(String(8), nullable=False)
    total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)


class SaleReturnLineRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "sale_return_lines"
    __table_args__ = (
        UniqueConstraint("return_id", "sale_line_id"),
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_not_negative"),
        CheckConstraint("line_total >= 0", name="line_total_not_negative"),
    )

    return_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("sale_returns.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sale_line_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("sale_lines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_cost: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class TelegramBotStatusRow(Base):
    __tablename__ = "telegram_bot_status"

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("stores.id", ondelete="CASCADE"), primary_key=True
    )
    bot_username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    webhook_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TelegramChatRow(StoreScopedMixin, Base):
    __tablename__ = "telegram_chats"
    __table_args__ = (
        PrimaryKeyConstraint("store_id", "telegram_id"),
        Index("ix_telegram_chats_telegram_id", "telegram_id"),
    )

    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    locale: Mapped[str | None] = mapped_column(String(8), nullable=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    state: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class BotCallbackRow(StoreScopedMixin, Base):
    __tablename__ = "bot_callbacks"
    __table_args__ = (Index("ix_bot_callbacks_expires_at", "expires_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TelegramLinkCodeRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "telegram_link_codes"

    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CartRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "carts"
    __table_args__ = (
        UniqueConstraint("store_id", "user_id"),
        CheckConstraint("(user_id IS NULL) <> (guest_token_hash IS NULL)", name="one_owner"),
    )

    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    guest_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)


class CartItemRow(StoreScopedMixin, Base):
    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint("qty > 0", name="qty_positive"),)

    cart_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("carts.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    )
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AddressRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "addresses"
    __table_args__ = (
        CheckConstraint("lat BETWEEN -90 AND 90", name="lat_range"),
        CheckConstraint("lng BETWEEN -180 AND 180", name="lng_range"),
        CheckConstraint("label IS NULL OR label IN ('home', 'work', 'other')", name="label_key"),
        Index(
            "uq_addresses_one_default_per_user",
            "user_id",
            unique=True,
            postgresql_where=literal_column("is_default"),
        ),
    )

    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    lat: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    lng: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    landmark: Mapped[str] = mapped_column(String(200), nullable=False)
    street: Mapped[str | None] = mapped_column(String(200), nullable=True)
    house: Mapped[str | None] = mapped_column(String(40), nullable=True)
    phone: Mapped[str] = mapped_column(String(16), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class DeliveryZoneRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "delivery_zones"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 1 AND 80", name="name_length"),
        CheckConstraint("centre_lat BETWEEN -90 AND 90", name="centre_lat_range"),
        CheckConstraint("centre_lng BETWEEN -180 AND 180", name="centre_lng_range"),
        CheckConstraint("radius_km > 0 AND radius_km <= 50", name="radius_range"),
        CheckConstraint("fee >= 0", name="fee_non_negative"),
        CheckConstraint("free_from IS NULL OR free_from >= 0", name="free_from_non_negative"),
        Index(
            "uq_delivery_zones_store_name",
            "store_id",
            func.lower(literal_column("name")),
            unique=True,
        ),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    centre_lat: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    centre_lng: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    radius_km: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    fee: Mapped[int] = mapped_column(BigInteger, nullable=False)
    free_from: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    yandex_only: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


ORDER_STATUSES = (
    "draft",
    "confirmed",
    "picking",
    "awaiting_customer",
    "packed",
    "out_for_delivery",
    "delivery_failed",
    "delivered",
    "cancelled",
)


class OrderRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("store_id", "number"),
        UniqueConstraint("store_id", "client_id"),
        CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in ORDER_STATUSES) + ")", name="status"
        ),
        CheckConstraint("source IN ('catalog', 'voice', 'text', 'operator')", name="source"),
        CheckConstraint(
            "substitution_policy IN ('call_me', 'best_match', 'no_substitute')",
            name="substitution_policy",
        ),
        CheckConstraint(
            "payment_method IN ('cash', 'transfer', 'click', 'payme')", name="payment_method"
        ),
        CheckConstraint("payment_status IN ('unpaid', 'paid')", name="payment_status"),
        CheckConstraint("number > 0", name="number_positive"),
        CheckConstraint(
            "subtotal >= 0 AND delivery_fee >= 0 AND total >= 0", name="money_not_negative"
        ),
        CheckConstraint("amount_paid >= 0", name="amount_paid_not_negative"),
        CheckConstraint(
            "bag_count IS NULL OR (bag_count >= 1 AND bag_count <= 20)", name="bag_count_range"
        ),
        Index("ix_orders_store_id_customer_id_placed_at", "store_id", "customer_id", "placed_at"),
        Index("ix_orders_store_id_status_placed_at", "store_id", "status", "placed_at"),
    )

    number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    customer_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    substitution_policy: Mapped[str] = mapped_column(String(16), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(16), nullable=False)
    payment_status: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_paid: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )
    address: Mapped[dict] = mapped_column(JSONB, nullable=False)
    delivery_zone_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("delivery_zones.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    delivery_zone_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    subtotal: Mapped[int] = mapped_column(BigInteger, nullable=False)
    delivery_fee: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    client_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    picker_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    picking_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    original_subtotal: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    bag_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    packed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatch_hold: Mapped[str | None] = mapped_column(String(20), nullable=True)
    packed_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class OrderItemRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("requested_qty > 0", name="requested_qty_positive"),
        CheckConstraint(
            "returned_qty = 0 OR (returned_qty > 0 AND returned_qty <= COALESCE(picked_qty, 0))",
            name="returned_qty_range",
        ),
        CheckConstraint("unit_price >= 0 AND line_total >= 0", name="money_not_negative"),
        CheckConstraint("status IN ('pending', 'picked', 'substituted', 'out')", name="status"),
        CheckConstraint(
            "weight_approval IS NULL OR weight_approval IN ('pending', 'approved', 'rejected')",
            name="weight_approval",
        ),
    )

    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name_uz: Mapped[str] = mapped_column(String(200), nullable=False)
    name_ru: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(8), nullable=False)
    step: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    is_weighed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    requested_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    picked_qty: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    returned_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0"), server_default=text("0")
    )
    unit_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    substitute_for: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("order_items.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    weight_approval: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sort: Mapped[int] = mapped_column(Integer, nullable=False)


class OrderEventRow(IdMixin, Base):
    __tablename__ = "order_events"
    __table_args__ = (Index("ix_order_events_store_id_created_at", "store_id", "created_at"),)

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    event: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NotificationRow(IdMixin, Base):
    __tablename__ = "notifications"

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    order_event_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("order_events.id", ondelete="CASCADE"),
        nullable=True,
        unique=True,
    )
    user_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    template_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PickActionRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "pick_actions"
    __table_args__ = (
        UniqueConstraint("store_id", "client_action_id"),
        CheckConstraint("kind IN ('pick', 'unpick', 'out', 'sub')", name="kind"),
    )

    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_item_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("order_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    picker_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    client_action_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SubstitutionRequestRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "substitution_requests"
    __table_args__ = (
        CheckConstraint("kind IN ('overweight', 'substitute')", name="kind"),
        CheckConstraint(
            "kind <> 'substitute' OR (substitute_product_id IS NOT NULL"
            " AND substitute_unit_price IS NOT NULL AND substitute_unit_price >= 0)",
            name="substitute_fields",
        ),
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'expired')", name="status"),
        CheckConstraint("proposed_qty > 0 AND proposed_line_total >= 0", name="proposed_positive"),
        Index(
            "uq_substitution_requests_pending_item",
            "order_item_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_substitution_requests_order_id_status", "order_id", "status"),
    )

    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    order_item_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("order_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    proposed_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    proposed_line_total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    answered_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    substitute_product_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    substitute_unit_price: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class DeliveryRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "deliveries"
    __table_args__ = (
        CheckConstraint("provider IN ('own', 'yandex', 'outside')", name="provider"),
        CheckConstraint(
            "status IN ('assigned', 'picked_up', 'delivered', 'failed', 'cancelled', 'reassigned')",
            name="status",
        ),
        CheckConstraint(
            "problem_reason IS NULL OR problem_reason IN"
            " ('no_answer', 'wrong_address', 'refused', 'other')",
            name="problem_reason",
        ),
        CheckConstraint(
            "(cash_collected IS NULL OR cash_collected >= 0)"
            " AND (cash_expected IS NULL OR cash_expected >= 0)",
            name="cash_non_negative",
        ),
        CheckConstraint(
            "(provider = 'own' AND courier_id IS NOT NULL AND booking = 'manual')"
            " OR (provider = 'yandex' AND courier_id IS NULL AND (tracking_url IS NOT NULL"
            " OR external_id IS NOT NULL OR booking = 'api'))"
            " OR (provider = 'outside' AND courier_id IS NULL AND booking = 'manual'"
            " AND courier_name IS NOT NULL AND courier_phone IS NOT NULL)",
            name="provider_courier",
        ),
        CheckConstraint("fee IS NULL OR fee >= 0", name="fee_non_negative"),
        CheckConstraint("booking IN ('manual', 'api')", name="booking_valid"),
        Index("ix_deliveries_api_active", "store_id", postgresql_where=text("booking = 'api'")),
        Index(
            "uq_deliveries_active_order",
            "order_id",
            unique=True,
            postgresql_where=text("status IN ('assigned', 'picked_up')"),
        ),
        Index("ix_deliveries_courier_id_status", "courier_id", "status"),
    )

    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False, default="own")
    courier_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    tracking_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tracking_notified_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fee: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    booking: Mapped[str] = mapped_column(
        String(10), nullable=False, default="manual", server_default="manual"
    )
    external_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    external_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auto: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    courier_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    courier_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    link_token: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    link_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    assigned_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    picked_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    problem_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    problem_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cash_expected: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    cash_collected: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class PaymentRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("method IN ('cash', 'transfer', 'click', 'payme')", name="method"),
        CheckConstraint("status IN ('received', 'voided')", name="status"),
        CheckConstraint("kind IN ('payment', 'refund')", name="kind"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "status = 'received' OR (voided_at IS NOT NULL AND void_reason IS NOT NULL)",
            name="voided_has_reason",
        ),
        Index("ix_payments_store_id_received_at", "store_id", "received_at"),
    )

    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    delivery_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("deliveries.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    received_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    voided_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False, default="payment", server_default=text("'payment'")
    )


class CashHandoverRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "cash_handovers"
    __table_args__ = (
        UniqueConstraint("store_id", "courier_id", "day"),
        CheckConstraint(
            "expected >= 0 AND received >= 0 AND collected >= 0", name="money_not_negative"
        ),
    )

    courier_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    day: Mapped[date] = mapped_column(Date, nullable=False)
    expected: Mapped[int] = mapped_column(BigInteger, nullable=False)
    collected: Mapped[int] = mapped_column(BigInteger, nullable=False)
    received: Mapped[int] = mapped_column(BigInteger, nullable=False)
    difference: Mapped[int] = mapped_column(BigInteger, nullable=False)
    confirmed_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)


VOICE_STATUSES = (
    "received",
    "transcribed",
    "proposed",
    "needs_operator",
    "confirmed",
    "discarded",
)


class VoiceRequestRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "voice_requests"
    __table_args__ = (
        UniqueConstraint("store_id", "telegram_chat_id", "telegram_message_id"),
        UniqueConstraint("store_id", "user_id", "idempotency_key"),
        CheckConstraint("channel IN ('telegram', 'app')", name="channel"),
        CheckConstraint(
            "(channel = 'telegram' AND telegram_chat_id IS NOT NULL "
            "AND telegram_message_id IS NOT NULL) OR (channel = 'app' AND user_id IS NOT NULL "
            "AND (audio_key IS NOT NULL OR audio_deleted_at IS NOT NULL) "
            "AND duration_seconds IS NOT NULL)",
            name="channel_source",
        ),
        CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in VOICE_STATUSES) + ")", name="status"
        ),
        CheckConstraint("duration_seconds >= 0", name="duration_positive"),
        CheckConstraint("kind IN ('voice', 'text')", name="kind"),
        CheckConstraint(
            "kind <> 'voice' OR channel <> 'telegram' OR (telegram_file_id IS NOT NULL "
            "AND telegram_file_unique_id IS NOT NULL AND duration_seconds IS NOT NULL)",
            name="voice_file",
        ),
        CheckConstraint("size_bytes IS NULL OR size_bytes >= 0", name="size_positive"),
        Index("ix_voice_requests_store_id_status_created_at", "store_id", "status", "created_at"),
        Index(
            "ix_voice_requests_store_id_created_at_audio",
            "store_id",
            "created_at",
            "id",
            postgresql_where=text("audio_key IS NOT NULL"),
        ),
    )

    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, server_default="telegram")
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False, server_default="voice")
    telegram_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    telegram_file_unique_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    audio_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript_language: Mapped[str | None] = mapped_column(String(8), nullable=True)
    parsed: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    operator_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cart_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("carts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    audio_deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sweep_requeued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


PROPOSAL_STATUSES = ("open", "confirmed", "edited", "cancelled", "expired")


class VoiceProposalRow(IdMixin, StoreScopedMixin, Base):
    __tablename__ = "voice_proposals"
    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{s}'" for s in PROPOSAL_STATUSES) + ")", name="status"
        ),
        CheckConstraint("channel IN ('telegram', 'app')", name="channel"),
        Index(
            "uq_voice_proposals_open_customer",
            "store_id",
            "customer_id",
            "channel",
            unique=True,
            postgresql_where=literal_column("status = 'open'"),
        ),
        Index("ix_voice_proposals_store_id_status_expires_at", "store_id", "status", "expires_at"),
    )

    voice_request_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("voice_requests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    lines: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    merged_request_ids: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, server_default="telegram")
    message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    order_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    client_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ClickTransactionRow(StoreScopedMixin, Base):
    __tablename__ = "click_transactions"
    __table_args__ = (
        CheckConstraint("status IN ('prepared', 'completed', 'cancelled')", name="status"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "status <> 'completed' OR payment_id IS NOT NULL", name="completed_has_payment"
        ),
        UniqueConstraint("store_id", "click_trans_id", name="uq_click_transactions_store_trans"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    click_trans_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    click_paydoc_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    payment_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaymeTransactionRow(StoreScopedMixin, Base):
    __tablename__ = "payme_transactions"
    __table_args__ = (
        CheckConstraint("state IN (1, 2, -1, -2)", name="state"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("state <> 2 OR payment_id IS NOT NULL", name="performed_has_payment"),
        UniqueConstraint("store_id", "payme_id", name="uq_payme_transactions_store_payme"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payme_id: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    time: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    state: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    reason: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    create_time: Mapped[int] = mapped_column(BigInteger, nullable=False)
    perform_time: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    cancel_time: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    payment_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    refund_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )


class OrderMessageRow(IdMixin, Base):
    __tablename__ = "order_messages"
    __table_args__ = (
        CheckConstraint("sender IN ('customer', 'store')", name="sender"),
        CheckConstraint("kind IN ('text', 'voice')", name="kind"),
        UniqueConstraint("order_id", "sender_user_id", "client_id"),
        Index(
            "ix_order_messages_store_id_order_id_created_at", "store_id", "order_id", "created_at"
        ),
    )

    store_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("stores.id", ondelete="RESTRICT"), nullable=False
    )
    order_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    sender: Mapped[str] = mapped_column(String(8), nullable=False)
    sender_user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_mime: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    client_id: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
