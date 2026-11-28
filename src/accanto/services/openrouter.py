"""Model resolution for the built-in agent (TDD 03), after aleph's openrouter.py.

A thin factory: pydantic-ai's OpenRouter provider owns the protocol. Built models
are cached per model id and key digest so each request does not open a new HTTP
pool. The key is always the calling User's own or provisioned key
(services.agent_keys); there is no operator key. Every request is routed only
to zero-data-retention endpoints (PRD AG-04, AG-09).
"""

import hashlib
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from pydantic import SecretStr

if TYPE_CHECKING:
    from pydantic_ai.models import Model
    from pydantic_ai.models.openrouter import OpenRouterModel

STUB_MODEL_ID = "stub"
_cache: "dict[tuple[str, str], OpenRouterModel]" = {}
# One model per active key; past this, rotated keys are dropped with the rest.
MAX_CACHED = 64


class AgentUnavailableError(Exception):
    """The agent cannot run with this configuration; the message is safe to show."""


def agent_model_id(config) -> str:
    """The configured model id, refusing stub on a public HTTPS origin."""
    model_id = config.agent_model.strip()
    if not model_id:
        raise AgentUnavailableError("An operator must set AGENT_MODEL.")
    if model_id == STUB_MODEL_ID:
        origin = urlsplit(config.browser_origin or "")
        if origin.scheme == "https" and origin.hostname not in {
            "localhost",
            "127.0.0.1",
            "test",
        }:
            raise AgentUnavailableError("AGENT_MODEL=stub is for tests only.")
    return model_id


def resolve_model(config, key: SecretStr | None) -> "Model":
    """The model for one User's call; key is their OpenRouter key (None for stub)."""
    # Imported here: pydantic-ai and openai cost seconds of startup on the Box, and
    # Settings reads (provider_label) do not need them.
    from pydantic_ai.models.openrouter import OpenRouterModel, OpenRouterModelSettings
    from pydantic_ai.providers.openrouter import OpenRouterProvider

    from accanto.services.stub_model import build_stub_model

    model_id = agent_model_id(config)
    if model_id == STUB_MODEL_ID:
        return build_stub_model()
    # Never build without a key: the provider would read OPENROUTER_API_KEY
    # from the environment and bill whoever owns it.
    if key is None or not key.get_secret_value():
        raise AgentUnavailableError("Add your OpenRouter key in Settings.")
    secret = key.get_secret_value()
    cached = (model_id, hashlib.sha256(secret.encode()).hexdigest())
    model = _cache.get(cached)
    if model is None:
        if len(_cache) >= MAX_CACHED:
            _cache.clear()
        model = OpenRouterModel(
            model_id,
            provider=OpenRouterProvider(api_key=secret),
            settings=OpenRouterModelSettings(
                openrouter_provider={"zdr": True, "data_collection": "deny"}
            ),
        )
        _cache[cached] = model
    return model


def provider_label(config) -> str:
    """What Settings shows the owner before they opt in."""
    try:
        model_id = agent_model_id(config)
    except AgentUnavailableError:
        return "Not configured"
    if model_id == STUB_MODEL_ID:
        return "Deterministic test model (no provider; nothing leaves Accanto)"
    return f"{model_id} through OpenRouter, zero-data-retention endpoints only"
