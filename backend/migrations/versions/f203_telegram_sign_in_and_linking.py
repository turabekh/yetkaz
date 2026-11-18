from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f203"
down_revision: str | Sequence[str] | None = "f202"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CUSTOMER_HAS_PHONE = "NOT ('customer' = ANY(roles)) OR phone IS NOT NULL"
CUSTOMER_HAS_CONTACT = (
    "NOT ('customer' = ANY(roles)) OR phone IS NOT NULL OR telegram_id IS NOT NULL"
)
IS_CUSTOMER = "'customer' = ANY(roles)"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_users_customer_has_phone"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_customer_has_contact"), "users", CUSTOMER_HAS_CONTACT)
    op.create_index(
        "uq_users_customer_telegram_id",
        "users",
        ["store_id", "telegram_id"],
        unique=True,
        postgresql_where=sa.text(IS_CUSTOMER),
    )
    op.create_table(
        "telegram_link_codes",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("user_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_telegram_link_codes_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_telegram_link_codes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_telegram_link_codes")),
        sa.UniqueConstraint("code_hash", name=op.f("uq_telegram_link_codes_code_hash")),
    )
    op.create_index(op.f("ix_telegram_link_codes_store_id"), "telegram_link_codes", ["store_id"])
    op.create_index(op.f("ix_telegram_link_codes_user_id"), "telegram_link_codes", ["user_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_telegram_link_codes_user_id"), table_name="telegram_link_codes")
    op.drop_index(op.f("ix_telegram_link_codes_store_id"), table_name="telegram_link_codes")
    op.drop_table("telegram_link_codes")
    op.drop_index("uq_users_customer_telegram_id", table_name="users")
    op.execute("DELETE FROM users WHERE 'customer' = ANY(roles) AND phone IS NULL")
    op.drop_constraint(op.f("ck_users_customer_has_contact"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_customer_has_phone"), "users", CUSTOMER_HAS_PHONE)
