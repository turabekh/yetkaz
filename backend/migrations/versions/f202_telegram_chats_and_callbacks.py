from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f202"
down_revision: str | Sequence[str] | None = "f201"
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
        "telegram_chats",
        sa.Column("telegram_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("locale", sa.String(length=8), nullable=True),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.UUID(as_uuid=False), nullable=True),
        *timestamps(),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_telegram_chats_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_telegram_chats_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("telegram_id", name=op.f("pk_telegram_chats")),
    )
    op.create_index(op.f("ix_telegram_chats_store_id"), "telegram_chats", ["store_id"])
    op.create_table(
        "bot_callbacks",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        *timestamps(),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_bot_callbacks_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bot_callbacks")),
    )
    op.create_index(op.f("ix_bot_callbacks_store_id"), "bot_callbacks", ["store_id"])
    op.create_index(op.f("ix_bot_callbacks_expires_at"), "bot_callbacks", ["expires_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_bot_callbacks_expires_at"), table_name="bot_callbacks")
    op.drop_index(op.f("ix_bot_callbacks_store_id"), table_name="bot_callbacks")
    op.drop_table("bot_callbacks")
    op.drop_index(op.f("ix_telegram_chats_store_id"), table_name="telegram_chats")
    op.drop_table("telegram_chats")
