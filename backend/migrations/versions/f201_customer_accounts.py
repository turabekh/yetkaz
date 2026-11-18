from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f201"
down_revision: str | Sequence[str] | None = "f112"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CUSTOMER_HAS_PHONE = "NOT ('customer' = ANY(roles)) OR phone IS NOT NULL"
# AI-CONTEXT: mirrors STAFF_ROLES; a new staff role needs a migration updating this check.
STAFF_HAS_USERNAME = (
    "NOT (roles && ARRAY['owner','admin','operator','picker','courier','cashier']"
    "::varchar[]) OR username IS NOT NULL"
)


def upgrade() -> None:
    op.alter_column("users", "username", existing_type=sa.String(64), nullable=True)
    op.add_column("users", sa.Column("phone", sa.String(16), nullable=True))
    op.add_column("users", sa.Column("full_name", sa.String(100), nullable=True))
    op.create_unique_constraint(op.f("uq_users_store_id_phone"), "users", ["store_id", "phone"])
    op.create_check_constraint(op.f("ck_users_customer_has_phone"), "users", CUSTOMER_HAS_PHONE)
    op.create_check_constraint(op.f("ck_users_staff_has_username"), "users", STAFF_HAS_USERNAME)


def downgrade() -> None:
    op.execute("DELETE FROM users WHERE username IS NULL")
    op.drop_constraint(op.f("ck_users_staff_has_username"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_customer_has_phone"), "users", type_="check")
    op.drop_constraint(op.f("uq_users_store_id_phone"), "users", type_="unique")
    op.drop_column("users", "full_name")
    op.drop_column("users", "phone")
    op.alter_column("users", "username", existing_type=sa.String(64), nullable=False)
