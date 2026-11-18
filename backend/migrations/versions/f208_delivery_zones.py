from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f208"
down_revision: str | Sequence[str] | None = "f207"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "delivery_zones",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("centre_lat", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("centre_lng", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("radius_km", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("fee", sa.BigInteger(), nullable=False),
        sa.Column("free_from", sa.BigInteger(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 80", name=op.f("ck_delivery_zones_name_length")
        ),
        sa.CheckConstraint(
            "centre_lat BETWEEN -90 AND 90", name=op.f("ck_delivery_zones_centre_lat_range")
        ),
        sa.CheckConstraint(
            "centre_lng BETWEEN -180 AND 180", name=op.f("ck_delivery_zones_centre_lng_range")
        ),
        sa.CheckConstraint(
            "radius_km > 0 AND radius_km <= 50", name=op.f("ck_delivery_zones_radius_range")
        ),
        sa.CheckConstraint("fee >= 0", name=op.f("ck_delivery_zones_fee_non_negative")),
        sa.CheckConstraint(
            "free_from IS NULL OR free_from >= 0",
            name=op.f("ck_delivery_zones_free_from_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_delivery_zones_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_zones")),
    )
    op.create_index(op.f("ix_delivery_zones_store_id"), "delivery_zones", ["store_id"])
    op.create_index(
        "uq_delivery_zones_store_name",
        "delivery_zones",
        ["store_id", sa.text("lower(name)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("delivery_zones")
