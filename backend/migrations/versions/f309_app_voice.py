from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f309"
down_revision: str | Sequence[str] | None = "f308"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "voice_requests",
        sa.Column("channel", sa.String(16), nullable=False, server_default="telegram"),
    )
    op.add_column("voice_requests", sa.Column("idempotency_key", sa.String(64), nullable=True))
    op.create_check_constraint(
        op.f("ck_voice_requests_channel"), "voice_requests", "channel IN ('telegram', 'app')"
    )
    op.alter_column("voice_requests", "telegram_chat_id", nullable=True)
    op.alter_column("voice_requests", "telegram_message_id", nullable=True)
    op.create_check_constraint(
        op.f("ck_voice_requests_channel_source"),
        "voice_requests",
        "(channel = 'telegram' AND telegram_chat_id IS NOT NULL "
        "AND telegram_message_id IS NOT NULL) OR (channel = 'app' AND user_id IS NOT NULL "
        "AND audio_key IS NOT NULL AND duration_seconds IS NOT NULL)",
    )
    op.drop_constraint(op.f("ck_voice_requests_voice_file"), "voice_requests", type_="check")
    op.create_check_constraint(
        op.f("ck_voice_requests_voice_file"),
        "voice_requests",
        "kind <> 'voice' OR channel <> 'telegram' OR (telegram_file_id IS NOT NULL "
        "AND telegram_file_unique_id IS NOT NULL AND duration_seconds IS NOT NULL)",
    )
    op.create_unique_constraint(
        op.f("uq_voice_requests_store_id_user_id_idempotency_key"),
        "voice_requests",
        ["store_id", "user_id", "idempotency_key"],
    )
    op.alter_column("voice_proposals", "chat_id", nullable=True)
    op.add_column(
        "voice_proposals",
        sa.Column("channel", sa.String(16), nullable=False, server_default="telegram"),
    )
    op.execute(
        "UPDATE voice_proposals p SET channel = r.channel FROM voice_requests r "
        "WHERE r.id = p.voice_request_id"
    )
    op.create_check_constraint(
        op.f("ck_voice_proposals_channel"), "voice_proposals", "channel IN ('telegram', 'app')"
    )
    op.drop_index("uq_voice_proposals_open_customer", table_name="voice_proposals")
    op.create_index(
        "uq_voice_proposals_open_customer",
        "voice_proposals",
        ["store_id", "customer_id", "channel"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM voice_proposals WHERE voice_request_id IN "
        "(SELECT id FROM voice_requests WHERE channel = 'app')"
    )
    op.execute("DELETE FROM voice_requests WHERE channel = 'app'")
    op.drop_index("uq_voice_proposals_open_customer", table_name="voice_proposals")
    op.create_index(
        "uq_voice_proposals_open_customer",
        "voice_proposals",
        ["store_id", "customer_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )
    op.drop_constraint(op.f("ck_voice_proposals_channel"), "voice_proposals", type_="check")
    op.drop_column("voice_proposals", "channel")
    op.alter_column("voice_proposals", "chat_id", nullable=False)
    op.drop_constraint(
        op.f("uq_voice_requests_store_id_user_id_idempotency_key"), "voice_requests", type_="unique"
    )
    op.drop_constraint(op.f("ck_voice_requests_voice_file"), "voice_requests", type_="check")
    op.create_check_constraint(
        op.f("ck_voice_requests_voice_file"),
        "voice_requests",
        "kind <> 'voice' OR (telegram_file_id IS NOT NULL "
        "AND telegram_file_unique_id IS NOT NULL AND duration_seconds IS NOT NULL)",
    )
    op.drop_constraint(op.f("ck_voice_requests_channel_source"), "voice_requests", type_="check")
    op.alter_column("voice_requests", "telegram_message_id", nullable=False)
    op.alter_column("voice_requests", "telegram_chat_id", nullable=False)
    op.drop_constraint(op.f("ck_voice_requests_channel"), "voice_requests", type_="check")
    op.drop_column("voice_requests", "idempotency_key")
    op.drop_column("voice_requests", "channel")
