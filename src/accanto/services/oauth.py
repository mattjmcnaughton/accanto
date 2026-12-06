"""Hosted MCP OAuth: Accanto is the authorization server for its own /mcp.

OAuth 2.1 authorization code with PKCE (S256 only) for public clients that
register dynamically (RFC 7591). A User approves a request in a signed-in
browser; the client then holds a Connected app: an access token (1 hour) and a
rotating refresh token (30 days from last use). Both work only at /mcp and
never as API keys. Admission follows the browser's OIDC allowlist at approval,
exchange and every refresh, so removing an email cuts its apps off within an
hour.

Rules that keep tokens from leaking or being replayed:
- No invalid request redirects: only the person's answer returns to the app.
- A code works once for 60 seconds; presenting it again revokes what it issued.
- Refresh rotates both tokens; presenting a replaced refresh token revokes the
  grant. Every check is one conditional UPDATE, so two servers agree.
- Only SHA-256 digests of codes, tokens and browser bindings are stored.
"""

import base64
import hashlib
import ipaddress
import re
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit

from sqlalchemy import delete, func, insert, select, update

from accanto.db import read_snapshot
from accanto.models import monthly as m
from accanto.models.oauth import authorizations, clients, grants
from accanto.services.access import RejectionError, revalidate_actor
from accanto.services.api_keys import browser_only

SCOPE = "mcp"
# Distinguishes Connected app tokens from API keys at /mcp.
ACCESS_PREFIX = "acc_oat_"
REFRESH_PREFIX = "acc_ort_"
ACCESS_LIFETIME = timedelta(hours=1)
REFRESH_LIFETIME = timedelta(days=30)
REQUEST_LIFETIME = timedelta(minutes=10)
CODE_LIFETIME = timedelta(seconds=60)
APPROVALS_PER_HOUR = 10
MAX_REDIRECT_URIS = 10
MAX_URI = 2000
MAX_STATE = 2000
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
# RFC 7636: 43-128 unreserved characters; an S256 challenge is 43 base64url.
VERIFIER = re.compile(r"[A-Za-z0-9\-._~]{43,128}")
CHALLENGE = re.compile(r"[A-Za-z0-9\-_]{43}")


class OAuthError(Exception):
    """An RFC 6749 error: `error` is a registered code, the text is fixed."""

    def __init__(self, error: str, description: str, status: int = 400):
        self.error, self.description, self.status = error, description, status
        super().__init__(description)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def origin(config) -> str:
    """The public origin: the OAuth issuer, with the resource at /mcp."""
    value = config.browser_origin.rstrip("/")
    if not value:
        raise OAuthError("temporarily_unavailable", "OAuth is not configured.", 503)
    return value


def resource(config) -> str:
    return origin(config) + "/mcp"


def protected_resource_metadata(config):
    return {
        "resource": resource(config),
        "authorization_servers": [origin(config)],
        "scopes_supported": [SCOPE],
        "bearer_methods_supported": ["header"],
        "resource_name": "Accanto",
    }


def authorization_server_metadata(config):
    base = origin(config)
    return {
        "issuer": base,
        "authorization_endpoint": base + "/oauth/authorize",
        "token_endpoint": base + "/oauth/token",
        "registration_endpoint": base + "/oauth/register",
        "revocation_endpoint": base + "/oauth/revoke",
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "revocation_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": [SCOPE],
        "authorization_response_iss_parameter_supported": True,
    }


def _is_loopback(host: str | None) -> bool:
    return host is not None and host.lower() in LOOPBACK


def valid_redirect_uri(value) -> bool:
    """HTTPS, or HTTP to a loopback address (RFC 8252 §7.3); no fragment or
    credentials. Private-use schemes are not accepted."""
    if not isinstance(value, str) or not value or len(value) > MAX_URI:
        return False
    try:
        parts = urlsplit(value)
        parts.port  # noqa: B018 - raises on an invalid port
    except ValueError:
        return False
    if parts.fragment or "#" in value or parts.username or parts.password:
        return False
    if not parts.hostname:
        return False
    if parts.scheme == "https":
        return True
    return parts.scheme == "http" and _is_loopback(parts.hostname)


def redirect_allowed(registered: list[str], redirect_uri: str) -> bool:
    """Exact match, except a loopback URI may use any port (RFC 8252 §7.3)."""
    if redirect_uri in registered:
        return True
    try:
        asked = urlsplit(redirect_uri)
        asked.port  # noqa: B018
    except ValueError:
        return False
    if asked.scheme != "http" or not _is_loopback(asked.hostname):
        return False
    for uri in registered:
        known = urlsplit(uri)
        if (
            known.scheme == "http"
            and known.hostname == asked.hostname
            and known.path == asked.path
            and known.query == asked.query
        ):
            return True
    return False


def is_loopback_redirect(redirect_uri: str) -> bool:
    host = urlsplit(redirect_uri).hostname
    if _is_loopback(host):
        return True
    try:
        return host is not None and ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def pkce_matches(verifier, challenge: str) -> bool:
    if not isinstance(verifier, str) or not VERIFIER.fullmatch(verifier):
        return False
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    return secrets.compare_digest(expected, challenge)


def _our_resource(value, config) -> bool:
    return value is None or value.rstrip("/") == resource(config)


def _scope_ok(value) -> bool:
    return value is None or set(value.split()) <= {SCOPE}


async def register_client(session, body, config):
    """RFC 7591 for public clients. Answers the registration, never secrets."""
    if not isinstance(body, dict):
        raise OAuthError("invalid_client_metadata", "Send a JSON object.")
    uris = body.get("redirect_uris")
    if (
        not isinstance(uris, list)
        or not 0 < len(uris) <= MAX_REDIRECT_URIS
        or not all(valid_redirect_uri(uri) for uri in uris)
    ):
        raise OAuthError(
            "invalid_redirect_uri",
            "Redirect URIs must be HTTPS, or HTTP to a loopback address.",
        )
    if body.get("token_endpoint_auth_method", "none") != "none":
        raise OAuthError(
            "invalid_client_metadata", "Only public clients (method none) register."
        )
    if not set(body.get("grant_types") or ["authorization_code"]) <= {
        "authorization_code",
        "refresh_token",
    } or not set(body.get("response_types") or ["code"]) <= {"code"}:
        raise OAuthError(
            "invalid_client_metadata", "Only the authorization code flow is offered."
        )
    name = body.get("client_name")
    name = " ".join(name.split())[:80] if isinstance(name, str) else ""
    name = name or urlsplit(uris[0]).hostname or "MCP client"
    client_id = "acc_client_" + secrets.token_urlsafe(24)
    async with session.begin():
        recent = await session.scalar(
            select(func.count())
            .select_from(clients)
            .where(clients.c.created_at > func.now() - timedelta(hours=1))
        )
        if recent >= config.oauth_registrations_per_hour:
            raise OAuthError(
                "temporarily_unavailable", "Too many registrations. Try later.", 429
            )
        await session.execute(
            insert(clients).values(
                client_id=client_id, client_name=name, redirect_uris=list(uris)
            )
        )
    return {
        "client_id": client_id,
        "client_id_issued_at": int(datetime.now(UTC).timestamp()),
        "client_name": name,
        "redirect_uris": list(uris),
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "scope": SCOPE,
    }


async def _client(session, client_id):
    if not isinstance(client_id, str) or not client_id:
        return None
    return (
        (await session.execute(select(clients).where(clients.c.client_id == client_id)))
        .mappings()
        .first()
    )


def client_redirect(redirect_uri, config, state=None, **params):
    """The client's redirect URI with an authorization response (RFC 9207 iss)."""
    values = {**params, **({"state": state} if state is not None else {})}
    values["iss"] = origin(config)
    joiner = "&" if urlsplit(redirect_uri).query else "?"
    return redirect_uri + joiner + urlencode(values)


class UntrustedRequestError(Exception):
    """An invalid authorization request: show the error, never redirect."""

    def __init__(self, reason: str):
        self.reason = reason


async def begin_authorization(session, query, config):
    """Validate an authorization request and store it for consent.

    Returns (binding, None) for a pending request, or (None, url) to redirect
    an error to the trusted client. Raises UntrustedRequestError before trust exists.
    """
    origin(config)
    async with session.begin():
        client = await _client(session, query.get("client_id"))
        redirect_uri = query.get("redirect_uri")
        if client is None:
            raise UntrustedRequestError("invalid_client")
        if not isinstance(redirect_uri, str) or not redirect_allowed(
            client["redirect_uris"], redirect_uri
        ):
            raise UntrustedRequestError("invalid_redirect_uri")
        state = query.get("state")
        # Anyone can register a client, so even a trusted redirect URI may be
        # an attacker's: never redirect before the person answers (RFC 9700
        # §4.11.2), or /oauth/authorize becomes an open redirector.
        if state is not None and len(state) > MAX_STATE:
            raise UntrustedRequestError("invalid_request")
        if query.get("response_type") != "code":
            raise UntrustedRequestError("unsupported_response_type")
        if query.get("code_challenge_method") != "S256" or not CHALLENGE.fullmatch(
            query.get("code_challenge") or ""
        ):
            raise UntrustedRequestError("invalid_request")
        if not _our_resource(query.get("resource"), config):
            raise UntrustedRequestError("invalid_target")
        if not _scope_ok(query.get("scope")):
            raise UntrustedRequestError("invalid_scope")
        now = datetime.now(UTC)
        # Abandoned requests, and codes past any replay window.
        await session.execute(
            delete(authorizations).where(
                authorizations.c.expires_at < now - timedelta(days=1)
            )
        )
        binding = secrets.token_urlsafe(32)
        await session.execute(
            insert(authorizations).values(
                binding_digest=digest(binding),
                client_id=client["id"],
                redirect_uri=redirect_uri,
                code_challenge=query["code_challenge"],
                state=state,
                expires_at=now + REQUEST_LIFETIME,
            )
        )
    return binding


def _pending(binding):
    return (
        select(authorizations, clients.c.client_name)
        .join(clients, clients.c.id == authorizations.c.client_id)
        .where(
            authorizations.c.binding_digest == digest(binding or ""),
            authorizations.c.approved_at.is_(None),
            authorizations.c.expires_at > func.now(),
        )
    )


def request_gone():
    return RejectionError(
        "authorization_not_found",
        "This connection request expired or was already answered. Start again "
        "from the app.",
        404,
    )


def _admitted(email, config) -> bool:
    return email is not None and email in config.oidc_allowed_emails


async def consent_details(session, actor, binding):
    async with read_snapshot(session):
        current = await revalidate_actor(session, browser_only(actor), lock=False)
        row = (await session.execute(_pending(binding))).mappings().first()
        if row is None:
            raise request_gone()
        email = await session.scalar(
            select(m.users.c.email).where(m.users.c.id == current.user_id)
        )
    return {
        "client_name": row["client_name"],
        "redirect_host": urlsplit(row["redirect_uri"]).netloc,
        "loopback": is_loopback_redirect(row["redirect_uri"]),
        "account_email": email,
        "expires_at": row["expires_at"],
    }


async def answer_consent(session, actor, binding, approve: bool, config):
    """Approve (issue a one-time code) or deny; returns the client redirect."""
    async with session.begin():
        current = await revalidate_actor(session, browser_only(actor), lock=True)
        now = datetime.now(UTC)
        if not approve:
            row = (
                (
                    await session.execute(
                        delete(authorizations)
                        .where(
                            authorizations.c.binding_digest == digest(binding or ""),
                            authorizations.c.approved_at.is_(None),
                            authorizations.c.expires_at > now,
                        )
                        .returning(authorizations)
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise request_gone()
            return client_redirect(
                row["redirect_uri"], config, row["state"], error="access_denied"
            )
        email = await session.scalar(
            select(m.users.c.email)
            .where(m.users.c.id == current.user_id)
            .with_for_update()
        )
        if not _admitted(email, config):
            raise RejectionError(
                "identity_not_admitted", "This identity is not admitted.", 403
            )
        recent = await session.scalar(
            select(func.count())
            .select_from(authorizations)
            .where(
                authorizations.c.user_id == current.user_id,
                authorizations.c.approved_at > now - timedelta(hours=1),
            )
        )
        if recent >= APPROVALS_PER_HOUR:
            raise RejectionError(
                "too_many_connections",
                "Too many apps connected in the last hour. Try again later.",
                429,
            )
        code = secrets.token_urlsafe(32)
        row = (
            (
                await session.execute(
                    update(authorizations)
                    .where(
                        authorizations.c.binding_digest == digest(binding or ""),
                        authorizations.c.approved_at.is_(None),
                        authorizations.c.expires_at > now,
                    )
                    .values(
                        user_id=current.user_id,
                        approved_at=now,
                        code_digest=digest(code),
                        code_expires_at=now + CODE_LIFETIME,
                    )
                    .returning(authorizations)
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise request_gone()
    return client_redirect(row["redirect_uri"], config, row["state"], code=code)


def _tokens(now):
    access = ACCESS_PREFIX + secrets.token_urlsafe(32)
    refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
    values = {
        "access_digest": digest(access),
        "access_expires_at": now + ACCESS_LIFETIME,
        "refresh_digest": digest(refresh),
        "refresh_expires_at": now + REFRESH_LIFETIME,
    }
    response = {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": int(ACCESS_LIFETIME.total_seconds()),
        "refresh_token": refresh,
        "scope": SCOPE,
    }
    return values, response


def invalid_grant():
    return OAuthError("invalid_grant", "The grant is invalid, expired or used.")


async def _user_admitted(session, user_id, config):
    email = await session.scalar(select(m.users.c.email).where(m.users.c.id == user_id))
    return _admitted(email, config)


async def exchange(session, form, config):
    """POST /oauth/token. Commits revocations even when the request fails."""
    grant_type = form.get("grant_type")
    if grant_type not in {"authorization_code", "refresh_token"}:
        raise OAuthError("unsupported_grant_type", "Unsupported grant type.")
    if not _our_resource(form.get("resource"), config):
        raise OAuthError("invalid_target", "Unknown resource.")
    if not _scope_ok(form.get("scope")):
        raise OAuthError("invalid_scope", "Only the mcp scope is offered.")
    failure: OAuthError | None = None
    async with session.begin():
        client = await _client(session, form.get("client_id"))
        if client is None:
            raise OAuthError("invalid_client", "Unknown client.", 401)
        now = datetime.now(UTC)
        values, response = _tokens(now)
        if grant_type == "authorization_code":
            code = form.get("code") or ""
            # Mark used first: a second presentation, whatever else it sends,
            # finds nothing to redeem.
            row = (
                (
                    await session.execute(
                        update(authorizations)
                        .where(
                            authorizations.c.code_digest == digest(code),
                            authorizations.c.client_id == client["id"],
                            authorizations.c.used_at.is_(None),
                            authorizations.c.code_expires_at > now,
                        )
                        .values(used_at=now)
                        .returning(authorizations)
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                # A replayed code revokes the Connected app it created.
                await session.execute(
                    update(grants)
                    .where(
                        grants.c.id.in_(
                            select(authorizations.c.grant_id).where(
                                authorizations.c.code_digest == digest(code)
                            )
                        ),
                        grants.c.revoked_at.is_(None),
                    )
                    .values(revoked_at=now)
                )
                failure = invalid_grant()
            elif (
                form.get("redirect_uri") != row["redirect_uri"]
                or not pkce_matches(form.get("code_verifier"), row["code_challenge"])
                or not await _user_admitted(session, row["user_id"], config)
            ):
                failure = invalid_grant()
            else:
                grant = await session.scalar(
                    insert(grants)
                    .values(user_id=row["user_id"], client_id=client["id"], **values)
                    .returning(grants.c.id)
                )
                await session.execute(
                    update(authorizations)
                    .where(authorizations.c.id == row["id"])
                    .values(grant_id=grant)
                )
        else:
            refresh = form.get("refresh_token") or ""
            user_id = await session.scalar(
                update(grants)
                .where(
                    grants.c.refresh_digest == digest(refresh),
                    grants.c.client_id == client["id"],
                    grants.c.revoked_at.is_(None),
                    grants.c.refresh_expires_at > now,
                )
                .values(previous_refresh_digest=digest(refresh), **values)
                .returning(grants.c.user_id)
            )
            if user_id is None:
                # A replaced refresh token came back: someone else may hold it.
                await session.execute(
                    update(grants)
                    .where(
                        grants.c.previous_refresh_digest == digest(refresh),
                        grants.c.client_id == client["id"],
                        grants.c.revoked_at.is_(None),
                    )
                    .values(revoked_at=now)
                )
                failure = invalid_grant()
            elif not await _user_admitted(session, user_id, config):
                await session.execute(
                    update(grants)
                    .where(grants.c.refresh_digest == values["refresh_digest"])
                    .values(revoked_at=now)
                )
                failure = invalid_grant()
    if failure is not None:
        raise failure
    return response


async def revoke_token(session, form):
    """RFC 7009: revoke the Connected app a token belongs to. Always succeeds."""
    token = form.get("token") or ""
    async with session.begin():
        client = await _client(session, form.get("client_id"))
        if client is None:
            raise OAuthError("invalid_client", "Unknown client.", 401)
        await session.execute(
            update(grants)
            .where(
                (grants.c.access_digest == digest(token))
                | (grants.c.refresh_digest == digest(token)),
                grants.c.client_id == client["id"],
                grants.c.revoked_at.is_(None),
            )
            .values(revoked_at=func.now())
        )


async def list_grants(session, actor):
    async with read_snapshot(session):
        current = await revalidate_actor(session, browser_only(actor), lock=False)
        rows = (
            (
                await session.execute(
                    select(
                        grants.c.uuid,
                        clients.c.client_name,
                        grants.c.created_at,
                        grants.c.refresh_expires_at,
                    )
                    .join(clients, clients.c.id == grants.c.client_id)
                    .where(
                        grants.c.user_id == current.user_id,
                        grants.c.revoked_at.is_(None),
                        grants.c.refresh_expires_at > func.now(),
                    )
                    .order_by(grants.c.id)
                )
            )
            .mappings()
            .all()
        )
    return [
        {
            "id": str(row["uuid"]),
            "client_name": row["client_name"],
            "created_at": row["created_at"],
            "expires_at": row["refresh_expires_at"],
        }
        for row in rows
    ]


async def disconnect(session, actor, grant_uuid):
    async with session.begin():
        current = await revalidate_actor(session, browser_only(actor), lock=True)
        found = await session.scalar(
            update(grants)
            .where(grants.c.uuid == grant_uuid, grants.c.user_id == current.user_id)
            .values(revoked_at=func.coalesce(grants.c.revoked_at, func.now()))
            .returning(grants.c.uuid)
        )
    if found is None:
        raise RejectionError(
            "connection_not_found", "Connected app is unavailable.", 404
        )
    return {"id": str(grant_uuid), "disconnected": True}
