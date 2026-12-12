"""Splitting an Inbox item in Accanto (TDD 30), against real PostgreSQL and the
fake YNAB server. Every value is synthetic."""

import asyncio
import os
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.config import settings
from accanto.db import get_session
from accanto.dtos import tools as t
from accanto.models import monthly as m
from accanto.services.access import issue_session, resolve_actor
from accanto.services.api_keys import issue_key
from accanto.services.browser_auth import csrf_token
from accanto.services.tools import TOOLS, ToolContext, apply_pending
from tests.fakes import ynab_server as y

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not URL, reason="Use an isolated migrated test database"
)
ALL = ["waiting", "skipped", "recorded", "conflict", "removed", "split"]


def test_split_in_accanto_records_lines_and_yields_to_the_source():
    asyncio.run(scenario())


async def scenario():
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    async with sessions() as session, session.begin():
        user = await session.scalar(
            insert(m.users)
            .values(issuer="split-test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity, entity_id = (
            await session.execute(
                insert(m.entities)
                .values(owner_id=user, name="Synthetic split Entity", time_zone="UTC")
                .returning(m.entities.c.uuid, m.entities.c.id)
            )
        ).one()
        key = await issue_key(session, user, "Synthetic split test")
        browser = await issue_session(session, user)
        mcp = ToolContext(
            sessions,
            (await resolve_actor(session, key["key"], "api_key")).acting_as("mcp"),
        )
        owner = ToolContext(
            sessions, await resolve_actor(session, browser["token"], "session")
        )

    fake = y.FakeYnab(
        transactions=[
            y.transaction("t-market", "2026-11-06", -100010, "Example Market"),
            y.transaction("t-cafe", "2026-11-07", -12000, "Example Coffee Cart"),
        ]
    )
    app = create_app()
    app.state.auth_settings = settings.model_copy(
        update={
            "source_secret_key": SecretStr(Fernet.generate_key().decode()),
            "ynab_api_url": "http://fake-ynab/v1",
            "browser_origin": "http://test",
            "browser_csrf_secret": SecretStr("synthetic-split-csrf-secret-long-enough"),
        }
    )
    app.state.ynab_transport = httpx.ASGITransport(app=fake.app)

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

        async def post(suffix, body, request_key=None):
            return await client.post(
                prefix + suffix,
                json=body,
                headers={"Idempotency-Key": request_key or str(uuid4())},
            )

        async def setup(method, suffix, body=None):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                cookies={"accanto_session": browser["token"]},
            ) as owner:
                return await owner.request(
                    method,
                    prefix + suffix,
                    json=body,
                    headers={
                        "Idempotency-Key": str(uuid4()),
                        "Origin": "http://test",
                        "X-CSRF-Token": csrf_token(
                            browser["token"], app.state.auth_settings
                        ),
                    },
                )

        async def items(status=ALL):
            params = {"status": status} if status else {}
            response = await client.get(prefix + "/inbox", params=params)
            return {r["source_ref"]: r for r in response.json()}

        async def sync():
            response = await client.post(prefix + f"/sources/{source['id']}/sync")
            assert response.status_code == 200, response.text
            return response.json()["counts"]

        async def entries():
            async with sessions() as session:
                return await session.scalar(
                    select(func.count()).where(
                        m.entries.c.entity_id == entity_id,
                        m.entries.c.deleted_at.is_(None),
                    )
                )

        await setup(
            "PUT",
            "/transaction-provider",
            {"kind": "ynab", "access_token": y.FAKE_TOKEN, "expected_revision": 0},
        )
        source = (
            await setup(
                "POST", "/sources/ynab", {"plan_id": y.PLAN, "start_date": "2026-11-01"}
            )
        ).json()
        await setup(
            "PUT",
            f"/sources/{source['id']}/accounts",
            {"expected_revision": source["revision"], "account_ids": [y.CHECKING]},
        )
        assert (await sync())["added"] == 2
        market = (await items())["t-market"]

        # Lines that are a cent short change nothing.
        short = await post(
            f"/inbox/{market['id']}/split",
            {"expected_revision": 1, "amounts": ["40.00", "59.99"]},
        )
        assert short.status_code == 422
        assert short.json()["detail"]["code"] == "invalid_split"
        assert (await items())["t-market"]["revision"] == 1

        # A split: the original steps aside and two outflow lines wait.
        body = {"expected_revision": 1, "amounts": ["40.00", "60.01"]}
        split = await post(f"/inbox/{market['id']}/split", body, "split-1")
        assert split.status_code == 200, split.text
        assert split.json()["status"] == "split"
        assert [x["amount"] for x in split.json()["lines"]] == ["-40.00", "-60.01"]
        retried = await post(f"/inbox/{market['id']}/split", body, "split-1")
        assert retried.json() == split.json()
        shown = await items(["waiting", "skipped", "recorded", "conflict"])
        assert set(shown) == {"t-market~1", "t-market~2", "t-cafe"}
        assert set(await items(None)) == set(shown)  # the default list too
        line1, line2 = shown["t-market~1"], shown["t-market~2"]
        assert line1["split"] == {"lines": 2, "total": "-100.01"}
        assert line1["payee"] == "Example Market"
        assert (await client.get(prefix + "/sources")).json()[0]["waiting"] == 3

        # Each line records as its own entry; a recorded line blocks unsplit.
        recorded = await post(
            f"/inbox/{line1['id']}/record",
            {"expected_revision": 1, "completion": {"category": "spending"}},
        )
        assert recorded.status_code == 200, recorded.text
        assert await entries() == 1
        blocked = await post(f"/inbox/{line2['id']}/unsplit", {"expected_revision": 1})
        assert blocked.status_code == 422
        assert blocked.json()["detail"]["code"] == "split_recorded"

        # A memo change in YNAB leaves the split alone.
        fake.change("t-market", memo="Synthetic memo")
        await sync()
        now = await items()
        assert now["t-market"]["status"] == "split"
        assert now["t-market~2"]["status"] == "waiting"

        # A new amount in YNAB: the original waits whole again, the unrecorded
        # line goes, and the recorded line becomes a conflict.
        fake.change("t-market", amount=-110010)
        counts = await sync()
        now = await items()
        assert now["t-market"]["status"] == "waiting"
        assert now["t-market"]["amount"] == "-110.01"
        assert now["t-market~2"]["status"] == "removed"
        assert now["t-market~1"]["status"] == "conflict"
        assert counts["conflicts"] == 1 and counts["removed"] == 1
        deleted = await post(
            f"/inbox/{now['t-market~1']['id']}/resolve",
            {
                "expected_revision": now["t-market~1"]["revision"],
                "resolution": "delete",
            },
        )
        assert deleted.status_code == 200, deleted.text
        assert await entries() == 0

        # Split again, then unsplit from a line: one waiting item, no lines.
        market = (await items())["t-market"]
        again = await post(
            f"/inbox/{market['id']}/split",
            {
                "expected_revision": market["revision"],
                "amounts": ["10.00", "50.00", "50.01"],
            },
        )
        assert again.status_code == 200, again.text
        now = await items()
        assert {r for r in now if "~" in r} == {
            "t-market~1",
            "t-market~2",
            "t-market~3",
        }
        line = now["t-market~3"]
        rejoined = await post(f"/inbox/{line['id']}/unsplit", {"expected_revision": 1})
        assert rejoined.status_code == 200, rejoined.text
        now = await items()
        assert now["t-market"]["status"] == "waiting"
        assert not [r for r in now if "~" in r]

        # YNAB's own split wins over one made in Accanto.
        market = now["t-market"]
        await post(
            f"/inbox/{market['id']}/split",
            {"expected_revision": market["revision"], "amounts": ["10.00", "100.01"]},
        )
        fake.change(
            "t-market",
            subtransactions=[
                y.sub("s-1", "t-market", -55000, "Groceries"),
                y.sub("s-2", "t-market", -55010, "Dining Out"),
            ],
        )
        await sync()
        now = await items()
        assert now["t-market"]["status"] == "removed"
        assert now["t-market~1"]["status"] == now["t-market~2"]["status"] == "removed"
        ynab_line = now["t-market:s-1"]
        assert ynab_line["status"] == "waiting"

        # Only a whole transaction splits here.
        nested = await post(
            f"/inbox/{ynab_line['id']}/split",
            {"expected_revision": 1, "amounts": ["5.00", "50.00"]},
        )
        assert nested.status_code == 422
        assert nested.json()["detail"]["code"] == "invalid_split"

        # An agent splits under Agent mode: in Ask first, a Pending change.
        cafe = now["t-cafe"]
        spec = TOOLS["split_inbox_item"]
        drafted = await spec.run(
            mcp,
            entity,
            spec.input.model_validate(
                {"item_id": cafe["id"], "expected_revision": 1, "amounts": ["5", "7"]}
            ),
            str(uuid4()),
        )
        assert isinstance(drafted, t.WriteResult)
        assert drafted.status == "pending" and drafted.pending_change
        assert (await items())["t-cafe"]["status"] == "waiting"
        applied = await apply_pending(owner, entity, drafted.pending_change.id)
        assert applied.status == "recorded"
        now = await items()
        assert now["t-cafe"]["status"] == "split"
        assert [now[f"t-cafe~{n}"]["amount"] for n in (1, 2)] == ["-5.00", "-7.00"]
    await engine.dispose()
