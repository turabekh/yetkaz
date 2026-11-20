from collections.abc import Sequence

from alembic import op

revision: str = "f220"
down_revision: str | Sequence[str] | None = "f218"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_order_events_store_id_created_at",
        "order_events",
        ["store_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_order_events_store_id_created_at", table_name="order_events")
