"""Request access (TDD 25): signed-out visitors leave an email, once each."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.config import Settings
from accanto.db import get_session
from accanto.models.access_requests import access_requests

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Requires isolated Postgres")
ORIGIN = "https://accanto.example.test"


def test_access_requests():
    asyncio.run(scenario())


async def scenario():
    assert URL and "test" in URL.rsplit("/", 1)[-1]
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    config = Settings(browser_origin=ORIGIN, access_requests_per_hour=10_000)
    app = create_app()
    app.state.auth_settings = config

    async def session_dependency():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_session] = session_dependency

    async def stored(email):
        async with sessions() as db:
            return await db.scalar(
                select(func.count()).where(access_requests.c.email == email)
            )

    tag = uuid4().hex[:12]
    email = f"visitor-{tag}@example.test"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN
    ) as client:

        async def ask(body):
            return await client.post("/api/access-requests", json=body)

        # No sign-in: the email is trimmed, lowercased and kept once.
        first = await ask({"email": f"  Visitor-{tag}@Example.TEST "})
        assert first.status_code == 202 and first.json() == {"requested": True}
        again = await ask({"email": email})
        assert again.status_code == 202 and again.json() == first.json()
        assert await stored(email) == 1

        # A filled hidden field gets the same answer and stores nothing.
        bot = f"bot-{tag}@example.test"
        trapped = await ask({"email": bot, "website": "https://spam.example.test"})
        assert trapped.status_code == 202 and trapped.json() == first.json()
        assert await stored(bot) == 0

        # Not an address: rejected, nothing stored.
        for bad in ("no-at-sign", f"two@@{tag}.test", "a@b", ""):
            assert (await ask({"email": bad})).status_code == 422
        assert (await ask({"email": email, "name": "x"})).status_code == 422

        # Past the hourly cap, a new email is refused until the hour passes.
        async with sessions() as db:
            recent = await db.scalar(
                select(func.count()).where(
                    access_requests.c.created_at
                    > datetime.now(UTC) - timedelta(hours=1)
                )
            )
        assert recent is not None
        app.state.auth_settings = Settings(
            browser_origin=ORIGIN, access_requests_per_hour=recent + 1
        )
        late = f"late-{tag}@example.test"
        assert (await ask({"email": late})).status_code == 202
        over = f"over-{tag}@example.test"
        refused = await ask({"email": over})
        assert refused.status_code == 429
        assert refused.json()["detail"]["code"] == "too_many_requests"
        assert await stored(late) == 1 and await stored(over) == 0
    await engine.dispose()
