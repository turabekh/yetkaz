from collections.abc import Sequence

from alembic import op

revision: str = "f101"
down_revision: str | Sequence[str] | None = "f016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK = "fk_products_category_id_categories"


def upgrade() -> None:
    op.drop_constraint(FK, "products", type_="foreignkey")
    op.create_foreign_key(
        FK, "products", "categories", ["category_id"], ["id"], ondelete="RESTRICT"
    )


def downgrade() -> None:
    op.drop_constraint(FK, "products", type_="foreignkey")
    op.create_foreign_key(
        FK, "products", "categories", ["category_id"], ["id"], ondelete="SET NULL"
    )
