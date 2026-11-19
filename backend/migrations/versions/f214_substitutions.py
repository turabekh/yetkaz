from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f214"
down_revision: str | Sequence[str] | None = "f213"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "substitution_requests"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_pick_actions_kind"), "pick_actions", type_="check")
    op.create_check_constraint(
        op.f("ck_pick_actions_kind"), "pick_actions", "kind IN ('pick', 'unpick', 'out', 'sub')"
    )
    op.drop_constraint(op.f("ck_substitution_requests_kind"), TABLE, type_="check")
    op.create_check_constraint(
        op.f("ck_substitution_requests_kind"), TABLE, "kind IN ('overweight', 'substitute')"
    )
    op.add_column(TABLE, sa.Column("substitute_product_id", sa.UUID(as_uuid=False), nullable=True))
    op.add_column(TABLE, sa.Column("substitute_unit_price", sa.BigInteger(), nullable=True))
    op.add_column(TABLE, sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(TABLE, sa.Column("telegram_chat_id", sa.BigInteger(), nullable=True))
    op.add_column(TABLE, sa.Column("telegram_message_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_substitution_requests_substitute_product_id_products"),
        TABLE,
        "products",
        ["substitute_product_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        op.f("ix_substitution_requests_substitute_product_id"),
        TABLE,
        ["substitute_product_id"],
        unique=False,
    )
    op.create_check_constraint(
        op.f("ck_substitution_requests_substitute_fields"),
        TABLE,
        "kind <> 'substitute' OR (substitute_product_id IS NOT NULL"
        " AND substitute_unit_price IS NOT NULL AND substitute_unit_price >= 0)",
    )


def downgrade() -> None:
    op.execute("DELETE FROM substitution_requests WHERE kind = 'substitute'")
    op.drop_constraint(op.f("ck_substitution_requests_substitute_fields"), TABLE, type_="check")
    op.drop_index(op.f("ix_substitution_requests_substitute_product_id"), table_name=TABLE)
    op.drop_constraint(
        op.f("fk_substitution_requests_substitute_product_id_products"), TABLE, type_="foreignkey"
    )
    for column in (
        "telegram_message_id",
        "telegram_chat_id",
        "expires_at",
        "substitute_unit_price",
        "substitute_product_id",
    ):
        op.drop_column(TABLE, column)
    op.drop_constraint(op.f("ck_substitution_requests_kind"), TABLE, type_="check")
    op.create_check_constraint(
        op.f("ck_substitution_requests_kind"), TABLE, "kind IN ('overweight')"
    )
    op.execute("DELETE FROM pick_actions WHERE kind IN ('out', 'sub')")
    op.drop_constraint(op.f("ck_pick_actions_kind"), "pick_actions", type_="check")
    op.create_check_constraint(
        op.f("ck_pick_actions_kind"), "pick_actions", "kind IN ('pick', 'unpick')"
    )
