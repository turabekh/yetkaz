from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f105"
down_revision: str | Sequence[str] | None = "f106"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product_imports",
        sa.Column("user_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("updated", sa.Integer(), nullable=False),
        sa.Column("opening_lines", sa.Integer(), nullable=False),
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
            name=op.f("fk_product_imports_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_product_imports_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_imports")),
    )
    op.create_index(
        op.f("ix_product_imports_store_id"), "product_imports", ["store_id"], unique=False
    )
    op.create_index(
        op.f("ix_product_imports_user_id"), "product_imports", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_product_imports_user_id"), table_name="product_imports")
    op.drop_index(op.f("ix_product_imports_store_id"), table_name="product_imports")
    op.drop_table("product_imports")
