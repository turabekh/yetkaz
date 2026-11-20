from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f307"
down_revision: str | Sequence[str] | None = "f306"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_aliases", sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        "ix_product_aliases_store_id_last_used_at", "product_aliases", ["store_id", "last_used_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_product_aliases_store_id_last_used_at", table_name="product_aliases")
    op.drop_column("product_aliases", "last_used_at")
