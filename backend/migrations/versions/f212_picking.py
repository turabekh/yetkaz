from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f212"
down_revision: str | Sequence[str] | None = "f211"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pick_actions",
        sa.Column("order_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("order_item_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("picker_id", sa.UUID(as_uuid=False), nullable=True),
        sa.Column("client_action_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("qty", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column("store_id", sa.UUID(as_uuid=False), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('pick', 'unpick')", name=op.f("ck_pick_actions_kind")),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_pick_actions_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["order_item_id"],
            ["order_items.id"],
            name=op.f("fk_pick_actions_order_item_id_order_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["picker_id"],
            ["users.id"],
            name=op.f("fk_pick_actions_picker_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_pick_actions_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pick_actions")),
        sa.UniqueConstraint(
            "store_id", "client_action_id", name=op.f("uq_pick_actions_store_id_client_action_id")
        ),
    )
    op.create_index(op.f("ix_pick_actions_order_id"), "pick_actions", ["order_id"], unique=False)
    op.create_index(
        op.f("ix_pick_actions_order_item_id"), "pick_actions", ["order_item_id"], unique=False
    )
    op.create_index(op.f("ix_pick_actions_picker_id"), "pick_actions", ["picker_id"], unique=False)
    op.create_index(op.f("ix_pick_actions_store_id"), "pick_actions", ["store_id"], unique=False)
    op.add_column("orders", sa.Column("picker_id", sa.UUID(as_uuid=False), nullable=True))
    op.add_column(
        "orders", sa.Column("picking_started_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(op.f("ix_orders_picker_id"), "orders", ["picker_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_orders_picker_id_users"),
        "orders",
        "users",
        ["picker_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_orders_picker_id_users"), "orders", type_="foreignkey")
    op.drop_index(op.f("ix_orders_picker_id"), table_name="orders")
    op.drop_column("orders", "picking_started_at")
    op.drop_column("orders", "picker_id")
    op.drop_index(op.f("ix_pick_actions_store_id"), table_name="pick_actions")
    op.drop_index(op.f("ix_pick_actions_picker_id"), table_name="pick_actions")
    op.drop_index(op.f("ix_pick_actions_order_item_id"), table_name="pick_actions")
    op.drop_index(op.f("ix_pick_actions_order_id"), table_name="pick_actions")
    op.drop_table("pick_actions")
