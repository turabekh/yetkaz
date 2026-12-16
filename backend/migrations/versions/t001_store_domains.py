from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "t001"
down_revision: str | Sequence[str] | None = "f491"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "stores",
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.create_table(
        "store_domains",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("host", sa.String(length=253), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_store_domains_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_store_domains")),
        sa.UniqueConstraint("host", name=op.f("uq_store_domains_host")),
        sa.CheckConstraint("host = lower(host) AND host <> ''", name=op.f("ck_store_domains_host")),
    )
    op.create_index(op.f("ix_store_domains_store_id"), "store_domains", ["store_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_store_domains_store_id"), table_name="store_domains")
    op.drop_table("store_domains")
    op.drop_column("stores", "active")
