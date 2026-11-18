from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f111"
down_revision: str | Sequence[str] | None = "f110"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PENDING = "status = 'queued' AND dedupe_key IS NOT NULL"


def upgrade() -> None:
    op.add_column("jobs", sa.Column("dedupe_key", sa.String(length=200), nullable=True))
    op.create_index(
        "uq_jobs_store_id_dedupe_key_pending",
        "jobs",
        ["store_id", "dedupe_key"],
        unique=True,
        postgresql_where=sa.text(PENDING),
    )
    op.add_column("users", sa.Column("telegram_id", sa.BigInteger(), nullable=True))
    op.create_index(op.f("ix_users_telegram_id"), "users", ["telegram_id"])
    op.create_table(
        "stock_alert_runs",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("low_count", sa.Integer(), nullable=False),
        sa.Column("expiring_count", sa.Integer(), nullable=False),
        sa.Column("summary_sent", sa.Integer(), nullable=False),
        sa.Column("summary_skipped", sa.Integer(), nullable=False),
        sa.Column("summary_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("low", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("expiring", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_stock_alert_runs_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_alert_runs")),
    )
    op.create_index(op.f("ix_stock_alert_runs_store_id"), "stock_alert_runs", ["store_id"])
    op.create_index(
        "ix_stock_alert_runs_store_id_generated_at",
        "stock_alert_runs",
        ["store_id", "generated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_stock_alert_runs_store_id_generated_at", table_name="stock_alert_runs")
    op.drop_index(op.f("ix_stock_alert_runs_store_id"), table_name="stock_alert_runs")
    op.drop_table("stock_alert_runs")
    op.drop_index(op.f("ix_users_telegram_id"), table_name="users")
    op.drop_column("users", "telegram_id")
    op.drop_index("uq_jobs_store_id_dedupe_key_pending", table_name="jobs")
    op.drop_column("jobs", "dedupe_key")
