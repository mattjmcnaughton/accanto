"""Pure hosted MCP OAuth rules: PKCE, redirect URIs and token kinds."""

import pytest

from accanto.mcp_auth import credential_kind
from accanto.services.oauth import (
    ACCESS_PREFIX,
    REFRESH_PREFIX,
    pkce_matches,
    redirect_allowed,
    valid_redirect_uri,
)


def test_pkce_matches_the_rfc_7636_example_only():
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert pkce_matches(verifier, challenge)
    assert not pkce_matches(verifier[:-1] + "V", challenge)
    # The challenge itself, a too-short verifier or a non-string never match.
    assert not pkce_matches(challenge, challenge)
    assert not pkce_matches(verifier[:42], challenge)
    assert not pkce_matches(None, challenge)


@pytest.mark.parametrize(
    ("uri", "valid"),
    [
        ("https://client.example.test/callback", True),
        ("http://127.0.0.1:8123/callback", True),
        ("http://localhost/callback", True),
        ("http://[::1]:9000/cb", True),
        ("http://client.example.test/callback", False),
        ("http://127.0.0.1.example.test/cb", False),
        ("myapp://callback", False),
        ("javascript:alert(1)", False),
        ("https://client.example.test/cb#fragment", False),
        ("https://user:secret@client.example.test/cb", False),
        ("https:///no-host", False),
        ("https://client.example.test:99999/cb", False),
    ],
)
def test_redirect_uri_registration(uri, valid):
    assert valid_redirect_uri(uri) is valid


def test_redirects_match_exactly_except_the_loopback_port():
    registered = ["https://client.example.test/cb", "http://127.0.0.1/cb?x=1"]
    assert redirect_allowed(registered, "https://client.example.test/cb")
    assert not redirect_allowed(registered, "https://client.example.test/cb/")
    assert not redirect_allowed(registered, "https://client.example.test:444/cb")
    assert redirect_allowed(registered, "http://127.0.0.1:50123/cb?x=1")
    assert not redirect_allowed(registered, "http://127.0.0.1:50123/cb?x=2")
    assert not redirect_allowed(registered, "http://localhost:50123/cb?x=1")
    assert not redirect_allowed(registered, "https://127.0.0.1:50123/cb?x=1")


def test_only_access_tokens_resolve_as_connected_apps():
    assert credential_kind(ACCESS_PREFIX + "abc") == "oauth"
    # A refresh token is never accepted as a Bearer credential.
    assert credential_kind(REFRESH_PREFIX + "abc") == "api_key"
    assert credential_kind("plain-api-key") == "api_key"
