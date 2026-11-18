from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f009"
down_revision: str | Sequence[str] | None = "f008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "config_values",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
            name=op.f("fk_config_values_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_config_values_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_config_values")),
        sa.UniqueConstraint("store_id", "key", name=op.f("uq_config_values_store_id_key")),
    )
    op.create_index(op.f("ix_config_values_store_id"), "config_values", ["store_id"])
    op.create_index(op.f("ix_config_values_updated_by"), "config_values", ["updated_by"])


def downgrade() -> None:
    op.drop_index(op.f("ix_config_values_updated_by"), table_name="config_values")
    op.drop_index(op.f("ix_config_values_store_id"), table_name="config_values")
    op.drop_table("config_values")
