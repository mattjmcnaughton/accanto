"""Hosted MCP OAuth: Accanto as the authorization server for its own /mcp.

A Connected app is an oauth_grant: the access and refresh tokens one User
approved for one registered client. Only SHA-256 digests of codes, tokens and
browser bindings are stored. These tokens work only at /mcp; they are not API
keys and never reach the REST API.
"""

from sqlalchemy import Column, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB

from accanto.models.monthly import table

clients = table(
    "oauth_client",
    # Public clients from dynamic registration (RFC 7591); no client secret.
    Column("client_id", String(64), nullable=False, unique=True),
    # Self-declared and unverified: the consent page shows the redirect host too.
    Column("client_name", String(80), nullable=False),
    Column("redirect_uris", JSONB, nullable=False),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
)

grants = table(
    "oauth_grant",
    Column("user_id", ForeignKey("app_user.id"), nullable=False),
    Column("client_id", ForeignKey("oauth_client.id"), nullable=False),
    Column("access_digest", String(64), nullable=False, unique=True),
    Column("access_expires_at", DateTime(timezone=True), nullable=False),
    Column("refresh_digest", String(64), nullable=False, unique=True),
    # The refresh token this one replaced: presenting it again revokes the grant.
    Column("previous_refresh_digest", String(64), unique=True),
    Column("refresh_expires_at", DateTime(timezone=True), nullable=False),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
    Column("revoked_at", DateTime(timezone=True)),
    Index("oauth_grant_user", "user_id"),
)

authorizations = table(
    "oauth_authorization",
    # A pending request is bound to the browser that started it by a cookie.
    Column("binding_digest", String(64), nullable=False, unique=True),
    Column("client_id", ForeignKey("oauth_client.id"), nullable=False),
    Column("redirect_uri", String(2000), nullable=False),
    Column("code_challenge", String(43), nullable=False),
    Column("state", String(2000)),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    # Set on approval: the code is valid for one exchange until code_expires_at.
    Column("user_id", ForeignKey("app_user.id")),
    Column("approved_at", DateTime(timezone=True)),
    Column("code_digest", String(64), unique=True),
    Column("code_expires_at", DateTime(timezone=True)),
    Column("used_at", DateTime(timezone=True)),
    Column("grant_id", ForeignKey("oauth_grant.id", ondelete="SET NULL")),
    Column(
        "created_at", DateTime(timezone=True), server_default=func.now(), nullable=False
    ),
    Index("oauth_authorization_approvals", "user_id", "approved_at"),
)
