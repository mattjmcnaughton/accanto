"""Payee lookup (TDD 28): agent_settings.payee_lookup, off by default.

When on, an inbox proposal run may search the web for the cleaned merchant name
of an outflow the agent was unsure about. Additive only; every existing Entity
keeps it off. The column is not financial data and nothing is backfilled.
"""

import sqlalchemy as sa

from alembic import op

revision = "7i055"
down_revision = "7h054"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "agent_settings",
        sa.Column(
            "payee_lookup", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade():
    op.drop_column("agent_settings", "payee_lookup")
