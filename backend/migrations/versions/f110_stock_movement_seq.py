from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f110"
down_revision: str | Sequence[str] | None = "f109"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("stock_movements", sa.Column("seq", sa.BigInteger(), nullable=True))
    op.execute("ALTER TABLE stock_movements DISABLE TRIGGER stock_movements_append_only")
    op.execute(
        "UPDATE stock_movements AS m SET seq = o.n FROM ("
        "SELECT id, row_number() OVER (ORDER BY created_at, id) AS n FROM stock_movements"
        ") AS o WHERE o.id = m.id"
    )
    op.execute("ALTER TABLE stock_movements ENABLE TRIGGER stock_movements_append_only")
    op.execute("ALTER TABLE stock_movements ALTER COLUMN seq SET NOT NULL")
    op.execute("ALTER TABLE stock_movements ALTER COLUMN seq ADD GENERATED ALWAYS AS IDENTITY")
    op.execute(
        "SELECT setval(pg_get_serial_sequence('stock_movements', 'seq'),"
        " COALESCE((SELECT max(seq) FROM stock_movements), 0) + 1, false)"
    )
    op.create_unique_constraint(op.f("uq_stock_movements_seq"), "stock_movements", ["seq"])
    op.create_index(
        "ix_stock_movements_store_id_product_id_seq",
        "stock_movements",
        ["store_id", "product_id", "seq"],
    )


def downgrade() -> None:
    op.drop_index("ix_stock_movements_store_id_product_id_seq", table_name="stock_movements")
    op.drop_constraint(op.f("uq_stock_movements_seq"), "stock_movements", type_="unique")
    op.drop_column("stock_movements", "seq")
