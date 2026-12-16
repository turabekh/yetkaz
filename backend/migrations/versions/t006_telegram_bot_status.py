import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "t006"
down_revision = "t005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_bot_status",
        sa.Column("store_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("bot_username", sa.String(64), nullable=True),
        sa.Column("webhook_url", sa.String(500), nullable=True),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("last_error", sa.String(200), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name="fk_telegram_bot_status_store_id_stores",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("store_id", name="pk_telegram_bot_status"),
    )


def downgrade() -> None:
    op.drop_table("telegram_bot_status")
