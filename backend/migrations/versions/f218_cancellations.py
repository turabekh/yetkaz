from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f218"
down_revision: str | Sequence[str] | None = "f217"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "order_items",
        sa.Column(
            "returned_qty",
            sa.Numeric(12, 3),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_order_items_returned_qty_range"),
        "order_items",
        "returned_qty = 0 OR (returned_qty > 0 AND returned_qty <= COALESCE(picked_qty, 0))",
    )
    op.add_column("orders", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("cancelled_by", sa.UUID(as_uuid=False), nullable=True))
    op.add_column("orders", sa.Column("cancel_reason", sa.String(500), nullable=True))
    op.create_foreign_key(
        op.f("fk_orders_cancelled_by_users"),
        "orders",
        "users",
        ["cancelled_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_orders_cancelled_by"), "orders", ["cancelled_by"], unique=False)
    op.add_column(
        "payments",
        sa.Column("kind", sa.String(16), server_default=sa.text("'payment'"), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_payments_kind"), "payments", "kind IN ('payment', 'refund')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_payments_kind"), "payments", type_="check")
    op.drop_column("payments", "kind")
    op.drop_index(op.f("ix_orders_cancelled_by"), table_name="orders")
    op.drop_constraint(op.f("fk_orders_cancelled_by_users"), "orders", type_="foreignkey")
    op.drop_column("orders", "cancel_reason")
    op.drop_column("orders", "cancelled_by")
    op.drop_column("orders", "cancelled_at")
    op.drop_constraint(op.f("ck_order_items_returned_qty_range"), "order_items", type_="check")
    op.drop_column("order_items", "returned_qty")
