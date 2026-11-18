from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f112"
down_revision: str | Sequence[str] | None = "f111"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "sales",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("client_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("payment_method", sa.String(length=8), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("cashier_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("voided_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("void_reason", sa.String(length=500), nullable=True),
        *timestamps(),
        sa.CheckConstraint("status IN ('completed', 'voided')", name=op.f("ck_sales_status")),
        sa.CheckConstraint(
            "payment_method IN ('cash', 'card')", name=op.f("ck_sales_payment_method")
        ),
        sa.CheckConstraint("number > 0", name=op.f("ck_sales_number_positive")),
        sa.CheckConstraint("total >= 0", name=op.f("ck_sales_total_not_negative")),
        sa.ForeignKeyConstraint(
            ["store_id"], ["stores.id"], name=op.f("fk_sales_store_id_stores"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["cashier_id"],
            ["users.id"],
            name=op.f("fk_sales_cashier_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["voided_by"], ["users.id"], name=op.f("fk_sales_voided_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sales")),
        sa.UniqueConstraint("store_id", "number", name=op.f("uq_sales_store_id_number")),
        sa.UniqueConstraint("store_id", "client_id", name=op.f("uq_sales_store_id_client_id")),
    )
    op.create_index(op.f("ix_sales_store_id"), "sales", ["store_id"])
    op.create_index(op.f("ix_sales_cashier_id"), "sales", ["cashier_id"])
    op.create_index(op.f("ix_sales_voided_by"), "sales", ["voided_by"])
    op.create_index("ix_sales_store_id_completed_at", "sales", ["store_id", "completed_at"])
    op.create_index(
        "ix_sales_store_id_cashier_id_completed_at",
        "sales",
        ["store_id", "cashier_id", "completed_at"],
    )
    op.create_table(
        "sale_lines",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("sale_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("qty", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("unit_price", sa.BigInteger(), nullable=False),
        sa.Column("line_total", sa.BigInteger(), nullable=False),
        sa.Column("unit_cost", sa.BigInteger(), nullable=True),
        sa.Column("sort", sa.Integer(), nullable=False),
        *timestamps(),
        sa.CheckConstraint("qty > 0", name=op.f("ck_sale_lines_qty_positive")),
        sa.CheckConstraint("unit_price >= 0", name=op.f("ck_sale_lines_unit_price_not_negative")),
        sa.CheckConstraint("line_total >= 0", name=op.f("ck_sale_lines_line_total_not_negative")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_sale_lines_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sale_id"], ["sales.id"], name=op.f("fk_sale_lines_sale_id_sales"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_sale_lines_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sale_lines")),
    )
    op.create_index(op.f("ix_sale_lines_store_id"), "sale_lines", ["store_id"])
    op.create_index(op.f("ix_sale_lines_sale_id"), "sale_lines", ["sale_id"])
    op.create_index(op.f("ix_sale_lines_product_id"), "sale_lines", ["product_id"])


def downgrade() -> None:
    op.drop_table("sale_lines")
    op.drop_table("sales")
