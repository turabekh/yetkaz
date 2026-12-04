from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f401"
down_revision: str | Sequence[str] | None = "f311"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "delivery_zones",
        sa.Column("yandex_only", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column("deliveries", "courier_id", nullable=True)
    op.add_column("deliveries", sa.Column("tracking_url", sa.String(500), nullable=True))
    op.add_column("deliveries", sa.Column("external_id", sa.String(100), nullable=True))
    op.add_column("deliveries", sa.Column("fee", sa.BigInteger(), nullable=True))
    op.add_column("deliveries", sa.Column("tracking_notified_url", sa.String(500), nullable=True))
    op.create_check_constraint(
        op.f("ck_deliveries_provider_courier"),
        "deliveries",
        "(provider = 'own' AND courier_id IS NOT NULL)"
        " OR (provider = 'yandex' AND courier_id IS NULL AND tracking_url IS NOT NULL)",
    )
    op.create_check_constraint(
        op.f("ck_deliveries_fee_non_negative"), "deliveries", "fee IS NULL OR fee >= 0"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_deliveries_fee_non_negative"), "deliveries", type_="check")
    op.drop_constraint(op.f("ck_deliveries_provider_courier"), "deliveries", type_="check")
    op.execute(
        "UPDATE payments SET delivery_id = NULL WHERE delivery_id IN "
        "(SELECT id FROM deliveries WHERE provider = 'yandex')"
    )
    op.execute("DELETE FROM deliveries WHERE provider = 'yandex'")
    op.drop_column("deliveries", "tracking_notified_url")
    op.drop_column("deliveries", "fee")
    op.drop_column("deliveries", "external_id")
    op.drop_column("deliveries", "tracking_url")
    op.alter_column("deliveries", "courier_id", nullable=False)
    op.drop_column("delivery_zones", "yandex_only")
