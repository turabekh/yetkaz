from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f306"
down_revision: str | Sequence[str] | None = "f305"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "voice_requests", sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("voice_requests", "claimed_at")
