"""Money system (TDD 27): numbered, immutable versions per Entity. Not financial."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)

from accanto.db import Base
from accanto.models.monthly import table

MAX_BODY = 20000
MAX_NOTE = 200

versions = table(
    "money_system_version",
    Column("entity_id", ForeignKey("entity.id"), nullable=False),
    Column("number", Integer, nullable=False),
    Column("body", Text, nullable=False),
    Column("note", String(MAX_NOTE), nullable=False, server_default=""),
    Column("created_by", ForeignKey("app_user.id"), nullable=False),
    # browser, direct_api, mcp or agent (an applied Pending change or Vicino).
    Column("created_interface", String(20), nullable=False),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    UniqueConstraint("id", "entity_id"),
    UniqueConstraint("entity_id", "number"),
    CheckConstraint("number >= 1"),
    CheckConstraint(f"char_length(body) BETWEEN 1 AND {MAX_BODY}"),
)

# The Routines a version links, kept with the version so history keeps its links.
version_routines = Table(
    "money_system_version_routine",
    Base.metadata,
    Column("version_id", BigInteger, nullable=False),
    Column("routine_id", BigInteger, nullable=False),
    Column("entity_id", BigInteger, nullable=False),
    PrimaryKeyConstraint("version_id", "routine_id"),
    ForeignKeyConstraint(
        ["version_id", "entity_id"],
        ["money_system_version.id", "money_system_version.entity_id"],
    ),
    ForeignKeyConstraint(
        ["routine_id", "entity_id"], ["routine.id", "routine.entity_id"]
    ),
)
