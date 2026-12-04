from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f402"
down_revision: str | Sequence[str] | None = "f401"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "deliveries",
        sa.Column("booking", sa.String(10), nullable=False, server_default="manual"),
    )
    op.add_column("deliveries", sa.Column("external_status", sa.String(40), nullable=True))
    op.add_column("deliveries", sa.Column("external_version", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_deliveries_booking_valid"), "deliveries", "booking IN ('manual', 'api')"
    )
    op.drop_constraint(op.f("ck_deliveries_provider_courier"), "deliveries", type_="check")
    op.create_check_constraint(
        op.f("ck_deliveries_provider_courier"),
        "deliveries",
        "(provider = 'own' AND courier_id IS NOT NULL AND booking = 'manual')"
        " OR (provider = 'yandex' AND courier_id IS NULL AND (tracking_url IS NOT NULL"
        " OR external_id IS NOT NULL OR booking = 'api'))",
    )
    op.create_index(
        "ix_deliveries_api_active",
        "deliveries",
        ["store_id"],
        postgresql_where=sa.text("booking = 'api'"),
    )


def downgrade() -> None:
    op.drop_index("ix_deliveries_api_active", table_name="deliveries")
    op.drop_constraint(op.f("ck_deliveries_provider_courier"), "deliveries", type_="check")
    op.execute(
        "UPDATE payments SET delivery_id = NULL WHERE delivery_id IN "
        "(SELECT id FROM deliveries WHERE provider = 'yandex' AND tracking_url IS NULL)"
    )
    op.execute("DELETE FROM deliveries WHERE provider = 'yandex' AND tracking_url IS NULL")
    op.create_check_constraint(
        op.f("ck_deliveries_provider_courier"),
        "deliveries",
        "(provider = 'own' AND courier_id IS NOT NULL)"
        " OR (provider = 'yandex' AND courier_id IS NULL AND tracking_url IS NOT NULL)",
    )
    op.drop_constraint(op.f("ck_deliveries_booking_valid"), "deliveries", type_="check")
    op.drop_column("deliveries", "external_version")
    op.drop_column("deliveries", "external_status")
    op.drop_column("deliveries", "booking")
