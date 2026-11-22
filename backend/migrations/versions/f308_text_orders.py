from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f308"
down_revision: str | Sequence[str] | None = "f307"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "voice_requests",
        sa.Column("kind", sa.String(8), nullable=False, server_default="voice"),
    )
    op.create_check_constraint(
        op.f("ck_voice_requests_kind"), "voice_requests", "kind IN ('voice', 'text')"
    )
    op.alter_column("voice_requests", "telegram_file_id", nullable=True)
    op.alter_column("voice_requests", "telegram_file_unique_id", nullable=True)
    op.alter_column("voice_requests", "duration_seconds", nullable=True)
    op.create_check_constraint(
        op.f("ck_voice_requests_voice_file"),
        "voice_requests",
        "kind <> 'voice' OR (telegram_file_id IS NOT NULL "
        "AND telegram_file_unique_id IS NOT NULL AND duration_seconds IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_voice_requests_voice_file"), "voice_requests", type_="check")
    op.execute(
        "UPDATE voice_requests SET telegram_file_id = '', telegram_file_unique_id = '', "
        "duration_seconds = 0 WHERE kind = 'text'"
    )
    op.alter_column("voice_requests", "duration_seconds", nullable=False)
    op.alter_column("voice_requests", "telegram_file_unique_id", nullable=False)
    op.alter_column("voice_requests", "telegram_file_id", nullable=False)
    op.drop_constraint(op.f("ck_voice_requests_kind"), "voice_requests", type_="check")
    op.drop_column("voice_requests", "kind")
