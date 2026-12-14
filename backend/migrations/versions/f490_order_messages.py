from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f490"
down_revision: str | Sequence[str] | None = "f406"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "order_messages",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("order_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("sender", sa.String(length=8), nullable=False),
        sa.Column("sender_user_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("audio_key", sa.Text(), nullable=True),
        sa.Column("audio_mime", sa.Text(), nullable=True),
        sa.Column("audio_duration_ms", sa.Integer(), nullable=True),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "sender IN ('customer', 'store')", name=op.f("ck_order_messages_sender")
        ),
        sa.CheckConstraint("kind IN ('text', 'voice')", name=op.f("ck_order_messages_kind")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_order_messages_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_order_messages_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sender_user_id"],
            ["users.id"],
            name=op.f("fk_order_messages_sender_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_messages")),
        sa.UniqueConstraint(
            "order_id",
            "sender_user_id",
            "client_id",
            name=op.f("uq_order_messages_order_id_sender_user_id_client_id"),
        ),
    )
    op.create_index(
        "ix_order_messages_store_id_order_id_created_at",
        "order_messages",
        ["store_id", "order_id", "created_at"],
    )
    op.create_index(op.f("ix_order_messages_sender_user_id"), "order_messages", ["sender_user_id"])


def downgrade() -> None:
    op.drop_table("order_messages")
