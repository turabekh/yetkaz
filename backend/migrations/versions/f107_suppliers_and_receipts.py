from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f107"
down_revision: str | Sequence[str] | None = "f105"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "suppliers",
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_suppliers_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suppliers")),
    )
    op.create_index(op.f("ix_suppliers_store_id"), "suppliers", ["store_id"], unique=False)
    op.create_index(
        "uq_suppliers_store_id_lower_name",
        "suppliers",
        ["store_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "receipts",
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("supplier_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("posted_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("reverses_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("reversed_by_id", sa.UUID(as_uuid=False), nullable=True),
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
            "status IN ('draft', 'posted', 'reversed')", name=op.f("ck_receipts_status")
        ),
        sa.CheckConstraint("number > 0", name=op.f("ck_receipts_number_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_receipts_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["posted_by"],
            ["users.id"],
            name=op.f("fk_receipts_posted_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["reversed_by_id"],
            ["receipts.id"],
            name=op.f("fk_receipts_reversed_by_id_receipts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reverses_id"],
            ["receipts.id"],
            name=op.f("fk_receipts_reverses_id_receipts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_receipts_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_receipts_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_receipts")),
        sa.UniqueConstraint("reversed_by_id", name=op.f("uq_receipts_reversed_by_id")),
        sa.UniqueConstraint("reverses_id", name=op.f("uq_receipts_reverses_id")),
        sa.UniqueConstraint("store_id", "number", name=op.f("uq_receipts_store_id_number")),
    )
    op.create_index(op.f("ix_receipts_created_by"), "receipts", ["created_by"], unique=False)
    op.create_index(op.f("ix_receipts_posted_by"), "receipts", ["posted_by"], unique=False)
    op.create_index(op.f("ix_receipts_store_id"), "receipts", ["store_id"], unique=False)
    op.create_index(
        "ix_receipts_store_id_created_at", "receipts", ["store_id", "created_at"], unique=False
    )
    op.create_index("ix_receipts_store_id_status", "receipts", ["store_id", "status"], unique=False)
    op.create_index(op.f("ix_receipts_supplier_id"), "receipts", ["supplier_id"], unique=False)
    op.create_table(
        "receipt_lines",
        sa.Column("receipt_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("qty", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("unit_cost", sa.BigInteger(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("sort", sa.Integer(), nullable=False),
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
        sa.CheckConstraint("qty > 0", name=op.f("ck_receipt_lines_qty_positive")),
        sa.CheckConstraint("unit_cost >= 0", name=op.f("ck_receipt_lines_unit_cost_not_negative")),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_receipt_lines_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["receipt_id"],
            ["receipts.id"],
            name=op.f("fk_receipt_lines_receipt_id_receipts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_receipt_lines_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_receipt_lines")),
    )
    op.create_index(
        op.f("ix_receipt_lines_product_id"), "receipt_lines", ["product_id"], unique=False
    )
    op.create_index(
        op.f("ix_receipt_lines_receipt_id"), "receipt_lines", ["receipt_id"], unique=False
    )
    op.create_index(op.f("ix_receipt_lines_store_id"), "receipt_lines", ["store_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_receipt_lines_store_id"), table_name="receipt_lines")
    op.drop_index(op.f("ix_receipt_lines_receipt_id"), table_name="receipt_lines")
    op.drop_index(op.f("ix_receipt_lines_product_id"), table_name="receipt_lines")
    op.drop_table("receipt_lines")
    op.drop_index(op.f("ix_receipts_supplier_id"), table_name="receipts")
    op.drop_index("ix_receipts_store_id_status", table_name="receipts")
    op.drop_index("ix_receipts_store_id_created_at", table_name="receipts")
    op.drop_index(op.f("ix_receipts_store_id"), table_name="receipts")
    op.drop_index(op.f("ix_receipts_posted_by"), table_name="receipts")
    op.drop_index(op.f("ix_receipts_created_by"), table_name="receipts")
    op.drop_table("receipts")
    op.drop_index("uq_suppliers_store_id_lower_name", table_name="suppliers")
    op.drop_index(op.f("ix_suppliers_store_id"), table_name="suppliers")
    op.drop_table("suppliers")
