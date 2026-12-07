"""Home's setup checklist reads each first step from one bounded query."""

import asyncio
import os
from datetime import date
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.db import get_session
from accanto.models import agent as agent_models
from accanto.models import destinations as destination_models
from accanto.models import inbox as inbox_models
from accanto.models import monthly as m
from accanto.services.api_keys import issue_key
from tests.integration.read_cost import counted_get

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Requires isolated Postgres")


def test_setup_progress():
    asyncio.run(scenario())


async def scenario():
    assert URL and "test" in URL.rsplit("/", 1)[-1]
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    async with sessions() as db, db.begin():
        user = await db.scalar(
            insert(m.users)
            .values(issuer="test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity, other = [
            (
                await db.execute(
                    insert(m.entities)
                    .values(owner_id=user, name=name, time_zone="UTC")
                    .returning(m.entities.c.id, m.entities.c.uuid)
                )
            ).one()
            for name in ("Synthetic setup", "Synthetic other")
        ]
        key = await issue_key(db, user, "Synthetic key")
        stranger = await db.scalar(
            insert(m.users)
            .values(issuer="test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        stranger_key = await issue_key(db, stranger, "Synthetic stranger")
    app = create_app()

    async def session_dependency():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_session] = session_dependency
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://test",
        headers={"Authorization": f"Bearer {key['key']}"},
    ) as client:
        path = f"/api/entities/{entity.uuid}/setup"
        empty, statements = await counted_get(client, engine, path)
        assert empty == {
            "transactions_connected": False,
            "balances_added": False,
            "plan_created": False,
            "inbox_waiting": 0,
            "inbox_sorted": False,
            "assistant_enabled": False,
        }
        quiet = statements

        async with sessions() as db, db.begin():
            await db.execute(insert(m.plans).values(entity_id=entity.id))
            await db.execute(
                insert(destination_models.investments).values(
                    entity_id=entity.id, name="Synthetic index fund"
                )
            )
            await db.execute(
                insert(agent_models.settings).values(entity_id=entity.id, enabled=True)
            )
            source = await db.scalar(
                insert(inbox_models.sources)
                .values(
                    entity_id=entity.id,
                    kind="ynab",
                    external_ref="synthetic-plan",
                    name="Synthetic plan",
                    start_date=date(2026, 11, 1),
                )
                .returning(inbox_models.sources.c.id)
            )
            # A sync's own removal is not someone sorting the inbox.
            for n, status in enumerate(["waiting", "waiting", "waiting", "removed"]):
                await db.execute(
                    insert(inbox_models.staged).values(
                        entity_id=entity.id,
                        source_id=source,
                        source_ref=f"synthetic-{n}",
                        financial_date=date(2026, 11, 2),
                        latest={},
                        status=status,
                    )
                )
            # Another Entity's progress never counts here.
            await db.execute(insert(m.plans).values(entity_id=other.id))

        filled, statements = await counted_get(client, engine, path)
        assert filled == {
            "transactions_connected": True,
            "balances_added": True,
            "plan_created": True,
            "inbox_waiting": 3,
            "inbox_sorted": False,
            "assistant_enabled": True,
        }
        # Skipping one import counts as sorting, though others still wait.
        async with sessions() as db, db.begin():
            await db.execute(
                insert(inbox_models.staged).values(
                    entity_id=entity.id,
                    source_id=source,
                    source_ref="synthetic-sorted",
                    financial_date=date(2026, 11, 3),
                    latest={},
                    status="skipped",
                )
            )
        sorted_ = (await client.get(path)).json()
        assert (sorted_["inbox_waiting"], sorted_["inbox_sorted"]) == (3, True)
        # The read costs the same however much the Entity holds.
        assert statements == quiet
        assert (await client.get(f"/api/entities/{other.uuid}/setup")).json()[
            "plan_created"
        ]
        refused = await client.get(
            path, headers={"Authorization": f"Bearer {stranger_key['key']}"}
        )
        assert refused.status_code == 404
    await engine.dispose()
