from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f406"
down_revision: str | Sequence[str] | None = "f405"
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
        "pos_shifts",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("cashier_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opening_cash", sa.BigInteger(), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("closing_cash", sa.BigInteger(), nullable=True),
        sa.Column("expected_cash", sa.BigInteger(), nullable=True),
        sa.Column("difference", sa.BigInteger(), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        *timestamps(),
        sa.CheckConstraint("status IN ('open', 'closed')", name=op.f("ck_pos_shifts_status")),
        sa.CheckConstraint(
            "opening_cash >= 0", name=op.f("ck_pos_shifts_opening_cash_not_negative")
        ),
        sa.CheckConstraint(
            "closing_cash IS NULL OR closing_cash >= 0",
            name=op.f("ck_pos_shifts_closing_cash_not_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_pos_shifts_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cashier_id"],
            ["users.id"],
            name=op.f("fk_pos_shifts_cashier_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["closed_by"],
            ["users.id"],
            name=op.f("fk_pos_shifts_closed_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pos_shifts")),
    )
    op.create_index(op.f("ix_pos_shifts_store_id"), "pos_shifts", ["store_id"])
    op.create_index(op.f("ix_pos_shifts_cashier_id"), "pos_shifts", ["cashier_id"])
    op.create_index(op.f("ix_pos_shifts_closed_by"), "pos_shifts", ["closed_by"])
    op.create_index("ix_pos_shifts_store_id_opened_at", "pos_shifts", ["store_id", "opened_at"])
    op.create_index(
        "uq_pos_shifts_one_open_per_cashier",
        "pos_shifts",
        ["store_id", "cashier_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )
    op.add_column("sales", sa.Column("shift_id", sa.UUID(as_uuid=False), nullable=True))
    op.add_column("sales", sa.Column("cash_tendered", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_sales_shift_id_pos_shifts"),
        "sales",
        "pos_shifts",
        ["shift_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_sales_store_id_shift_id", "sales", ["store_id", "shift_id"])
    op.create_check_constraint(
        op.f("ck_sales_cash_tendered_not_negative"),
        "sales",
        "cash_tendered IS NULL OR cash_tendered >= 0",
    )
    op.drop_constraint(op.f("ck_sales_payment_method"), "sales", type_="check")
    op.create_check_constraint(
        op.f("ck_sales_payment_method"), "sales", "payment_method IN ('cash', 'card', 'split')"
    )
    op.create_table(
        "sale_payments",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("sale_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        *timestamps(),
        sa.CheckConstraint("method IN ('cash', 'card')", name=op.f("ck_sale_payments_method")),
        sa.CheckConstraint("amount >= 0", name=op.f("ck_sale_payments_amount_not_negative")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_sale_payments_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sale_id"],
            ["sales.id"],
            name=op.f("fk_sale_payments_sale_id_sales"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sale_payments")),
        sa.UniqueConstraint("sale_id", "method", name=op.f("uq_sale_payments_sale_id_method")),
    )
    op.create_index(op.f("ix_sale_payments_store_id"), "sale_payments", ["store_id"])
    op.create_index(op.f("ix_sale_payments_sale_id"), "sale_payments", ["sale_id"])
    op.execute(
        "INSERT INTO sale_payments (id, store_id, sale_id, method, amount) "
        "SELECT gen_random_uuid(), store_id, id, payment_method, total FROM sales"
    )
    op.create_table(
        "sale_returns",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("sale_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("shift_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("cashier_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("client_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("refund_method", sa.String(length=8), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        *timestamps(),
        sa.CheckConstraint(
            "refund_method IN ('cash', 'card')", name=op.f("ck_sale_returns_refund_method")
        ),
        sa.CheckConstraint("total >= 0", name=op.f("ck_sale_returns_total_not_negative")),
        sa.CheckConstraint("number > 0", name=op.f("ck_sale_returns_number_positive")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_sale_returns_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sale_id"],
            ["sales.id"],
            name=op.f("fk_sale_returns_sale_id_sales"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["shift_id"],
            ["pos_shifts.id"],
            name=op.f("fk_sale_returns_shift_id_pos_shifts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cashier_id"],
            ["users.id"],
            name=op.f("fk_sale_returns_cashier_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sale_returns")),
        sa.UniqueConstraint("store_id", "number", name=op.f("uq_sale_returns_store_id_number")),
        sa.UniqueConstraint(
            "store_id", "client_id", name=op.f("uq_sale_returns_store_id_client_id")
        ),
    )
    op.create_index(op.f("ix_sale_returns_store_id"), "sale_returns", ["store_id"])
    op.create_index(op.f("ix_sale_returns_sale_id"), "sale_returns", ["sale_id"])
    op.create_index(op.f("ix_sale_returns_shift_id"), "sale_returns", ["shift_id"])
    op.create_index(op.f("ix_sale_returns_cashier_id"), "sale_returns", ["cashier_id"])
    op.create_index(
        "ix_sale_returns_store_id_created_at", "sale_returns", ["store_id", "created_at"]
    )
    op.create_table(
        "sale_return_lines",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("return_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("sale_line_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("qty", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_price", sa.BigInteger(), nullable=False),
        sa.Column("line_total", sa.BigInteger(), nullable=False),
        sa.Column("unit_cost", sa.BigInteger(), nullable=True),
        *timestamps(),
        sa.CheckConstraint("qty > 0", name=op.f("ck_sale_return_lines_qty_positive")),
        sa.CheckConstraint(
            "unit_price >= 0", name=op.f("ck_sale_return_lines_unit_price_not_negative")
        ),
        sa.CheckConstraint(
            "line_total >= 0", name=op.f("ck_sale_return_lines_line_total_not_negative")
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_sale_return_lines_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["return_id"],
            ["sale_returns.id"],
            name=op.f("fk_sale_return_lines_return_id_sale_returns"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sale_line_id"],
            ["sale_lines.id"],
            name=op.f("fk_sale_return_lines_sale_line_id_sale_lines"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_sale_return_lines_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sale_return_lines")),
        sa.UniqueConstraint(
            "return_id", "sale_line_id", name=op.f("uq_sale_return_lines_return_id_sale_line_id")
        ),
    )
    for column in ("store_id", "return_id", "sale_line_id", "product_id"):
        op.create_index(op.f(f"ix_sale_return_lines_{column}"), "sale_return_lines", [column])


def downgrade() -> None:
    op.drop_table("sale_return_lines")
    op.drop_table("sale_returns")
    op.drop_table("sale_payments")
    op.execute("UPDATE sales SET payment_method = 'cash' WHERE payment_method = 'split'")
    op.drop_constraint(op.f("ck_sales_payment_method"), "sales", type_="check")
    op.create_check_constraint(
        op.f("ck_sales_payment_method"), "sales", "payment_method IN ('cash', 'card')"
    )
    op.drop_constraint(op.f("ck_sales_cash_tendered_not_negative"), "sales", type_="check")
    op.drop_index("ix_sales_store_id_shift_id", table_name="sales")
    op.drop_constraint(op.f("fk_sales_shift_id_pos_shifts"), "sales", type_="foreignkey")
    op.drop_column("sales", "cash_tendered")
    op.drop_column("sales", "shift_id")
    op.drop_table("pos_shifts")
