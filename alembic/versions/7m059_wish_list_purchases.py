"""Wish list purchases and reflections (TDD 31).

A wish_list_item gains purchased_on: the date the owner says it was bought.
A purchased item leaves the Overall rank (no position) and may also be
promoted. The state check is replaced by one that also allows purchased items;
every existing row (open or promoted, none purchased) satisfies it. A new
wish_list_reflection table holds the owner's free-form notes on a purchased
item. Additive: no data is rewritten or deleted. Reapply the runtime grants in
docs/api.md for accanto_app after upgrading.
"""

import sqlalchemy as sa

from alembic import op

revision = "7m059"
down_revision = "7l058"
branch_labels = None
depends_on = None

OLD_CHECK = (
    "(saving_goal_id IS NULL AND promoted_at IS NULL AND position >= 1) OR "
    "(saving_goal_id IS NOT NULL AND promoted_at IS NOT NULL AND position IS NULL)"
)
NEW_CHECK = (
    "((saving_goal_id IS NULL) = (promoted_at IS NULL)) AND "
    "((position IS NULL) = (saving_goal_id IS NOT NULL OR purchased_on IS NOT NULL)) "
    "AND (position IS NULL OR position >= 1)"
)


def upgrade():
    op.add_column("wish_list_item", sa.Column("purchased_on", sa.Date()))
    op.drop_constraint(
        "wish_list_item_open_or_promoted", "wish_list_item", type_="check"
    )
    op.create_check_constraint("wish_list_item_state", "wish_list_item", NEW_CHECK)
    op.create_table(
        "wish_list_reflection",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("uuid", sa.Uuid(), nullable=False, unique=True),
        sa.Column(
            "entity_id", sa.BigInteger(), sa.ForeignKey("entity.id"), nullable=False
        ),
        sa.Column("wish_list_item_id", sa.BigInteger(), nullable=False),
        sa.Column("body", sa.String(4000), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["wish_list_item_id", "entity_id"],
            ["wish_list_item.id", "wish_list_item.entity_id"],
        ),
        sa.CheckConstraint("length(body) >= 1"),
        sa.CheckConstraint("revision >= 1"),
    )
    op.create_index(
        "wish_list_reflection_item", "wish_list_reflection", ["wish_list_item_id"]
    )


def downgrade():
    op.drop_index("wish_list_reflection_item", table_name="wish_list_reflection")
    op.drop_table("wish_list_reflection")
    op.drop_constraint("wish_list_item_state", "wish_list_item", type_="check")
    # Purchased items have no position; the old check would refuse them.
    op.execute("DELETE FROM wish_list_item WHERE purchased_on IS NOT NULL")
    op.create_check_constraint(
        "wish_list_item_open_or_promoted", "wish_list_item", OLD_CHECK
    )
    op.drop_column("wish_list_item", "purchased_on")
