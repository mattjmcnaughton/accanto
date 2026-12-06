"""Hosted MCP OAuth endpoints; the rules live in services/oauth.py.

Protocol endpoints (discovery, registration, authorize, token, revoke) read
no cookies except authorize's binding cookie, and never a session: a Connected
app is approved only through the browser consent API below, which requires a
signed-in session with the same CSRF checks as every other browser write.
"""

import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import Field

from accanto.dtos.monthly import Input
from accanto.routers.authentication import BrowserToken, Session
from accanto.routers.browser_auth import no_store, set_cookie
from accanto.services import oauth
from accanto.services.oauth import OAuthError, UntrustedRequestError

router = APIRouter(tags=["MCP OAuth"])
# Binds a pending authorization to the browser that started it.
BINDING_COOKIE = "accanto_oauth"
CONSENT_PAGE = "/connect"
MAX_BODY = 16_384
FORM_ONLY = "Send each parameter once, form-encoded."


def _json(body, status=200):
    return JSONResponse(
        body,
        status_code=status,
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


def _error(error: OAuthError):
    return _json(
        {"error": error.error, "error_description": error.description}, error.status
    )


def _config(request: Request):
    return request.app.state.auth_settings


def _single(items) -> dict[str, str] | None:
    """Parameters sent more than once are refused (RFC 6749 §3.1)."""
    values: dict[str, str] = {}
    for key, value in items:
        if key in values or not isinstance(value, str):
            return None
        values[key] = value
    return values


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def protected_resource(request: Request):
    try:
        return _json(oauth.protected_resource_metadata(_config(request)))
    except OAuthError as error:
        return _error(error)


@router.get("/.well-known/oauth-authorization-server")
async def authorization_server(request: Request):
    try:
        return _json(oauth.authorization_server_metadata(_config(request)))
    except OAuthError as error:
        return _error(error)


@router.post("/oauth/register")
async def register(request: Request, session: Session):
    body = await request.body()
    if len(body) > MAX_BODY:
        return _error(OAuthError("invalid_client_metadata", "Request is too large."))
    try:
        metadata = json.loads(body)
    except ValueError:
        metadata = None
    try:
        return _json(
            await oauth.register_client(session, metadata, _config(request)), 201
        )
    except OAuthError as error:
        return _error(error)


@router.get("/oauth/authorize")
async def authorize(request: Request, session: Session):
    query = _single(request.query_params.multi_items())
    try:
        if query is None:
            raise UntrustedRequestError("invalid_request")
        binding = await oauth.begin_authorization(session, query, _config(request))
    except UntrustedRequestError as untrusted:
        # Never redirect to a client before the person has answered.
        return no_store(
            RedirectResponse(
                f"{CONSENT_PAGE}?error={untrusted.reason}", status_code=303
            )
        )
    except OAuthError:
        return no_store(
            RedirectResponse(f"{CONSENT_PAGE}?error=unavailable", status_code=303)
        )
    response = no_store(RedirectResponse(CONSENT_PAGE, status_code=303))
    set_cookie(response, BINDING_COOKIE, binding, 600)
    return response


async def _form(request: Request) -> dict[str, str] | None:
    content_type = request.headers.get("content-type", "").split(";")[0].strip()
    if content_type != "application/x-www-form-urlencoded":
        return None
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return None
    return _single((await request.form()).multi_items())


@router.post("/oauth/token")
async def token(request: Request, session: Session):
    form = await _form(request)
    if form is None:
        return _error(OAuthError("invalid_request", FORM_ONLY))
    try:
        return _json(await oauth.exchange(session, form, _config(request)))
    except OAuthError as error:
        return _error(error)


@router.post("/oauth/revoke")
async def revoke(request: Request, session: Session):
    form = await _form(request)
    if form is None:
        return _error(OAuthError("invalid_request", FORM_ONLY))
    try:
        await oauth.revoke_token(session, form)
    except OAuthError as error:
        return _error(error)
    return _json({})


@router.get("/api/oauth/consent")
async def consent(request: Request, session: Session, actor: BrowserToken):
    return await oauth.consent_details(
        session, actor, request.cookies.get(BINDING_COOKIE)
    )


class ConsentAnswer(Input):
    approve: Annotated[bool, Field(strict=True)]


@router.post("/api/oauth/consent")
async def answer(
    body: ConsentAnswer, request: Request, session: Session, actor: BrowserToken
):
    url = await oauth.answer_consent(
        session,
        actor,
        request.cookies.get(BINDING_COOKIE),
        body.approve,
        _config(request),
    )
    response = JSONResponse({"redirect_to": url})
    response.delete_cookie(
        BINDING_COOKIE, secure=True, httponly=True, samesite="lax", path="/"
    )
    return response


@router.get("/api/oauth/connections")
async def connections(session: Session, actor: BrowserToken):
    return await oauth.list_grants(session, actor)


@router.delete("/api/oauth/connections/{grant_id}")
async def disconnect(grant_id: UUID, session: Session, actor: BrowserToken):
    return await oauth.disconnect(session, actor, grant_id)
