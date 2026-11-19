from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f215"
down_revision: str | Sequence[str] | None = "f214"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("bag_count", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("packed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("packed_by", sa.UUID(as_uuid=False), nullable=True))
    op.create_foreign_key(
        op.f("fk_orders_packed_by_users"),
        "orders",
        "users",
        ["packed_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_orders_packed_by"), "orders", ["packed_by"], unique=False)
    op.create_check_constraint(
        op.f("ck_orders_bag_count_range"),
        "orders",
        "bag_count IS NULL OR (bag_count >= 1 AND bag_count <= 20)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_orders_bag_count_range"), "orders", type_="check")
    op.drop_index(op.f("ix_orders_packed_by"), table_name="orders")
    op.drop_constraint(op.f("fk_orders_packed_by_users"), "orders", type_="foreignkey")
    op.drop_column("orders", "packed_by")
    op.drop_column("orders", "packed_at")
    op.drop_column("orders", "bag_count")
