from alembic import op

revision = "t004"
down_revision = "t003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_click_transactions_click_trans_id", "click_transactions", type_="unique")
    op.create_unique_constraint(
        "uq_click_transactions_store_trans", "click_transactions", ["store_id", "click_trans_id"]
    )
    op.create_index(
        "ix_click_transactions_click_trans_id", "click_transactions", ["click_trans_id"]
    )
    op.drop_constraint("uq_payme_transactions_payme_id", "payme_transactions", type_="unique")
    op.create_unique_constraint(
        "uq_payme_transactions_store_payme", "payme_transactions", ["store_id", "payme_id"]
    )
    op.create_index("ix_payme_transactions_payme_id", "payme_transactions", ["payme_id"])


def downgrade() -> None:
    op.drop_index("ix_payme_transactions_payme_id", "payme_transactions")
    op.drop_constraint("uq_payme_transactions_store_payme", "payme_transactions", type_="unique")
    op.create_unique_constraint(
        "uq_payme_transactions_payme_id", "payme_transactions", ["payme_id"]
    )
    op.drop_index("ix_click_transactions_click_trans_id", "click_transactions")
    op.drop_constraint("uq_click_transactions_store_trans", "click_transactions", type_="unique")
    op.create_unique_constraint(
        "uq_click_transactions_click_trans_id", "click_transactions", ["click_trans_id"]
    )
