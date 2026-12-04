from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f405"
down_revision: str | Sequence[str] | None = "f404"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_orders_payment_method"), "orders", type_="check")
    op.create_check_constraint(
        op.f("ck_orders_payment_method"),
        "orders",
        "payment_method IN ('cash', 'transfer', 'click', 'payme')",
    )
    op.drop_constraint(op.f("ck_payments_method"), "payments", type_="check")
    op.create_check_constraint(
        op.f("ck_payments_method"), "payments", "method IN ('cash', 'transfer', 'click', 'payme')"
    )
    op.create_table(
        "payme_transactions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("payme_id", sa.String(length=24), nullable=False),
        sa.Column("time", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.SmallInteger(), nullable=False),
        sa.Column("reason", sa.SmallInteger(), nullable=True),
        sa.Column("create_time", sa.BigInteger(), nullable=False),
        sa.Column("perform_time", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("cancel_time", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("payment_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("refund_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("state IN (1, 2, -1, -2)", name=op.f("ck_payme_transactions_state")),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payme_transactions_amount_positive")),
        sa.CheckConstraint(
            "state <> 2 OR payment_id IS NOT NULL",
            name=op.f("ck_payme_transactions_performed_has_payment"),
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_payme_transactions_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_payme_transactions_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("fk_payme_transactions_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["refund_id"],
            ["payments.id"],
            name=op.f("fk_payme_transactions_refund_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payme_transactions")),
        sa.UniqueConstraint("payme_id", name=op.f("uq_payme_transactions_payme_id")),
    )
    for column in ("store_id", "order_id", "payment_id", "refund_id", "time"):
        op.create_index(op.f(f"ix_payme_transactions_{column}"), "payme_transactions", [column])


def downgrade() -> None:
    op.drop_table("payme_transactions")
    op.execute("DELETE FROM payments WHERE method = 'payme'")
    op.drop_constraint(op.f("ck_payments_method"), "payments", type_="check")
    op.create_check_constraint(
        op.f("ck_payments_method"), "payments", "method IN ('cash', 'transfer', 'click')"
    )
    op.execute("UPDATE orders SET payment_method = 'transfer' WHERE payment_method = 'payme'")
    op.drop_constraint(op.f("ck_orders_payment_method"), "orders", type_="check")
    op.create_check_constraint(
        op.f("ck_orders_payment_method"),
        "orders",
        "payment_method IN ('cash', 'transfer', 'click')",
    )
