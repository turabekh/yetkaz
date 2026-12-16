from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "t003"
down_revision: str | Sequence[str] | None = "t002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "store_brand",
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("logo_key", sa.String(length=255), nullable=True),
        sa.Column("logo_version", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_store_brand_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("store_id", name=op.f("pk_store_brand")),
        sa.CheckConstraint("logo_version >= 0", name=op.f("ck_store_brand_logo_version")),
    )


def downgrade() -> None:
    op.drop_table("store_brand")
