from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f106"
down_revision: str | Sequence[str] | None = "f104"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APPEND_ONLY_FUNCTION = """
CREATE FUNCTION stock_movements_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'stock_movements is append-only' USING ERRCODE = 'restrict_violation';
END;
$$
"""

APPEND_ONLY_TRIGGER = """
CREATE TRIGGER stock_movements_append_only
BEFORE UPDATE OR DELETE ON stock_movements
FOR EACH ROW EXECUTE FUNCTION stock_movements_append_only()
"""

TRUNCATE_TRIGGER = """
CREATE TRIGGER stock_movements_no_truncate
BEFORE TRUNCATE ON stock_movements
FOR EACH STATEMENT EXECUTE FUNCTION stock_movements_append_only()
"""


def created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("ref_type", sa.String(length=32), nullable=False),
        sa.Column("ref_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("unit_cost", sa.BigInteger(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("user_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        created_at(),
        sa.CheckConstraint(
            "type IN ('receipt', 'sale_online', 'sale_instore', 'writeoff', 'return', 'adjust')",
            name=op.f("ck_stock_movements_type"),
        ),
        sa.CheckConstraint(
            "(type IN ('receipt', 'return') AND qty > 0)"
            " OR (type IN ('sale_online', 'sale_instore', 'writeoff') AND qty < 0)"
            " OR (type = 'adjust' AND qty <> 0)",
            name=op.f("ck_stock_movements_qty_sign"),
        ),
        sa.CheckConstraint(
            "unit_cost IS NULL OR unit_cost >= 0",
            name=op.f("ck_stock_movements_unit_cost_not_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_stock_movements_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_stock_movements_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_stock_movements_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_movements")),
    )
    op.create_index(
        "ix_stock_movements_store_id_product_id_created_at",
        "stock_movements",
        ["store_id", "product_id", "created_at"],
    )
    op.create_index("ix_stock_movements_ref_type_ref_id", "stock_movements", ["ref_type", "ref_id"])
    op.create_index(op.f("ix_stock_movements_product_id"), "stock_movements", ["product_id"])
    op.create_index(op.f("ix_stock_movements_user_id"), "stock_movements", ["user_id"])
    op.execute(APPEND_ONLY_FUNCTION)
    op.execute(APPEND_ONLY_TRIGGER)
    op.execute(TRUNCATE_TRIGGER)

    op.create_table(
        "stock_levels",
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("on_hand", sa.Numeric(12, 3), server_default="0", nullable=False),
        sa.Column("reserved", sa.Numeric(12, 3), server_default="0", nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("reserved >= 0", name=op.f("ck_stock_levels_reserved_not_negative")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_stock_levels_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_stock_levels_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("store_id", "product_id", name=op.f("pk_stock_levels")),
    )
    op.create_index(op.f("ix_stock_levels_product_id"), "stock_levels", ["product_id"])

    op.create_table(
        "stock_reservations",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("ref_type", sa.String(length=32), nullable=False),
        sa.Column("ref_id", sa.UUID(as_uuid=False), nullable=False),
        created_at(),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("qty > 0", name=op.f("ck_stock_reservations_qty_positive")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_stock_reservations_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_stock_reservations_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_reservations")),
    )
    op.create_index(
        "ix_stock_reservations_store_id_ref_type_ref_id",
        "stock_reservations",
        ["store_id", "ref_type", "ref_id"],
    )
    op.create_index(op.f("ix_stock_reservations_product_id"), "stock_reservations", ["product_id"])
    op.create_index(
        "uq_stock_reservations_open_ref_product",
        "stock_reservations",
        ["store_id", "ref_type", "ref_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("released_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("stock_reservations")
    op.drop_table("stock_levels")
    op.drop_table("stock_movements")
    op.execute("DROP FUNCTION IF EXISTS stock_movements_append_only()")
