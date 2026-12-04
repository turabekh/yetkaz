from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f403"
down_revision: str | Sequence[str] | None = "f402"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("courier_on_shift", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "deliveries",
        sa.Column("auto", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("orders", sa.Column("dispatch_hold", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "dispatch_hold")
    op.drop_column("deliveries", "auto")
    op.drop_column("users", "courier_on_shift")
