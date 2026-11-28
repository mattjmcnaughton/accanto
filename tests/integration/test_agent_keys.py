"""Per-user OpenRouter keys (TDD 24) over HTTP with real PostgreSQL.

There is no operator key. An owner saves their own key, a member of the same
Entity gets a provisioned one ($10 a month by default), and each one's turns run
on their own key; without a key a real model is refused. The keys never appear
in a response, the database in the clear, or the logs. A fake OpenRouter serves
the key routes; the stub model answers but is told it is a real one. Every key,
email and name is invented.
"""

import asyncio
import os
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.config import settings
from accanto.db import get_session
from accanto.models import agent as a
from accanto.models import monthly as m
from accanto.services import agent_keys
from accanto.services.access import RejectionError, issue_session
from accanto.services.agent import AgentTurns
from accanto.services.api_keys import issue_key
from accanto.services.browser_auth import csrf_token
from accanto.services.openrouter import resolve_model
from tests.fakes.openrouter_server import MANAGEMENT_KEY, FakeOpenRouter, synthetic_key

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Requires isolated Postgres")


def test_agent_keys(capfd):
    secrets = asyncio.run(scenario())
    out, err = capfd.readouterr()
    for secret in secrets:
        assert secret not in out + err, f"log contains {secret[:12]}"
    assert "model_key_saved" in out + err


async def scenario() -> list[str]:
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL, hide_parameters=True)
    sessions = async_sessionmaker(engine)
    suffix = uuid4().hex[:10]
    owner_email = f"owner-{suffix}@example.test"
    member_email = f"member-{suffix}@example.test"
    async with sessions() as db, db.begin():
        owner, member = [
            await db.scalar(
                insert(m.users)
                .values(issuer="key-test", subject=str(uuid4()), email=email)
                .returning(m.users.c.id)
            )
            for email in (owner_email, member_email)
        ]
        entity = await db.scalar(
            insert(m.entities)
            .values(owner_id=owner, name="Synthetic key Entity", time_zone="UTC")
            .returning(m.entities.c.uuid)
        )
        entity_id = await db.scalar(
            select(m.entities.c.id).where(m.entities.c.uuid == entity)
        )
        await db.execute(
            insert(m.members).values(
                entity_id=entity_id, user_id=member, name="Synthetic member"
            )
        )
        api = await issue_key(db, owner, "Synthetic key-test API key")
        owner_session = await issue_session(db, owner)
        member_session = await issue_session(db, member)

    fake = FakeOpenRouter()
    transport = httpx.ASGITransport(app=fake.app)
    config = settings.model_copy(
        update={
            "browser_origin": "http://test",
            "browser_csrf_secret": SecretStr("synthetic-key-test-csrf-secret-long"),
            "agent_model": "openai/synthetic-model",
            "openrouter_api_url": "http://openrouter.test/api/v1",
            "openrouter_management_key": SecretStr(MANAGEMENT_KEY),
            "source_secret_key": SecretStr(Fernet.generate_key().decode()),
        }
    )
    used: list[str] = []
    stub = config.model_copy(update={"agent_model": "stub"})

    def recording(_config, key):
        # A real model id is configured, so keys are required; record the key
        # each turn would pay with, then answer with the stub model.
        used.append(key.get_secret_value())
        return resolve_model(stub, None)

    app = create_app()
    app.state.auth_settings = config
    app.state.sessions = sessions
    app.state.openrouter_transport = transport
    app.state.agent_turns = AgentTurns(config, sessions, model_resolver=recording)

    async def dependency():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_session] = dependency
    own = synthetic_key(f"own-{suffix}")
    wrong = f"sk-or-v1-wrong-{suffix}-0000"
    bodies: list[str] = []

    def client(session):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            cookies={"accanto_session": session["token"]},
            headers={
                "Origin": "http://test",
                "X-CSRF-Token": csrf_token(session["token"], config),
            },
        )

    async with client(owner_session) as web, client(member_session) as member_web:

        async def call(http, method, path, status, **kwargs):
            response = await http.request(method, path, **kwargs)
            bodies.append(response.text)
            assert response.status_code == status, response.text
            return response.json() if response.content else None

        async def turn(http, status=200):
            response = await http.post(
                f"/api/entities/{entity}/agent/conversation/messages",
                data={"content": "What did I spend?"},
            )
            bodies.append(response.text)
            assert response.status_code == status, response.text
            return response

        # No key yet: nothing to fall back on.
        view = await call(web, "GET", "/api/agent-key", 200)
        assert view["source"] is None
        assert await call(web, "GET", "/api/agent-key/usage", 200) == {"source": None}
        # API keys cannot set a key; nor can a non-OpenRouter string.
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as raw:
            refused = await raw.put(
                "/api/agent-key",
                json={"key": own},
                headers={"Authorization": f"Bearer {api['key']}"},
            )
            assert refused.status_code == 403 and own not in refused.text
        rejected = await call(web, "PUT", "/api/agent-key", 422, json={"key": wrong})
        assert rejected["detail"]["code"] == "model_key_rejected"
        shaped = await call(
            web, "PUT", "/api/agent-key", 422, json={"key": f"not-a-key-{suffix}"}
        )
        assert shaped["detail"]["code"] == "model_key_invalid"

        saved = await call(web, "PUT", "/api/agent-key", 200, json={"key": own})
        assert saved == {**view, "source": "own", "hint": own[-4:]}
        async with sessions() as db:
            stored = await db.scalar(
                select(a.model_keys.c.ciphertext).where(a.model_keys.c.user_id == owner)
            )
        assert stored and own not in stored

        # The owner's turns run on their key.
        enabled = await web.put(
            f"/api/entities/{entity}/agent/settings",
            json={
                "enabled": True,
                "mode": "ask_first",
                "instructions": "",
                "expected_revision": 0,
            },
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert enabled.status_code == 200, enabled.text
        await turn(web)
        await turn(web)
        assert used[-2:] == [own, own]
        usage = await call(web, "GET", "/api/agent-key/usage", 200)
        assert usage["source"] == "key" and usage["usd_month"] == 1.25

        # The member of the same Entity, without a key, is refused; then gets a
        # provisioned key, $10 a month by default, and pays for their own turns.
        # They cannot replace it with their own.
        refused_member = await turn(member_web, 403)
        assert refused_member.json()["detail"]["code"] == "model_key_required"
        async with sessions() as db:
            given = await agent_keys.provision(
                db,
                member_email.upper(),
                agent_keys.DEFAULT_LIMIT_USD,
                agent_keys.DEFAULT_RESET,
                config,
                transport,
            )
            with pytest.raises(RejectionError) as twice:
                await agent_keys.provision(
                    db, member_email, Decimal("5.00"), None, config, transport
                )
        assert twice.value.code == "model_key_exists"
        (key_hash, issued) = next(iter(fake.issued.items()))
        assert given["hint"] == issued["key"][-4:] and issued["limit"] == 10.0
        assert issued["reset"] == "monthly"
        member_view = await call(member_web, "GET", "/api/agent-key", 200)
        assert member_view["source"] == "provisioned"
        assert member_view["limit_usd"] == "10.00"
        blocked = await call(
            member_web, "PUT", "/api/agent-key", 409, json={"key": own}
        )
        assert blocked["detail"]["code"] == "model_key_provisioned"
        await turn(member_web)
        assert used[-1] == issued["key"]
        member_usage = await call(member_web, "GET", "/api/agent-key/usage", 200)
        assert member_usage["limit_usd"] == 10.0
        assert member_usage["remaining_usd"] == 8.75

        # Revoked: deleted in OpenRouter, and the member is refused again.
        async with sessions() as db:
            await agent_keys.revoke(db, member_email, config, transport)
        assert fake.deleted == [key_hash]
        refused_again = await turn(member_web, 403)
        assert refused_again.json()["detail"]["code"] == "model_key_required"

        # The owner removes their key: no turns and no proposal runs.
        removed = await call(web, "DELETE", "/api/agent-key", 200)
        assert removed["source"] is None
        refused_owner = await turn(web, 403)
        assert refused_owner.json()["detail"]["code"] == "model_key_required"
        refused_run = await web.post(f"/api/entities/{entity}/inbox/proposal-run")
        assert refused_run.json()["detail"]["code"] == "model_key_required"
        # Admit checks the model and the run builds it: each turn uses its key twice.
        assert used == [own] * 4 + [issued["key"]] * 2

    await engine.dispose()
    keys = [own, wrong, *(v["key"] for v in fake.issued.values())]
    keys.append(issued["key"])
    for body in bodies:
        for key in keys:
            assert key not in body, f"response contains {key[:12]}"
    return [*keys, MANAGEMENT_KEY]
