"""Per-user OpenRouter keys for the built-in agent (TDD 24).

A User's messages and the inbox proposal runs they start use their own key
(pasted in Settings) or one the operator provisioned with a spend limit. There
is no operator key: without one a User cannot use a real model (the stub test
model needs none). Only a browser session sets or removes an own key;
provisioning is an operator command (python -m accanto.agent_keys). Every key is
routed to zero-data-retention endpoints by services.openrouter.

The key is Fernet ciphertext at rest, decrypted only to build a model or read its
spend, and held as SecretStr. It is never returned, logged or put in an error;
reads show its last four characters.
"""

from decimal import Decimal

import structlog
from cryptography.fernet import InvalidToken
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select

from accanto.integrations.openrouter import RESETS, OpenRouterKeyError, OpenRouterKeys
from accanto.models import agent as a
from accanto.models import monthly as m
from accanto.services.access import RejectionError, lock_user, revalidate_actor
from accanto.services.api_keys import browser_only
from accanto.services.inbox import cipher
from accanto.services.openrouter import (
    STUB_MODEL_ID,
    AgentUnavailableError,
    agent_model_id,
)

log = structlog.get_logger(__name__)
PREFIX = "sk-or-"
# What a provisioned key may spend unless the operator says otherwise.
DEFAULT_LIMIT_USD = Decimal("10")
DEFAULT_RESET = "monthly"


def client(config, transport=None) -> OpenRouterKeys:
    return OpenRouterKeys(base_url=config.openrouter_api_url, transport=transport)


def rejection(error: OpenRouterKeyError) -> RejectionError:
    return RejectionError(error.code, error.message, error.status)


async def _row(session, user_id: int):
    return (
        (
            await session.execute(
                select(a.model_keys).where(a.model_keys.c.user_id == user_id)
            )
        )
        .mappings()
        .first()
    )


def _decrypt(row, config) -> SecretStr:
    try:
        return SecretStr(
            cipher(config.source_secret_key).decrypt(row["ciphertext"]).decode()
        )
    except InvalidToken:
        raise RejectionError(
            "model_key_unreadable",
            "Your saved OpenRouter key can no longer be read. Paste it again in "
            "Settings.",
            409,
        ) from None


async def key_for(session, user_id: int, config) -> SecretStr | None:
    """The User's own or provisioned key, inside the caller's transaction."""
    row = await _row(session, user_id)
    return None if row is None else _decrypt(row, config)


async def model_key(session, user_id: int, config) -> SecretStr | None:
    """The key a User's model calls run with: theirs, or None for the stub test
    model. Without one a real model is refused."""
    try:
        model_id = agent_model_id(config)
    except AgentUnavailableError as error:
        raise RejectionError("agent_unavailable", str(error), 503) from None
    key = await key_for(session, user_id, config)
    if key is None and model_id != STUB_MODEL_ID:
        raise RejectionError(
            "model_key_required",
            "Add your OpenRouter key in Settings to use Vicino.",
            403,
        )
    return key


def _view(row) -> dict:
    return {
        "source": row["source"] if row else None,
        "hint": row["hint"] if row else None,
        "limit_usd": None
        if row is None or row["limit_usd"] is None
        else str(row["limit_usd"]),
        "limit_reset": row["limit_reset"] if row else None,
    }


async def read(session, token, config) -> dict:
    async with session.begin():
        actor = browser_only(await revalidate_actor(session, token, lock=False))
        return _view(await _row(session, actor.user_id))


async def save_own(session, token, key: str, config, transport=None) -> dict:
    """Check the key with OpenRouter, then store it encrypted, replacing an own
    key. A provisioned key stays until the operator revokes it."""
    key = key.strip()
    if not key.startswith(PREFIX) or not 20 <= len(key) <= 400:
        raise RejectionError(
            "model_key_invalid", "Paste an OpenRouter key; it starts with sk-or-.", 422
        )
    fernet = cipher(config.source_secret_key)
    async with session.begin():
        actor = browser_only(await revalidate_actor(session, token, lock=False))
        if (row := await _row(session, actor.user_id)) and row["source"] != "own":
            raise _provisioned()
    try:
        await client(config, transport).usage(key)
    except OpenRouterKeyError as error:
        raise rejection(error) from None
    async with session.begin():
        actor = browser_only(await revalidate_actor(session, token, lock=True))
        await lock_user(session, actor.user_id)
        row = await _row(session, actor.user_id)
        if row and row["source"] != "own":
            raise _provisioned()
        await session.execute(
            delete(a.model_keys).where(a.model_keys.c.user_id == actor.user_id)
        )
        await session.execute(
            insert(a.model_keys).values(
                user_id=actor.user_id,
                source="own",
                ciphertext=fernet.encrypt(key.encode()).decode(),
                hint=key[-4:],
            )
        )
        log.info("model_key_saved", source="own")
        return _view(await _row(session, actor.user_id))


def _provisioned() -> RejectionError:
    return RejectionError(
        "model_key_provisioned",
        "Your OpenRouter key is provided for you. Ask the operator to change it.",
        409,
    )


async def remove_own(session, token, config) -> dict:
    async with session.begin():
        actor = browser_only(await revalidate_actor(session, token, lock=True))
        await lock_user(session, actor.user_id)
        row = await _row(session, actor.user_id)
        if row and row["source"] != "own":
            raise _provisioned()
        await session.execute(
            delete(a.model_keys).where(a.model_keys.c.user_id == actor.user_id)
        )
        if row:
            log.info("model_key_removed", source="own")
        return _view(None)


async def usage(session, token, config, transport=None) -> dict:
    """Spend on the User's key, read live from OpenRouter."""
    async with session.begin():
        actor = browser_only(await revalidate_actor(session, token, lock=False))
        key = await key_for(session, actor.user_id, config)
    if key is None:
        return {"source": None}
    try:
        spend = await client(config, transport).usage(key.get_secret_value())
    except OpenRouterKeyError as error:
        raise rejection(error) from None
    return {
        "source": "key",
        "usd_today": spend.daily,
        "usd_week": spend.weekly,
        "usd_month": spend.monthly,
        "usd_total": spend.total,
        "limit_usd": spend.limit,
        "remaining_usd": spend.remaining,
        "limit_reset": spend.reset,
    }


# Operator commands: python -m accanto.agent_keys ------------------------------


def _management(config) -> str:
    key = config.openrouter_management_key.get_secret_value()
    if not key:
        raise RejectionError(
            "management_key_unconfigured",
            "Set OPENROUTER_MANAGEMENT_KEY to provision keys.",
            503,
        )
    return key


async def _user(session, email: str):
    rows = (
        (
            await session.execute(
                select(m.users.c.id, m.users.c.uuid).where(
                    func.lower(m.users.c.email) == email.strip().lower()
                )
            )
        )
        .mappings()
        .all()
    )
    if len(rows) != 1:
        raise RejectionError(
            "user_not_found", "No single User has signed in with that email.", 404
        )
    return rows[0]


async def provision(
    session, email: str, limit_usd: Decimal, reset: str | None, config, transport=None
) -> dict:
    """Create a key in OpenRouter with this spend limit and give it to the User.
    Refuses a User who already has a key: revoke it, or they remove their own."""
    if reset is not None and reset not in RESETS:
        raise RejectionError("invalid_reset", "Reset is daily, weekly or monthly.", 422)
    if limit_usd < 0:
        raise RejectionError("invalid_limit", "The limit cannot be negative.", 422)
    management = _management(config)
    fernet = cipher(config.source_secret_key)
    async with session.begin():
        user = await _user(session, email)
        if await _row(session, user["id"]):
            raise RejectionError(
                "model_key_exists", "That User already has an OpenRouter key.", 409
            )
    keys = client(config, transport)
    try:
        key, key_hash = await keys.create(
            management, f"accanto user {user['uuid']}", float(limit_usd), reset
        )
    except OpenRouterKeyError as error:
        raise rejection(error) from None
    try:
        async with session.begin():
            await lock_user(session, user["id"])
            await session.execute(
                insert(a.model_keys).values(
                    user_id=user["id"],
                    source="provisioned",
                    ciphertext=fernet.encrypt(key.encode()).decode(),
                    hint=key[-4:],
                    openrouter_hash=key_hash,
                    limit_usd=limit_usd,
                    limit_reset=reset,
                )
            )
    except Exception:
        # Nothing stored it, so nothing would ever revoke it.
        await keys.delete(management, key_hash)
        raise
    log.info("model_key_saved", source="provisioned")
    return {
        "user_id": str(user["uuid"]),
        "hint": key[-4:],
        "limit_usd": str(limit_usd),
        "limit_reset": reset,
    }


async def revoke(session, email: str, config, transport=None) -> dict:
    """Delete the User's provisioned key in OpenRouter, then here. They cannot
    use a real model until they get or add another."""
    management = _management(config)
    async with session.begin():
        user = await _user(session, email)
        row = await _row(session, user["id"])
    if row is None or row["source"] != "provisioned":
        raise RejectionError(
            "model_key_not_provisioned", "That User has no provisioned key.", 404
        )
    try:
        await client(config, transport).delete(management, row["openrouter_hash"])
    except OpenRouterKeyError as error:
        raise rejection(error) from None
    async with session.begin():
        await session.execute(
            delete(a.model_keys).where(a.model_keys.c.id == row["id"])
        )
    log.info("model_key_removed", source="provisioned")
    return {"user_id": str(user["uuid"]), "revoked": True}
