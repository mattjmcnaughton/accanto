"""Credentials accepted at /mcp: API keys and Connected app access tokens.

Both are opaque Bearer secrets resolved against the database on every request,
so revoking a key or disconnecting an app denies its next call. Browser
sessions and external identity provider tokens are never accepted here (the
MCP specification forbids token passthrough).
"""

from fastmcp.server.auth import AccessToken, TokenVerifier

from accanto.services.oauth import ACCESS_PREFIX, SCOPE


def credential_kind(token: str) -> str:
    return "oauth" if token.startswith(ACCESS_PREFIX) else "api_key"


class MCPCredentialVerifier(TokenVerifier):
    def __init__(self, state):
        super().__init__()
        self.state = state

    async def verify_token(self, token: str) -> AccessToken | None:
        from accanto.db import async_session
        from accanto.services.access import resolve_actor

        sessions = getattr(self.state, "sessions", None) or async_session
        kind = credential_kind(token)
        try:
            async with sessions() as session, session.begin():
                actor = await resolve_actor(session, token, kind)
        except Exception:
            # Unknown, revoked, expired, malformed or unavailable: never echo it.
            return None
        return AccessToken(
            token=token,
            client_id=str(actor.credential_uuid),
            scopes=[SCOPE] if kind == "oauth" else [],
            claims={},
        )


def challenge(config, has_token: bool) -> bytes:
    """RFC 9728 §5.1: point clients at the protected resource metadata."""
    base = config.browser_origin.rstrip("/")
    params = [f'scope="{SCOPE}"']
    if base:
        params.insert(
            0, f'resource_metadata="{base}/.well-known/oauth-protected-resource/mcp"'
        )
    if has_token:
        params.insert(0, 'error="invalid_token"')
    return ("Bearer " + ", ".join(params)).encode()
