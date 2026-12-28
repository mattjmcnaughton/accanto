"""Wish list (TDD 31): ranked wants that can be promoted to saving goals.

A wish_list_group names a group of items, unique per Entity ignoring case. A
wish_list_item has a name, a Cost and an optional group. An open item holds a
position in the Entity's one Overall rank (1, 2, 3, ... with no gaps, kept by
the service); a promoted item has no position and links the one saving goal
Promotion created. Not financial records; two new tables, nothing backfilled.
Reapply the runtime grants in docs/api.md for accanto_app after upgrading.
"""

import sqlalchemy as sa

from alembic import op

revision = "7l058"
down_revision = "7k057"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wish_list_group",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("uuid", sa.Uuid(), nullable=False, unique=True),
        sa.Column(
            "entity_id", sa.BigInteger(), sa.ForeignKey("entity.id"), nullable=False
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("id", "entity_id"),
        sa.CheckConstraint("revision >= 1"),
    )
    op.create_index(
        "wish_list_group_name",
        "wish_list_group",
        ["entity_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_table(
        "wish_list_item",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("uuid", sa.Uuid(), nullable=False, unique=True),
        sa.Column(
            "entity_id", sa.BigInteger(), sa.ForeignKey("entity.id"), nullable=False
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("cost", sa.Numeric(14, 2), nullable=False),
        sa.Column("wish_list_group_id", sa.BigInteger()),
        sa.Column("note", sa.String(500)),
        sa.Column("position", sa.Integer()),
        sa.Column("saving_goal_id", sa.BigInteger(), unique=True),
        sa.Column("promoted_at", sa.DateTime(timezone=True)),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["wish_list_group_id", "entity_id"],
            ["wish_list_group.id", "wish_list_group.entity_id"],
        ),
        sa.ForeignKeyConstraint(
            ["saving_goal_id", "entity_id"],
            ["saving_goal.id", "saving_goal.entity_id"],
        ),
        sa.UniqueConstraint("id", "entity_id"),
        sa.UniqueConstraint(
            "entity_id",
            "position",
            name="wish_list_item_position",
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.CheckConstraint("cost > 0 AND cost <= 999999999.99"),
        sa.CheckConstraint(
            "(saving_goal_id IS NULL AND promoted_at IS NULL AND position >= 1) OR "
            "(saving_goal_id IS NOT NULL AND promoted_at IS NOT NULL "
            "AND position IS NULL)",
            name="wish_list_item_open_or_promoted",
        ),
        sa.CheckConstraint("revision >= 1"),
    )


def downgrade():
    op.drop_table("wish_list_item")
    op.drop_index("wish_list_group_name", table_name="wish_list_group")
    op.drop_table("wish_list_group")
