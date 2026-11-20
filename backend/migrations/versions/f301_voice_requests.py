from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f301"
down_revision: str | Sequence[str] | None = "f220"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = "'received', 'transcribed', 'proposed', 'needs_operator', 'confirmed', 'discarded'"


def upgrade() -> None:
    op.create_table(
        "voice_requests",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("user_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("telegram_chat_id", sa.BigInteger(), nullable=False),
        sa.Column("telegram_message_id", sa.BigInteger(), nullable=False),
        sa.Column("telegram_file_id", sa.String(255), nullable=False),
        sa.Column("telegram_file_unique_id", sa.String(128), nullable=False),
        sa.Column("audio_key", sa.String(255), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("mime_type", sa.String(64), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("provider", sa.String(32), nullable=True),
        sa.Column("transcript", sa.Text(), nullable=True),
        sa.Column("transcript_language", sa.String(8), nullable=True),
        sa.Column("parsed", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column("operator_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("cart_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(f"status IN ({STATUSES})", name=op.f("ck_voice_requests_status")),
        sa.CheckConstraint(
            "duration_seconds >= 0", name=op.f("ck_voice_requests_duration_positive")
        ),
        sa.CheckConstraint(
            "size_bytes IS NULL OR size_bytes >= 0", name=op.f("ck_voice_requests_size_positive")
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_voice_requests_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_voice_requests_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["users.id"],
            name=op.f("fk_voice_requests_operator_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["cart_id"],
            ["carts.id"],
            name=op.f("fk_voice_requests_cart_id_carts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voice_requests")),
        sa.UniqueConstraint(
            "store_id",
            "telegram_chat_id",
            "telegram_message_id",
            name=op.f("uq_voice_requests_store_id_telegram_chat_id_telegram_message_id"),
        ),
    )
    for column in ("store_id", "user_id", "operator_id", "cart_id"):
        op.create_index(op.f(f"ix_voice_requests_{column}"), "voice_requests", [column])
    op.create_index(
        "ix_voice_requests_store_id_status_created_at",
        "voice_requests",
        ["store_id", "status", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("voice_requests")
