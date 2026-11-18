from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f103"
down_revision: str | Sequence[str] | None = "f102"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product_barcodes",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_product_barcodes_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_barcodes_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_barcodes")),
        sa.UniqueConstraint("store_id", "code", name=op.f("uq_product_barcodes_store_id_code")),
    )
    op.create_index(op.f("ix_product_barcodes_store_id"), "product_barcodes", ["store_id"])
    op.create_index(op.f("ix_product_barcodes_product_id"), "product_barcodes", ["product_id"])


def downgrade() -> None:
    op.drop_table("product_barcodes")
