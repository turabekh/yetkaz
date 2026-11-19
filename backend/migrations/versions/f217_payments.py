from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f217"
down_revision: str | Sequence[str] | None = "f216"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def timestamps() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("amount_paid", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_orders_amount_paid_not_negative"), "orders", "amount_paid >= 0"
    )
    op.create_table(
        "payments",
        sa.Column("order_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("delivery_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("received_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("voided_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("void_reason", sa.String(length=500), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        *timestamps(),
        sa.CheckConstraint("method IN ('cash', 'transfer')", name=op.f("ck_payments_method")),
        sa.CheckConstraint("status IN ('received', 'voided')", name=op.f("ck_payments_status")),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payments_amount_positive")),
        sa.CheckConstraint(
            "status = 'received' OR (voided_at IS NOT NULL AND void_reason IS NOT NULL)",
            name=op.f("ck_payments_voided_has_reason"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_payments_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["delivery_id"],
            ["deliveries.id"],
            name=op.f("fk_payments_delivery_id_deliveries"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["received_by"],
            ["users.id"],
            name=op.f("fk_payments_received_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["voided_by"],
            ["users.id"],
            name=op.f("fk_payments_voided_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_payments_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
    )
    for column in ("order_id", "delivery_id", "received_by", "voided_by", "store_id"):
        op.create_index(op.f(f"ix_payments_{column}"), "payments", [column], unique=False)
    op.create_index(
        "ix_payments_store_id_received_at", "payments", ["store_id", "received_at"], unique=False
    )
    op.create_table(
        "cash_handovers",
        sa.Column("courier_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("expected", sa.BigInteger(), nullable=False),
        sa.Column("collected", sa.BigInteger(), nullable=False),
        sa.Column("received", sa.BigInteger(), nullable=False),
        sa.Column("difference", sa.BigInteger(), nullable=False),
        sa.Column("confirmed_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        *timestamps(),
        sa.CheckConstraint(
            "expected >= 0 AND received >= 0 AND collected >= 0",
            name=op.f("ck_cash_handovers_money_not_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["courier_id"],
            ["users.id"],
            name=op.f("fk_cash_handovers_courier_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"],
            ["users.id"],
            name=op.f("fk_cash_handovers_confirmed_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_cash_handovers_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cash_handovers")),
        sa.UniqueConstraint(
            "store_id", "courier_id", "day", name=op.f("uq_cash_handovers_store_id_courier_id_day")
        ),
    )
    for column in ("courier_id", "confirmed_by", "store_id"):
        op.create_index(
            op.f(f"ix_cash_handovers_{column}"), "cash_handovers", [column], unique=False
        )


def downgrade() -> None:
    op.drop_table("cash_handovers")
    op.drop_table("payments")
    op.drop_constraint(op.f("ck_orders_amount_paid_not_negative"), "orders", type_="check")
    op.drop_column("orders", "amount_paid")
