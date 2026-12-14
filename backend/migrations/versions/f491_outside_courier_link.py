from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f491"
down_revision: str | Sequence[str] | None = "f490"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_PROVIDER = "provider IN ('own', 'yandex')"
NEW_PROVIDER = "provider IN ('own', 'yandex', 'outside')"
OLD_COURIER = (
    "(provider = 'own' AND courier_id IS NOT NULL AND booking = 'manual')"
    " OR (provider = 'yandex' AND courier_id IS NULL AND (tracking_url IS NOT NULL"
    " OR external_id IS NOT NULL OR booking = 'api'))"
)
NEW_COURIER = (
    OLD_COURIER + " OR (provider = 'outside' AND courier_id IS NULL AND booking = 'manual'"
    " AND courier_name IS NOT NULL AND courier_phone IS NOT NULL)"
)


def swap(provider: str, courier: str) -> None:
    op.drop_constraint(op.f("ck_deliveries_provider"), "deliveries", type_="check")
    op.drop_constraint(op.f("ck_deliveries_provider_courier"), "deliveries", type_="check")
    op.create_check_constraint(op.f("ck_deliveries_provider"), "deliveries", provider)
    op.create_check_constraint(op.f("ck_deliveries_provider_courier"), "deliveries", courier)


def upgrade() -> None:
    op.add_column("deliveries", sa.Column("courier_name", sa.String(length=80), nullable=True))
    op.add_column("deliveries", sa.Column("courier_phone", sa.String(length=32), nullable=True))
    op.add_column("deliveries", sa.Column("link_token", sa.String(length=64), nullable=True))
    op.add_column(
        "deliveries", sa.Column("link_expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_unique_constraint(op.f("uq_deliveries_link_token"), "deliveries", ["link_token"])
    swap(NEW_PROVIDER, NEW_COURIER)


def downgrade() -> None:
    op.execute("DELETE FROM deliveries WHERE provider = 'outside'")
    swap(OLD_PROVIDER, OLD_COURIER)
    op.drop_constraint(op.f("uq_deliveries_link_token"), "deliveries", type_="unique")
    op.drop_column("deliveries", "link_expires_at")
    op.drop_column("deliveries", "link_token")
    op.drop_column("deliveries", "courier_phone")
    op.drop_column("deliveries", "courier_name")
