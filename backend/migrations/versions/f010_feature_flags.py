from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f010"
down_revision: str | Sequence[str] | None = "f009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "feature_flags",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_by", sa.UUID(as_uuid=False), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_feature_flags_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_feature_flags_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_feature_flags")),
        sa.UniqueConstraint("store_id", "key", name=op.f("uq_feature_flags_store_id_key")),
    )
    op.create_index(op.f("ix_feature_flags_store_id"), "feature_flags", ["store_id"])
    op.create_index(op.f("ix_feature_flags_updated_by"), "feature_flags", ["updated_by"])


def downgrade() -> None:
    op.drop_index(op.f("ix_feature_flags_updated_by"), table_name="feature_flags")
    op.drop_index(op.f("ix_feature_flags_store_id"), table_name="feature_flags")
    op.drop_table("feature_flags")
