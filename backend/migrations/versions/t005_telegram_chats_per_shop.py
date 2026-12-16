from alembic import op

revision = "t005"
down_revision = "t004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("pk_telegram_chats", "telegram_chats", type_="primary")
    op.create_primary_key("pk_telegram_chats", "telegram_chats", ["store_id", "telegram_id"])
    op.create_index("ix_telegram_chats_telegram_id", "telegram_chats", ["telegram_id"])


def downgrade() -> None:
    op.drop_index("ix_telegram_chats_telegram_id", "telegram_chats")
    op.drop_constraint("pk_telegram_chats", "telegram_chats", type_="primary")
    op.create_primary_key("pk_telegram_chats", "telegram_chats", ["telegram_id"])
