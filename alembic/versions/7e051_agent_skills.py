"""Agent skills (TDD 26): named instructions Vicino loads when relevant.

One agent_skill row per skill of an Entity: a name (unique per Entity, ignoring
case), a short "when to use" description, Markdown instructions and an on/off
switch. Owner-written text, not financial records; additive only and nothing is
backfilled. Reapply the runtime grants in docs/api.md for accanto_app after
upgrading.
"""

import sqlalchemy as sa

from alembic import op

revision = "7e051"
down_revision = "7d050"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agent_skill",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("uuid", sa.Uuid(), nullable=False, unique=True),
        sa.Column(
            "entity_id", sa.BigInteger(), sa.ForeignKey("entity.id"), nullable=False
        ),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("char_length(instructions) <= 20000"),
        sa.CheckConstraint("revision >= 1"),
    )
    op.create_index(
        "agent_skill_name",
        "agent_skill",
        ["entity_id", sa.text("lower(name)")],
        unique=True,
    )


def downgrade():
    op.drop_index("agent_skill_name", table_name="agent_skill")
    op.drop_table("agent_skill")
