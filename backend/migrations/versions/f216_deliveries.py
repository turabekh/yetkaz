from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f216"
down_revision: str | Sequence[str] | None = "f215"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "deliveries",
        sa.Column("order_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("courier_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("assigned_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("picked_up_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("problem_reason", sa.String(length=16), nullable=True),
        sa.Column("problem_note", sa.String(length=500), nullable=True),
        sa.Column("cash_expected", sa.BigInteger(), nullable=True),
        sa.Column("cash_collected", sa.BigInteger(), nullable=True),
        sa.Column("telegram_chat_id", sa.BigInteger(), nullable=True),
        sa.Column("telegram_message_id", sa.BigInteger(), nullable=True),
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "problem_reason IS NULL OR problem_reason IN"
            " ('no_answer', 'wrong_address', 'refused', 'other')",
            name=op.f("ck_deliveries_problem_reason"),
        ),
        sa.CheckConstraint("provider IN ('own', 'yandex')", name=op.f("ck_deliveries_provider")),
        sa.CheckConstraint(
            "status IN ('assigned', 'picked_up', 'delivered', 'failed', 'cancelled', 'reassigned')",
            name=op.f("ck_deliveries_status"),
        ),
        sa.CheckConstraint(
            "(cash_collected IS NULL OR cash_collected >= 0)"
            " AND (cash_expected IS NULL OR cash_expected >= 0)",
            name=op.f("ck_deliveries_cash_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by"],
            ["users.id"],
            name=op.f("fk_deliveries_assigned_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["courier_id"],
            ["users.id"],
            name=op.f("fk_deliveries_courier_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_deliveries_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_deliveries_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deliveries")),
    )
    op.create_index(op.f("ix_deliveries_assigned_by"), "deliveries", ["assigned_by"], unique=False)
    op.create_index(
        "ix_deliveries_courier_id_status", "deliveries", ["courier_id", "status"], unique=False
    )
    op.create_index(op.f("ix_deliveries_order_id"), "deliveries", ["order_id"], unique=False)
    op.create_index(op.f("ix_deliveries_store_id"), "deliveries", ["store_id"], unique=False)
    op.create_index(
        "uq_deliveries_active_order",
        "deliveries",
        ["order_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('assigned', 'picked_up')"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_deliveries_active_order",
        table_name="deliveries",
        postgresql_where=sa.text("status IN ('assigned', 'picked_up')"),
    )
    op.drop_index(op.f("ix_deliveries_store_id"), table_name="deliveries")
    op.drop_index(op.f("ix_deliveries_order_id"), table_name="deliveries")
    op.drop_index("ix_deliveries_courier_id_status", table_name="deliveries")
    op.drop_index(op.f("ix_deliveries_assigned_by"), table_name="deliveries")
    op.drop_table("deliveries")
