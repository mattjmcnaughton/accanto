"""The signed-in User's OpenRouter key for the built-in agent (TDD 24): browser only.

The key is accepted once and never returned; reads show its last four characters.
API keys, MCP and agents cannot reach these routes.
"""

from fastapi import APIRouter, Request

from accanto.dtos.agent import ModelKeyInput
from accanto.routers.authentication import BrowserToken, Session
from accanto.services import agent_keys

router = APIRouter(prefix="/api/agent-key", tags=["agent"])


def _transport(request: Request):
    return getattr(request.app.state, "openrouter_transport", None)


@router.get("")
async def get_key(request: Request, session: Session, actor: BrowserToken):
    return await agent_keys.read(session, actor, request.app.state.auth_settings)


@router.put("")
async def put_key(
    body: ModelKeyInput, request: Request, session: Session, actor: BrowserToken
):
    """Check the key with OpenRouter, then store it encrypted."""
    return await agent_keys.save_own(
        session,
        actor,
        body.key.get_secret_value(),
        request.app.state.auth_settings,
        _transport(request),
    )


@router.delete("")
async def delete_key(request: Request, session: Session, actor: BrowserToken):
    return await agent_keys.remove_own(session, actor, request.app.state.auth_settings)


@router.get("/usage")
async def get_usage(request: Request, session: Session, actor: BrowserToken):
    """Spend on the User's key from OpenRouter; {"source": null} without one."""
    return await agent_keys.usage(
        session, actor, request.app.state.auth_settings, _transport(request)
    )
