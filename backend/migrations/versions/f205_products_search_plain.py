from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f205"
down_revision: str | Sequence[str] | None = "f203"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEARCH_PLAIN = f"replace(search_text, '{chr(0x02BB)}', '')"


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column("search_plain", sa.Text(), sa.Computed(SEARCH_PLAIN, persisted=True)),
    )
    op.create_index(
        "ix_products_search_plain_trgm",
        "products",
        ["search_plain"],
        postgresql_using="gin",
        postgresql_ops={"search_plain": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_products_search_plain_trgm", table_name="products")
    op.drop_column("products", "search_plain")
