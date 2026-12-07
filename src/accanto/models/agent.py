"""Agent settings, Pending changes and sidebar conversations (TDD 03).

Pending changes are drafts, not financial records: they never enter totals and
are applied only through the existing commands, which keep their own audit.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

from accanto.models.monthly import table

settings = table(
    "agent_settings",
    Column("entity_id", ForeignKey("entity.id"), nullable=False, unique=True),
    Column("enabled", Boolean, nullable=False, server_default="false"),
    Column("mode", String, nullable=False, server_default="ask_first"),
    Column("instructions", Text, nullable=False, server_default=""),
    Column("revision", Integer, nullable=False, server_default="1"),
    # Inbox proposal runs may search the web for merchant names (TDD 28).
    Column("payee_lookup", Boolean, nullable=False, server_default="false"),
    CheckConstraint("mode IN ('read_only', 'ask_first', 'apply_directly')"),
    CheckConstraint("char_length(instructions) <= 20000"),
)

pending = table(
    "pending_change",
    Column("entity_id", ForeignKey("entity.id"), nullable=False),
    Column("created_by_interface", String, nullable=False),
    Column("tool", String(80), nullable=False),
    Column("operation", String(80), nullable=False),
    Column("input", JSONB, nullable=False),
    Column("target", String(120)),
    Column("expected_revision", Integer),
    Column("summary", String(400), nullable=False),
    Column("status", String, nullable=False, server_default="pending"),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
    Column("resolved_at", DateTime(timezone=True)),
    Column("revision", Integer, nullable=False, server_default="1"),
    CheckConstraint("created_by_interface IN ('mcp', 'agent')"),
    CheckConstraint("status IN ('pending', 'applied', 'dismissed')"),
)

conversations = table(
    "agent_conversation",
    Column("user_id", ForeignKey("app_user.id"), nullable=False),
    Column("entity_id", ForeignKey("entity.id"), nullable=False),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    # Archive hides a conversation; retention deletes it (TDD 08).
    Column("archived_at", DateTime(timezone=True)),
    Index("agent_conversation_owner", "user_id", "entity_id"),
)

messages = table(
    "agent_message",
    Column(
        "conversation_id",
        BigInteger,
        ForeignKey("agent_conversation.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("position", Integer, nullable=False),
    Column("role", String, nullable=False),
    Column("content", Text, nullable=False),
    Column("image_count", Integer, nullable=False, server_default="0"),
    Column(
        "pending_change_ids",
        ARRAY(UUID(as_uuid=True)),
        nullable=False,
        server_default="{}",
    ),
    # Reply charts (dtos/tools.py Chart), built by show_chart; [] for none.
    Column("charts", JSONB, nullable=False, server_default="[]"),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
    UniqueConstraint("conversation_id", "position"),
    CheckConstraint("role IN ('owner', 'agent')"),
    CheckConstraint("image_count BETWEEN 0 AND 4"),
)

# One OpenRouter key per User for their messages to the built-in agent (TDD 24):
# their own, or one the operator provisioned with a spend limit. Fernet only.
model_keys = table(
    "agent_model_key",
    Column("user_id", ForeignKey("app_user.id"), nullable=False, unique=True),
    Column("source", String(12), nullable=False),
    Column("ciphertext", Text, nullable=False),
    Column("hint", String(4), nullable=False),
    Column("openrouter_hash", String(128)),
    Column("limit_usd", Numeric(10, 2)),
    Column("limit_reset", String(10)),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
    CheckConstraint(
        "(source = 'own' AND openrouter_hash IS NULL AND limit_usd IS NULL) OR "
        "(source = 'provisioned' AND openrouter_hash IS NOT NULL "
        "AND limit_usd >= 0)",
        name="agent_model_key_source_check",
    ),
    CheckConstraint(
        "limit_reset IS NULL OR limit_reset IN ('daily', 'weekly', 'monthly')",
        name="agent_model_key_reset_check",
    ),
)

# Skills: named instructions Vicino loads on demand (TDD 26). Owner-written text,
# changed only from a browser session; never financial records.
skills = table(
    "agent_skill",
    Column("entity_id", ForeignKey("entity.id"), nullable=False),
    Column("name", String(60), nullable=False),
    Column("description", String(300), nullable=False),
    Column("instructions", Text, nullable=False),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("revision", Integer, nullable=False, server_default="1"),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
    CheckConstraint("char_length(instructions) <= 20000"),
)
