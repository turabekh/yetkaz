from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f102"
down_revision: str | Sequence[str] | None = "f101"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product_aliases",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("text", sa.String(length=200), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source IN ('manual', 'learned')", name=op.f("ck_product_aliases_source")
        ),
        sa.CheckConstraint("hits >= 0", name=op.f("ck_product_aliases_hits_not_negative")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_product_aliases_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_aliases_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_aliases")),
    )
    op.create_index(op.f("ix_product_aliases_store_id"), "product_aliases", ["store_id"])
    op.create_index(op.f("ix_product_aliases_product_id"), "product_aliases", ["product_id"])
    op.create_index(
        "uq_product_aliases_store_id_product_id_lower_text",
        "product_aliases",
        ["store_id", "product_id", sa.text("lower(text)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("product_aliases")
