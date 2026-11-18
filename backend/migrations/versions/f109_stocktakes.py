from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f109"
down_revision: str | Sequence[str] | None = "f108"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stocktakes",
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("category_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("category_name", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("posted_by", sa.UUID(as_uuid=False), nullable=True),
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
            "(scope = 'all' AND category_id IS NULL AND category_name IS NULL)"
            " OR (scope = 'category' AND category_name IS NOT NULL)",
            name=op.f("ck_stocktakes_scope_shape"),
        ),
        sa.CheckConstraint("scope IN ('all', 'category')", name=op.f("ck_stocktakes_scope")),
        sa.CheckConstraint(
            "status IN ('counting', 'posted', 'cancelled')", name=op.f("ck_stocktakes_status")
        ),
        sa.CheckConstraint("number > 0", name=op.f("ck_stocktakes_number_positive")),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_stocktakes_category_id_categories"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["posted_by"],
            ["users.id"],
            name=op.f("fk_stocktakes_posted_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["started_by"],
            ["users.id"],
            name=op.f("fk_stocktakes_started_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_stocktakes_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stocktakes")),
        sa.UniqueConstraint("store_id", "number", name=op.f("uq_stocktakes_store_id_number")),
    )
    op.create_index(op.f("ix_stocktakes_category_id"), "stocktakes", ["category_id"], unique=False)
    op.create_index(op.f("ix_stocktakes_posted_by"), "stocktakes", ["posted_by"], unique=False)
    op.create_index(op.f("ix_stocktakes_started_by"), "stocktakes", ["started_by"], unique=False)
    op.create_index(op.f("ix_stocktakes_store_id"), "stocktakes", ["store_id"], unique=False)
    op.create_index(
        "uq_stocktakes_store_id_counting",
        "stocktakes",
        ["store_id"],
        unique=True,
        postgresql_where=sa.text("status = 'counting'"),
    )
    op.create_table(
        "stocktake_lines",
        sa.Column("stocktake_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("product_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("expected", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("counted", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("counted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("counted_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("on_hand_at_count", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("applied_difference", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("applied_value", sa.BigInteger(), nullable=True),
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
            "counted IS NULL OR counted >= 0", name=op.f("ck_stocktake_lines_counted_not_negative")
        ),
        sa.ForeignKeyConstraint(
            ["counted_by"],
            ["users.id"],
            name=op.f("fk_stocktake_lines_counted_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_stocktake_lines_product_id_products"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["stocktake_id"],
            ["stocktakes.id"],
            name=op.f("fk_stocktake_lines_stocktake_id_stocktakes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_stocktake_lines_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stocktake_lines")),
        sa.UniqueConstraint(
            "stocktake_id", "product_id", name=op.f("uq_stocktake_lines_stocktake_id_product_id")
        ),
    )
    op.create_index(
        op.f("ix_stocktake_lines_counted_by"), "stocktake_lines", ["counted_by"], unique=False
    )
    op.create_index(
        op.f("ix_stocktake_lines_product_id"), "stocktake_lines", ["product_id"], unique=False
    )
    op.create_index(
        op.f("ix_stocktake_lines_stocktake_id"), "stocktake_lines", ["stocktake_id"], unique=False
    )
    op.create_index(
        op.f("ix_stocktake_lines_store_id"), "stocktake_lines", ["store_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_stocktake_lines_store_id"), table_name="stocktake_lines")
    op.drop_index(op.f("ix_stocktake_lines_stocktake_id"), table_name="stocktake_lines")
    op.drop_index(op.f("ix_stocktake_lines_product_id"), table_name="stocktake_lines")
    op.drop_index(op.f("ix_stocktake_lines_counted_by"), table_name="stocktake_lines")
    op.drop_table("stocktake_lines")
    op.drop_index(
        "uq_stocktakes_store_id_counting",
        table_name="stocktakes",
        postgresql_where=sa.text("status = 'counting'"),
    )
    op.drop_index(op.f("ix_stocktakes_store_id"), table_name="stocktakes")
    op.drop_index(op.f("ix_stocktakes_started_by"), table_name="stocktakes")
    op.drop_index(op.f("ix_stocktakes_posted_by"), table_name="stocktakes")
    op.drop_index(op.f("ix_stocktakes_category_id"), table_name="stocktakes")
    op.drop_table("stocktakes")
