from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f404"
down_revision: str | Sequence[str] | None = "f403"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_orders_payment_method"), "orders", type_="check")
    op.create_check_constraint(
        op.f("ck_orders_payment_method"),
        "orders",
        "payment_method IN ('cash', 'transfer', 'click')",
    )
    op.drop_constraint(op.f("ck_payments_method"), "payments", type_="check")
    op.create_check_constraint(
        op.f("ck_payments_method"), "payments", "method IN ('cash', 'transfer', 'click')"
    )
    op.create_table(
        "click_transactions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("click_trans_id", sa.BigInteger(), nullable=False),
        sa.Column("click_paydoc_id", sa.BigInteger(), nullable=True),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("payment_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('prepared', 'completed', 'cancelled')",
            name=op.f("ck_click_transactions_status"),
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_click_transactions_amount_positive")),
        sa.CheckConstraint(
            "status <> 'completed' OR payment_id IS NOT NULL",
            name=op.f("ck_click_transactions_completed_has_payment"),
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_click_transactions_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_click_transactions_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("fk_click_transactions_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_click_transactions")),
        sa.UniqueConstraint("click_trans_id", name=op.f("uq_click_transactions_click_trans_id")),
    )
    op.create_index(op.f("ix_click_transactions_store_id"), "click_transactions", ["store_id"])
    op.create_index(op.f("ix_click_transactions_order_id"), "click_transactions", ["order_id"])
    op.create_index(op.f("ix_click_transactions_payment_id"), "click_transactions", ["payment_id"])


def downgrade() -> None:
    op.drop_table("click_transactions")
    op.execute("DELETE FROM payments WHERE method = 'click'")
    op.drop_constraint(op.f("ck_payments_method"), "payments", type_="check")
    op.create_check_constraint(
        op.f("ck_payments_method"), "payments", "method IN ('cash', 'transfer')"
    )
    op.execute("UPDATE orders SET payment_method = 'transfer' WHERE payment_method = 'click'")
    op.drop_constraint(op.f("ck_orders_payment_method"), "orders", type_="check")
    op.create_check_constraint(
        op.f("ck_orders_payment_method"), "orders", "payment_method IN ('cash', 'transfer')"
    )
