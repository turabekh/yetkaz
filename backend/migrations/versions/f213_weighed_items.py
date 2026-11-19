from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f213"
down_revision: str | Sequence[str] | None = "f212"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("original_subtotal", sa.BigInteger(), nullable=True))
    op.execute("UPDATE orders SET original_subtotal = subtotal WHERE original_subtotal IS NULL")
    op.add_column("order_items", sa.Column("weight_approval", sa.String(length=16), nullable=True))
    op.create_check_constraint(
        op.f("ck_order_items_weight_approval"),
        "order_items",
        "weight_approval IS NULL OR weight_approval IN ('pending', 'approved', 'rejected')",
    )
    op.create_table(
        "substitution_requests",
        sa.Column("order_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("order_item_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("proposed_qty", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("proposed_line_total", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("answered_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('overweight')", name=op.f("ck_substitution_requests_kind")),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired')",
            name=op.f("ck_substitution_requests_status"),
        ),
        sa.CheckConstraint(
            "proposed_qty > 0 AND proposed_line_total >= 0",
            name=op.f("ck_substitution_requests_proposed_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_substitution_requests_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["order_item_id"],
            ["order_items.id"],
            name=op.f("fk_substitution_requests_order_item_id_order_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_substitution_requests_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["answered_by"],
            ["users.id"],
            name=op.f("fk_substitution_requests_answered_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_substitution_requests_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_substitution_requests")),
    )
    op.create_index(
        "uq_substitution_requests_pending_item",
        "substitution_requests",
        ["order_item_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "ix_substitution_requests_order_id_status",
        "substitution_requests",
        ["order_id", "status"],
        unique=False,
    )
    for column in ("order_item_id", "created_by", "answered_by", "store_id"):
        op.create_index(
            op.f(f"ix_substitution_requests_{column}"),
            "substitution_requests",
            [column],
            unique=False,
        )


def downgrade() -> None:
    op.drop_table("substitution_requests")
    op.drop_constraint(op.f("ck_order_items_weight_approval"), "order_items", type_="check")
    op.drop_column("order_items", "weight_approval")
    op.drop_column("orders", "original_subtotal")
