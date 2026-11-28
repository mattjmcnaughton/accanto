"""Money system on real PostgreSQL (TDD 27): versions, links, tools, Agent mode.

Every value is synthetic.
"""

import asyncio
import os
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.db import get_session
from accanto.models import monthly as m
from accanto.services import agent_settings
from accanto.services.access import RejectionError, resolve_actor
from accanto.services.api_keys import issue_key
from accanto.services.tools import TOOLS, ToolContext
from tests.integration.read_cost import counted_get

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Requires isolated PostgreSQL")
WEEKLY = {"frequency": "weekly", "interval": 1, "weekdays": ["sat"]}


def test_money_system_end_to_end():
    asyncio.run(scenario())


async def scenario():
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    async with sessions() as db, db.begin():
        user = await db.scalar(
            insert(m.users)
            .values(
                issuer="money-system-test",
                subject=str(uuid4()),
                email="sam@example.test",
            )
            .returning(m.users.c.id)
        )
        entity, other = [
            await db.scalar(
                insert(m.entities)
                .values(owner_id=user, name=f"Synthetic system {i}", time_zone="UTC")
                .returning(m.entities.c.uuid)
            )
            for i in (1, 2)
        ]
        key = await issue_key(db, user, "Synthetic system key")
        actor = await resolve_actor(db, key["key"], "api_key")
    app = create_app()

    async def dependency():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = dependency
    prefix = f"/api/entities/{entity}"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {key['key']}"},
    ) as client:

        async def send(method, suffix, body=None, request_key=None, base=prefix):
            return await client.request(
                method,
                base + suffix,
                json=body,
                headers={"Idempotency-Key": request_key or str(uuid4())},
            )

        async def ok(method, suffix, body=None, request_key=None, base=prefix):
            response = await send(method, suffix, body, request_key, base)
            assert response.status_code == 200, response.text
            return response.json()

        async def code(method, suffix, body=None, base=prefix):
            response = await send(method, suffix, body, base=base)
            assert response.status_code in {404, 409, 422}, response.text
            detail = response.json()["detail"]
            return detail["code"] if isinstance(detail, dict) else "invalid"

        def routine(name):
            return {
                "name": name,
                "cadence": WEEKLY,
                "starts_on": "2026-11-07",
                "steps": [{"title": "Process transactions"}],
            }

        saturday = await ok("POST", "/routines", routine("Saturday money check"))
        monthly = await ok("POST", "/routines", routine("Monthly review"))
        foreign = await ok(
            "POST", "/routines", routine("Elsewhere"), base=f"/api/entities/{other}"
        )

        # Before the first save: nothing, and a read of version 1 is a 404.
        empty = await ok("GET", "/money-system")
        assert empty == {"latest": None, "versions": [], "count": 0}
        assert await code("GET", "/money-system/versions/1") == "record_not_found"

        first = {
            "body": "## How money flows\n- Paychecks land in Shared checking.",
            "note": "",
            "routine_ids": [saturday["uuid"]],
            "expected_number": 0,
        }
        v1 = await ok("POST", "/money-system/versions", first, "k1")
        assert v1["number"] == 1 and v1["interface"] == "direct_api"
        assert v1["saved_by"] == "sam@example.test"
        assert [r["name"] for r in v1["routines"]] == ["Saturday money check"]
        # A retry replays the outcome; the same key with other input conflicts.
        assert await ok("POST", "/money-system/versions", first, "k1") == v1
        reused = await send(
            "POST", "/money-system/versions", {**first, "note": "x"}, "k1"
        )
        assert reused.status_code == 409

        # Saving over a newer version is stale; a foreign Routine is unavailable;
        # a blank body is rejected.
        assert await code("POST", "/money-system/versions", first) == "stale_revision"
        second = {
            "body": "## How money flows\n- Paychecks land in Shared checking.\n"
            "- Fixed costs move to Bills on the 1st.",
            "note": "Bills account",
            "routine_ids": [monthly["uuid"]],
            "expected_number": 1,
        }
        assert (
            await code(
                "POST",
                "/money-system/versions",
                {**second, "routine_ids": [foreign["uuid"]]},
            )
            == "record_not_found"
        )
        assert (
            await code("POST", "/money-system/versions", {**second, "body": "   "})
            == "invalid"
        )
        v2 = await ok("POST", "/money-system/versions", second)
        assert v2["number"] == 2

        # Newest first; version 1 keeps its own text and links.
        system = await ok("GET", "/money-system")
        assert system["count"] == 2 and system["latest"]["number"] == 2
        assert [v["number"] for v in system["versions"]] == [2, 1]
        assert [r["name"] for r in system["latest"]["routines"]] == ["Monthly review"]
        old = await ok("GET", "/money-system/versions/1")
        assert old["body"] == first["body"]
        assert [r["uuid"] for r in old["routines"]] == [saturday["uuid"]]
        # Another Entity's money system is separate.
        assert (await ok("GET", "/money-system", base=f"/api/entities/{other}"))[
            "count"
        ] == 0

        # Each save is audited once.
        async with sessions() as db:
            audits = await db.scalar(
                select(func.count())
                .select_from(m.audit)
                .where(m.audit.c.record_type == "money_system_version")
                .join(m.entities, m.entities.c.id == m.audit.c.entity_id)
                .where(m.entities.c.uuid == entity)
            )
        assert audits == 2

        # Versions are immutable in the database itself.
        for statement in (
            "UPDATE money_system_version SET note = 'changed'",
            "DELETE FROM money_system_version_routine",
        ):
            async with engine.connect() as connection:
                with pytest.raises(Exception, match="immutable"):
                    await connection.execute(text(statement))

        # The read is a bounded number of statements however many versions exist.
        _, small = await counted_get(client, engine, prefix + "/money-system")
        for n in range(3, 23):
            await ok(
                "POST",
                "/money-system/versions",
                {**second, "body": f"Synthetic {n}", "expected_number": n - 1},
            )
        body, large = await counted_get(client, engine, prefix + "/money-system")
        assert body["count"] == 22 and small == large

    # Agent tools: read as untrusted data; saving follows the Agent mode.
    mcp = ToolContext(sessions, actor.acting_as("mcp"))

    async def call(tool, args):
        spec = TOOLS[tool]
        return await spec.run(
            mcp, entity, spec.input.model_validate(args), str(uuid4())
        )

    async def mode(value):
        async with sessions() as db:
            current = await agent_settings.read_settings(db, actor, entity)
        async with sessions() as db:
            await agent_settings.update_settings(
                db,
                actor,
                entity,
                str(uuid4()),
                {
                    "enabled": True,
                    "mode": value,
                    "instructions": "",
                    "expected_revision": current["revision"],
                },
            )

    read = (await call("get_money_system", {})).model_dump(mode="json")
    assert read["latest_number"] == 22
    assert read["version"]["body"] == {"untrusted": "Synthetic 22"}
    past = (await call("get_money_system", {"number": 1})).model_dump(mode="json")
    assert past["version"]["routines"][0]["name"] == {
        "untrusted": "Saturday money check"
    }
    proposal = {"body": "Synthetic agent text", "note": "", "expected_number": 22}

    await mode("read_only")
    with pytest.raises(RejectionError) as rejected:
        await call("save_money_system_version", proposal)
    assert (rejected.value.code, rejected.value.status) == ("read_only", 403)

    await mode("ask_first")
    drafted = await call("save_money_system_version", proposal)
    assert drafted.status == "pending"
    assert (await call("get_money_system", {})).latest_number == 22

    await mode("apply_directly")
    saved = await call("save_money_system_version", proposal)
    assert saved.status == "recorded"
    latest = (await call("get_money_system", {})).model_dump(mode="json")
    assert latest["latest_number"] == 23
    assert latest["version"]["interface"] == "mcp"
    await engine.dispose()
