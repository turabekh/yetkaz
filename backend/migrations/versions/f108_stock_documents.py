from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f108"
down_revision: str | Sequence[str] | None = "f107"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stock_documents",
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("qty", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('writeoff', 'adjustment')", name=op.f("ck_stock_documents_kind")
        ),
        sa.CheckConstraint(
            "reason IS NULL OR reason IN ('damaged', 'expired', 'lost', 'other')",
            name=op.f("ck_stock_documents_reason"),
        ),
        sa.CheckConstraint(
            "(kind = 'writeoff' AND reason IS NOT NULL AND qty < 0)"
            " OR (kind = 'adjustment' AND reason IS NULL AND qty <> 0)",
            name=op.f("ck_stock_documents_kind_shape"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_stock_documents_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_stock_documents_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_stock_documents_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_documents")),
    )
    op.create_index(
        op.f("ix_stock_documents_created_by"), "stock_documents", ["created_by"], unique=False
    )
    op.create_index(
        op.f("ix_stock_documents_product_id"), "stock_documents", ["product_id"], unique=False
    )
    op.create_index(
        op.f("ix_stock_documents_store_id"), "stock_documents", ["store_id"], unique=False
    )
    op.create_index(
        "ix_stock_documents_store_id_created_at",
        "stock_documents",
        ["store_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_stock_documents_store_id_created_at", table_name="stock_documents")
    op.drop_index(op.f("ix_stock_documents_store_id"), table_name="stock_documents")
    op.drop_index(op.f("ix_stock_documents_product_id"), table_name="stock_documents")
    op.drop_index(op.f("ix_stock_documents_created_by"), table_name="stock_documents")
    op.drop_table("stock_documents")
