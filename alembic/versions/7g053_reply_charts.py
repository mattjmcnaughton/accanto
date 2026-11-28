"""Reply charts: agent_message.charts holds the charts a reply showed.

Each is a closed chart spec the server built with the show_chart tool from a
read or a projection (dtos/tools.py Chart); the model never supplies a figure.
Owner messages and replies without charts hold []. Conversation data, not
financial records; additive only and nothing is backfilled.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "7g053"
down_revision = "7f052"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "agent_message",
        sa.Column(
            "charts",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
    )


def downgrade():
    op.drop_column("agent_message", "charts")
