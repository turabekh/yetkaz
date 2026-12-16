from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "t002"
down_revision: str | Sequence[str] | None = "t001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "platform_admins",
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_admins")),
        sa.UniqueConstraint("username", name=op.f("uq_platform_admins_username")),
        sa.CheckConstraint(
            "username = lower(username) AND username <> ''",
            name=op.f("ck_platform_admins_username"),
        ),
    )


def downgrade() -> None:
    op.drop_table("platform_admins")
