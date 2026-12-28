"""Wish list (TDD 31): ranked wants, not financial records."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)

from accanto.models.monthly import table

groups = table(
    "wish_list_group",
    Column("entity_id", ForeignKey("entity.id"), nullable=False),
    Column("name", String(120), nullable=False),
    Column("revision", Integer, nullable=False, server_default="1"),
    UniqueConstraint("id", "entity_id"),
    CheckConstraint("revision >= 1"),
)
Index(
    "wish_list_group_name", groups.c.entity_id, func.lower(groups.c.name), unique=True
)

# An open item holds a position in the Overall rank; a promoted item instead links
# the one saving goal Promotion created. Positions are 1..n with no gaps.
items = table(
    "wish_list_item",
    Column("entity_id", ForeignKey("entity.id"), nullable=False),
    Column("name", String(120), nullable=False),
    Column("cost", Numeric(14, 2), nullable=False),
    Column("wish_list_group_id", BigInteger),
    Column("note", String(500)),
    Column("position", Integer),
    Column("saving_goal_id", BigInteger, unique=True),
    Column("promoted_at", DateTime(timezone=True)),
    Column("revision", Integer, nullable=False, server_default="1"),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
    ForeignKeyConstraint(
        ["wish_list_group_id", "entity_id"],
        ["wish_list_group.id", "wish_list_group.entity_id"],
    ),
    ForeignKeyConstraint(
        ["saving_goal_id", "entity_id"], ["saving_goal.id", "saving_goal.entity_id"]
    ),
    UniqueConstraint("id", "entity_id"),
    UniqueConstraint(
        "entity_id",
        "position",
        name="wish_list_item_position",
        deferrable=True,
        initially="DEFERRED",
    ),
    CheckConstraint("cost > 0 AND cost <= 999999999.99"),
    CheckConstraint(
        "(saving_goal_id IS NULL AND promoted_at IS NULL AND position >= 1) OR "
        "(saving_goal_id IS NOT NULL AND promoted_at IS NOT NULL "
        "AND position IS NULL)",
        name="wish_list_item_open_or_promoted",
    ),
    CheckConstraint("revision >= 1"),
)
