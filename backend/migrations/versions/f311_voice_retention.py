from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f311"
down_revision: str | Sequence[str] | None = "f309"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_SOURCE = (
    "(channel = 'telegram' AND telegram_chat_id IS NOT NULL "
    "AND telegram_message_id IS NOT NULL) OR (channel = 'app' AND user_id IS NOT NULL "
    "AND audio_key IS NOT NULL AND duration_seconds IS NOT NULL)"
)
NEW_SOURCE = (
    "(channel = 'telegram' AND telegram_chat_id IS NOT NULL "
    "AND telegram_message_id IS NOT NULL) OR (channel = 'app' AND user_id IS NOT NULL "
    "AND (audio_key IS NOT NULL OR audio_deleted_at IS NOT NULL) "
    "AND duration_seconds IS NOT NULL)"
)


def upgrade() -> None:
    op.add_column(
        "voice_requests", sa.Column("audio_deleted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "voice_requests", sa.Column("sweep_requeued_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.drop_constraint(op.f("ck_voice_requests_channel_source"), "voice_requests", type_="check")
    op.create_check_constraint(
        op.f("ck_voice_requests_channel_source"), "voice_requests", NEW_SOURCE
    )
    op.create_index(
        "ix_voice_requests_store_id_created_at_audio",
        "voice_requests",
        ["store_id", "created_at", "id"],
        postgresql_where=sa.text("audio_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_voice_requests_store_id_created_at_audio", table_name="voice_requests")
    op.execute(
        "DELETE FROM voice_proposals WHERE voice_request_id IN (SELECT id FROM voice_requests "
        "WHERE channel = 'app' AND audio_key IS NULL)"
    )
    op.execute("DELETE FROM voice_requests WHERE channel = 'app' AND audio_key IS NULL")
    op.drop_constraint(op.f("ck_voice_requests_channel_source"), "voice_requests", type_="check")
    op.create_check_constraint(
        op.f("ck_voice_requests_channel_source"), "voice_requests", OLD_SOURCE
    )
    op.drop_column("voice_requests", "sweep_requeued_at")
    op.drop_column("voice_requests", "audio_deleted_at")
