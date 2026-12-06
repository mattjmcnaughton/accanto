"""Hosted MCP OAuth: Accanto issues its own tokens for /mcp.

Adds oauth_client (dynamically registered public clients), oauth_authorization
(pending requests and one-time codes) and oauth_grant (Connected apps: hashed
access and refresh tokens), plus audit_log.oauth_grant_uuid so a change made
through a Connected app names it. Additive; `7g053` code never reads these.
Reapply the runtime grants in docs/api.md for accanto_app after upgrading: the
new tables have identity sequences. The downgrade drops every Connected app.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "7h054"
down_revision = "7g053"
branch_labels = None
depends_on = None


def _identity():
    return [
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("uuid", sa.Uuid(), nullable=False, unique=True),
    ]


def _created_at():
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def upgrade():
    op.create_table(
        "oauth_client",
        *_identity(),
        sa.Column("client_id", sa.String(64), nullable=False, unique=True),
        sa.Column("client_name", sa.String(80), nullable=False),
        sa.Column("redirect_uris", postgresql.JSONB(), nullable=False),
        _created_at(),
    )
    op.create_table(
        "oauth_grant",
        *_identity(),
        sa.Column(
            "user_id", sa.BigInteger(), sa.ForeignKey("app_user.id"), nullable=False
        ),
        sa.Column(
            "client_id",
            sa.BigInteger(),
            sa.ForeignKey("oauth_client.id"),
            nullable=False,
        ),
        sa.Column("access_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("refresh_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("previous_refresh_digest", sa.String(64), unique=True),
        sa.Column("refresh_expires_at", sa.DateTime(timezone=True), nullable=False),
        _created_at(),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("oauth_grant_user", "oauth_grant", ["user_id"])
    op.create_table(
        "oauth_authorization",
        *_identity(),
        sa.Column("binding_digest", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "client_id",
            sa.BigInteger(),
            sa.ForeignKey("oauth_client.id"),
            nullable=False,
        ),
        sa.Column("redirect_uri", sa.String(2000), nullable=False),
        sa.Column("code_challenge", sa.String(43), nullable=False),
        sa.Column("state", sa.String(2000)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("app_user.id")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("code_digest", sa.String(64), unique=True),
        sa.Column("code_expires_at", sa.DateTime(timezone=True)),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column(
            "grant_id",
            sa.BigInteger(),
            sa.ForeignKey("oauth_grant.id", ondelete="SET NULL"),
        ),
        _created_at(),
    )
    op.create_index(
        "oauth_authorization_approvals",
        "oauth_authorization",
        ["user_id", "approved_at"],
    )
    op.add_column("audit_log", sa.Column("oauth_grant_uuid", sa.Uuid()))


def downgrade():
    op.drop_column("audit_log", "oauth_grant_uuid")
    op.drop_table("oauth_authorization")
    op.drop_table("oauth_grant")
    op.drop_table("oauth_client")
