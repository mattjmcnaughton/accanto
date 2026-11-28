"""Per-user OpenRouter keys for the built-in agent (TDD 24).

agent_model_key holds at most one key per User: their own (source 'own',
pasted in Settings) or one the operator provisioned through OpenRouter's
management API (source 'provisioned', with its OpenRouter hash and spend limit).
The key is Fernet ciphertext under SOURCE_SECRET_KEY, like source tokens, and
only its last four characters are kept in the clear. Not a financial record;
nothing is backfilled. Reapply the runtime grants in docs/api.md for
accanto_app after upgrading. The downgrade drops the table: Users fall back to
the operator key, and provisioned keys must be deleted in OpenRouter by hand.
"""

import sqlalchemy as sa

from alembic import op

revision = "7c049"
down_revision = "7b048"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agent_model_key",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("uuid", sa.Uuid(), nullable=False, unique=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("app_user.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("hint", sa.String(4), nullable=False),
        sa.Column("openrouter_hash", sa.String(128)),
        sa.Column("limit_usd", sa.Numeric(10, 2)),
        sa.Column("limit_reset", sa.String(10)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "(source = 'own' AND openrouter_hash IS NULL AND limit_usd IS NULL) OR "
            "(source = 'provisioned' AND openrouter_hash IS NOT NULL "
            "AND limit_usd >= 0)",
            name="agent_model_key_source_check",
        ),
        sa.CheckConstraint(
            "limit_reset IS NULL OR limit_reset IN ('daily', 'weekly', 'monthly')",
            name="agent_model_key_reset_check",
        ),
    )


def downgrade():
    op.drop_table("agent_model_key")
