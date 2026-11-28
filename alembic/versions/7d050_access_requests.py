"""Access requests (TDD 25): emails left on the signed-out landing page.

Adds the `access_request` table. Additive; `7c049` code never reads it. Reapply
the runtime grants in docs/api.md for accanto_app after upgrading: the new table
has an identity sequence. The downgrade drops the requests.
"""

import sqlalchemy as sa

from alembic import op

revision = "7d050"
down_revision = "7c049"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "access_request",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("uuid", sa.Uuid(), nullable=False, unique=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade():
    op.drop_table("access_request")
