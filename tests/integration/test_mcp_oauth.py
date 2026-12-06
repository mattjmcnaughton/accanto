"""Hosted MCP OAuth over real HTTP and PostgreSQL: discovery, registration,
consent, PKCE, token rotation, replay, revocation and the /mcp-only boundary.

Synthetic data only; set ACCANTO_TEST_DATABASE_URL to an isolated migrated DB.
"""

import asyncio
import base64
import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.config import Settings
from accanto.db import get_session
from accanto.models import monthly as m
from accanto.models import oauth as o
from accanto.services.access import issue_session
from accanto.services.api_keys import issue_key
from accanto.services.browser_auth import csrf_token
from tests.integration.test_mcp import MCPProtocol

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Requires isolated migrated PostgreSQL")

ORIGIN = "https://accanto.test"
CALLBACK = "https://client.example.test/callback"
LOOPBACK = "http://127.0.0.1/callback"


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    return verifier, challenge


def query(url):
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def test_mcp_oauth_protocol():
    asyncio.run(scenario())


async def scenario():
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    email = f"oauth-{uuid4().hex[:8]}@example.test"
    config = Settings(
        _env_file=None,
        database_url=URL,
        browser_origin=ORIGIN,
        browser_csrf_secret="synthetic-csrf-secret-at-least-32-characters",
        oidc_allowed_emails=[email],
    )
    async with sessions() as db, db.begin():
        user = await db.scalar(
            insert(m.users)
            .values(issuer="oauth-test", subject=str(uuid4()), email=email)
            .returning(m.users.c.id)
        )
        entity = await db.scalar(
            insert(m.entities)
            .values(owner_id=user, name="Synthetic OAuth Entity", time_zone="UTC")
            .returning(m.entities.c.uuid)
        )
        browser = await issue_session(db, user)
        key = await issue_key(db, user, "Synthetic key")

    app = create_app()
    app.state.auth_settings = config
    app.state.sessions = sessions

    async def dependency():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_session] = dependency
    csrf = csrf_token(browser["token"], config)
    signed_in = {"accanto_session": browser["token"]}
    write = {"Origin": ORIGIN, "X-CSRF-Token": csrf}

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN
        ) as http,
    ):

        def mcp(token):
            return MCPProtocol(http, token)

        # Discovery from a bare 401 (RFC 9728), then both metadata documents.
        bare = await mcp("").request("tools/list", headers={})
        assert bare.status_code == 401
        challenge = bare.headers["www-authenticate"]
        assert (
            f'resource_metadata="{ORIGIN}/.well-known/oauth-protected-resource/mcp"'
            in challenge
        )
        assert "invalid_token" not in challenge
        wrong = await mcp("acc_oat_nope").request("tools/list")
        assert 'error="invalid_token"' in wrong.headers["www-authenticate"]
        resource = (await http.get("/.well-known/oauth-protected-resource/mcp")).json()
        assert resource["resource"] == ORIGIN + "/mcp"
        assert resource["authorization_servers"] == [ORIGIN]
        server = (await http.get("/.well-known/oauth-authorization-server")).json()
        assert server["issuer"] == ORIGIN
        assert server["code_challenge_methods_supported"] == ["S256"]
        assert server["token_endpoint_auth_methods_supported"] == ["none"]

        # Registration: public clients with HTTPS or loopback redirects only.
        for uris in (
            ["http://client.example.test/cb"],
            ["myapp://callback"],
            [CALLBACK + "#frag"],
            ["https://user:pw@client.example.test/cb"],
            [],
        ):
            refused = await http.post("/oauth/register", json={"redirect_uris": uris})
            assert refused.status_code == 400, uris
        secret_client = await http.post(
            "/oauth/register",
            json={
                "redirect_uris": [CALLBACK],
                "token_endpoint_auth_method": "client_secret_basic",
            },
        )
        assert secret_client.status_code == 400
        registered = await http.post(
            "/oauth/register",
            json={"redirect_uris": [CALLBACK, LOOPBACK], "client_name": "Synthetic AI"},
        )
        assert registered.status_code == 201, registered.text
        client_id = registered.json()["client_id"]
        assert "client_secret" not in registered.json()

        async def authorize(**overrides):
            verifier, code_challenge = pkce()
            params = {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": CALLBACK,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
                "state": "synthetic-state",
                "scope": "mcp",
                "resource": ORIGIN + "/mcp",
                **overrides,
            }
            params = {k: v for k, v in params.items() if v is not None}
            response = await http.get("/oauth/authorize", params=params)
            http.cookies.clear()
            return response, verifier

        # Before trust: never redirect to the client.
        untrusted, _ = await authorize(client_id="acc_client_unknown")
        assert untrusted.headers["location"] == "/connect?error=invalid_client"
        unlisted, _ = await authorize(redirect_uri="https://evil.example.test/cb")
        assert unlisted.headers["location"] == "/connect?error=invalid_redirect_uri"
        # Anyone can register a redirect URI, so no invalid request redirects.
        for overrides, error in (
            ({"code_challenge_method": "plain"}, "invalid_request"),
            ({"code_challenge": "short"}, "invalid_request"),
            ({"resource": "https://other.example.test/mcp"}, "invalid_target"),
            ({"scope": "mcp admin"}, "invalid_scope"),
            ({"response_type": "token"}, "unsupported_response_type"),
            ({"state": "s" * 2001}, "invalid_request"),
        ):
            response, _ = await authorize(**overrides)
            assert response.headers["location"] == f"/connect?error={error}"
            assert "accanto_oauth" not in response.cookies

        async def consent(approve=True, redirect_uri=None, **overrides):
            """Authorize, then answer in the signed-in browser."""
            response, verifier = await authorize(
                **({"redirect_uri": redirect_uri} if redirect_uri else {}), **overrides
            )
            assert response.status_code == 303, response.text
            assert response.headers["location"] == "/connect"
            binding = response.cookies["accanto_oauth"]
            cookies = {**signed_in, "accanto_oauth": binding}
            details = await http.get("/api/oauth/consent", cookies=cookies)
            assert details.status_code == 200, details.text
            answered = await http.post(
                "/api/oauth/consent",
                json={"approve": approve},
                cookies=cookies,
                headers=write,
            )
            assert answered.status_code == 200, answered.text
            return details.json(), answered.json()["redirect_to"], verifier, cookies

        async def exchange(code, verifier, redirect_uri=CALLBACK, **extra):
            return await http.post(
                "/oauth/token",
                data={
                    "grant_type": "authorization_code",
                    "client_id": client_id,
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "code_verifier": verifier,
                    "resource": ORIGIN + "/mcp",
                    **extra,
                },
            )

        async def refresh(token):
            return await http.post(
                "/oauth/token",
                data={
                    "grant_type": "refresh_token",
                    "client_id": client_id,
                    "refresh_token": token,
                },
            )

        # Consent needs a signed-in browser, its CSRF token and the binding cookie.
        pending, _ = await authorize()
        binding = pending.cookies["accanto_oauth"]
        anonymous = await http.get(
            "/api/oauth/consent", cookies={"accanto_oauth": binding}
        )
        assert anonymous.status_code == 401
        by_key = await http.get(
            "/api/oauth/consent",
            cookies={"accanto_oauth": binding},
            headers={"Authorization": f"Bearer {key['key']}"},
        )
        assert by_key.status_code == 403
        forged = await http.post(
            "/api/oauth/consent",
            json={"approve": True},
            cookies={**signed_in, "accanto_oauth": binding},
            headers={"Origin": "https://evil.example.test", "X-CSRF-Token": csrf},
        )
        assert forged.status_code == 403
        other_browser = await http.get("/api/oauth/consent", cookies=signed_in)
        assert other_browser.status_code == 404

        # Deny: access_denied to the client, and the request cannot be reused.
        _, denied, _, cookies = await consent(approve=False)
        assert query(denied) == {
            "error": "access_denied",
            "state": "synthetic-state",
            "iss": ORIGIN,
        }
        again = await http.post(
            "/api/oauth/consent", json={"approve": True}, cookies=cookies, headers=write
        )
        assert again.status_code == 404

        # Approve, then a wrong verifier: no token, and the code is spent.
        details, approved, _, _ = await consent()
        assert details["client_name"] == "Synthetic AI"
        assert details["redirect_host"] == "client.example.test"
        assert details["loopback"] is False
        assert details["account_email"] == email
        code = query(approved)["code"]
        assert query(approved)["iss"] == ORIGIN
        assert (await exchange(code, pkce()[0])).json()["error"] == "invalid_grant"

        # Approve and exchange; the token reaches /mcp and only /mcp.
        _, approved, verifier, _ = await consent()
        code = query(approved)["code"]
        assert (await exchange(code, verifier, LOOPBACK)).status_code == 400
        _, approved, verifier, _ = await consent()
        code = query(approved)["code"]
        issued = await exchange(code, verifier)
        assert issued.status_code == 200, issued.text
        assert issued.headers["cache-control"] == "no-store"
        tokens = issued.json()
        assert tokens["token_type"] == "Bearer" and tokens["scope"] == "mcp"
        assert tokens["expires_in"] == 3600
        listed = await mcp(tokens["access_token"]).call("get_context")
        assert [e["id"] for e in listed["entities"]] == [str(entity)]
        rest = await http.get(
            f"/api/entities/{entity}/settings",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert rest.status_code == 401
        # API keys keep working at /mcp.
        assert (await mcp(key["key"]).request("tools/list")).status_code == 200

        # A replayed code revokes the Connected app it created.
        replay = await exchange(code, verifier)
        assert replay.json()["error"] == "invalid_grant"
        revoked = await mcp(tokens["access_token"]).request("tools/list")
        assert revoked.status_code == 401
        assert (await refresh(tokens["refresh_token"])).status_code == 400

        # Loopback redirects may use any port (RFC 8252 §7.3).
        _, approved, verifier, _ = await consent(
            redirect_uri="http://127.0.0.1:43123/callback"
        )
        assert approved.startswith("http://127.0.0.1:43123/callback?")
        tokens = (
            await exchange(
                query(approved)["code"], verifier, "http://127.0.0.1:43123/callback"
            )
        ).json()

        # Expired access tokens get invalid_token; refresh rotates both tokens.
        async with sessions() as db, db.begin():
            await db.execute(
                update(o.grants)
                .where(o.grants.c.user_id == user, o.grants.c.revoked_at.is_(None))
                .values(access_expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
        expired = await mcp(tokens["access_token"]).request("tools/list")
        assert expired.status_code == 401
        assert 'error="invalid_token"' in expired.headers["www-authenticate"]
        rotated = await refresh(tokens["refresh_token"])
        assert rotated.status_code == 200, rotated.text
        fresh = rotated.json()
        assert fresh["refresh_token"] != tokens["refresh_token"]
        assert (await mcp(fresh["access_token"]).request("tools/list")).status_code == (
            200
        )
        # Another client cannot use this refresh token.
        other = (
            await http.post("/oauth/register", json={"redirect_uris": [CALLBACK]})
        ).json()["client_id"]
        stolen = await http.post(
            "/oauth/token",
            data={
                "grant_type": "refresh_token",
                "client_id": other,
                "refresh_token": fresh["refresh_token"],
            },
        )
        assert stolen.json()["error"] == "invalid_grant"
        # Presenting the replaced refresh token disconnects the app.
        reused = await refresh(tokens["refresh_token"])
        assert reused.json()["error"] == "invalid_grant"
        assert (await mcp(fresh["access_token"]).request("tools/list")).status_code == (
            401
        )
        assert (await refresh(fresh["refresh_token"])).status_code == 400

        # Settings: list and disconnect Connected apps (browser session only).
        _, approved, verifier, _ = await consent()
        tokens = (await exchange(query(approved)["code"], verifier)).json()
        connections = await http.get("/api/oauth/connections", cookies=signed_in)
        assert [c["client_name"] for c in connections.json()] == ["Synthetic AI"]
        by_key = await http.get(
            "/api/oauth/connections",
            headers={"Authorization": f"Bearer {key['key']}"},
        )
        assert by_key.status_code == 403
        grant_id = connections.json()[0]["id"]
        gone = await http.delete(
            f"/api/oauth/connections/{grant_id}", cookies=signed_in, headers=write
        )
        assert gone.status_code == 200, gone.text
        assert (
            await mcp(tokens["access_token"]).request("tools/list")
        ).status_code == (401)
        assert (await refresh(tokens["refresh_token"])).status_code == 400
        assert (
            await http.get("/api/oauth/connections", cookies=signed_in)
        ).json() == []

        # RFC 7009 revocation by the client.
        _, approved, verifier, _ = await consent()
        tokens = (await exchange(query(approved)["code"], verifier)).json()
        revoke = await http.post(
            "/oauth/revoke",
            data={"client_id": client_id, "token": tokens["refresh_token"]},
        )
        assert revoke.status_code == 200
        assert (
            await mcp(tokens["access_token"]).request("tools/list")
        ).status_code == (401)

        # Removing the email from the allowlist ends refresh and new approvals.
        _, approved, verifier, _ = await consent()
        tokens = (await exchange(query(approved)["code"], verifier)).json()
        app.state.auth_settings = config.model_copy(update={"oidc_allowed_emails": []})
        assert (await refresh(tokens["refresh_token"])).json()["error"] == (
            "invalid_grant"
        )
        response, _ = await authorize()
        refused = await http.post(
            "/api/oauth/consent",
            json={"approve": True},
            cookies={**signed_in, "accanto_oauth": response.cookies["accanto_oauth"]},
            headers=write,
        )
        assert refused.status_code == 403
        app.state.auth_settings = config

        # At most ten approvals per User per hour.
        statuses = []
        for _ in range(4):
            response, _ = await authorize()
            statuses.append(
                (
                    await http.post(
                        "/api/oauth/consent",
                        json={"approve": True},
                        cookies={
                            **signed_in,
                            "accanto_oauth": response.cookies["accanto_oauth"],
                        },
                        headers=write,
                    )
                ).status_code
            )
        assert 429 in statuses

        # The consent page cannot be framed.
        page = await http.get("/connect")
        assert page.headers["content-security-policy"] == "frame-ancestors 'none'"
        assert page.headers["x-frame-options"] == "DENY"
    await engine.dispose()
