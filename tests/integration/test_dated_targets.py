"""Dated targets through the API (TDD 29): an investment's balance target and a
saving goal's target date, written, kept on omission, refused when invalid, and
read back with the on-track check computed from today's figures."""

import asyncio
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.db import get_session
from accanto.domains.targets import dated_target_check
from accanto.dtos.targets import check_view
from accanto.models import monthly as m
from accanto.services.api_keys import issue_key

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not URL, reason="Use an isolated migrated test database"
)


def test_dated_targets():
    asyncio.run(scenario())


def years_out(day: date, years: int) -> date:
    return date(day.year + years, day.month, min(day.day, 28))


async def scenario():
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    async with sessions() as session, session.begin():
        user = await session.scalar(
            insert(m.users)
            .values(issuer="targets-test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity = await session.scalar(
            insert(m.entities)
            .values(owner_id=user, name="Synthetic targets", time_zone="UTC")
            .returning(m.entities.c.uuid)
        )
        key = await issue_key(session, user, "Targets test")
    app = create_app()

    async def dependency():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = dependency
    path = f"/api/entities/{entity}"
    today = datetime.now(UTC).date()
    due = years_out(today, 6)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {key['key']}"},
    ) as client:

        async def command(method, suffix, body):
            return await client.request(
                method,
                path + suffix,
                json=body,
                headers={"Idempotency-Key": str(uuid4())},
            )

        async def accepted(method, suffix, body):
            response = await command(method, suffix, body)
            assert response.status_code == 200, response.text
            return response.json()

        # An investment without a value has an unknown check, never one from zero.
        unvalued = await accepted(
            "POST",
            "/investments",
            {
                "name": "Unvalued fund",
                "balance_target": "1000.00",
                "balance_target_date": due.isoformat(),
            },
        )
        assert unvalued["target_check"]["status"] == "unknown"

        fund = await accepted(
            "POST",
            "/investments",
            {
                "name": "Synthetic fund",
                "target": "50000.00",
                "opening": {"date": today.isoformat(), "amount": "400000.00"},
                "expected_return_percent": "3",
                "expected_contribution": "300.00",
                "balance_target": "550000",
                "balance_target_date": due.isoformat(),
            },
        )
        expected = check_view(
            dated_target_check(
                Decimal("550000.00"),
                due,
                today,
                start=Decimal("400000.00"),
                monthly=Decimal("300.00"),
                annual_percent=Decimal("3.00"),
                inflation_percent=Decimal("3.00"),
            )
        )
        assert fund["balance_target"] == "550000.00"
        assert fund["target"] == "50000.00"  # the contribution target stays apart
        assert fund["target_check"] == expected | {"return_source": "investment"}
        assert fund["target_check"]["status"] == "behind"

        # A rename keeps the target; the list reads the same check.
        renamed = await accepted(
            "PUT",
            f"/investments/{fund['uuid']}",
            {"name": "Renamed fund", "active": True, "expected_revision": 1},
        )
        assert renamed["balance_target_date"] == due.isoformat()
        listed = (await client.get(path + "/investments")).json()
        assert [r["target_check"] for r in listed if r["uuid"] == fund["uuid"]] == [
            renamed["target_check"]
        ]
        # At the 6% Entity default the same investment is on track, and says so.
        defaulted = await accepted(
            "PUT",
            f"/investments/{fund['uuid']}",
            {
                "name": "Renamed fund",
                "active": True,
                "expected_revision": renamed["revision"],
                "expected_return_percent": None,
            },
        )
        assert defaulted["target_check"]["status"] == "on_track"
        assert defaulted["target_check"]["return_source"] == "default"
        # Clearing only the amount clears its date with it.
        cleared_target = await accepted(
            "PUT",
            f"/investments/{unvalued['uuid']}",
            {
                "name": "Unvalued fund",
                "active": True,
                "expected_revision": unvalued["revision"],
                "balance_target": None,
            },
        )
        assert cleared_target["balance_target_date"] is None
        assert cleared_target["target_check"] is None

        for body in (
            {"name": "No date", "balance_target": "1000.00"},
            {"name": "No amount", "balance_target_date": due.isoformat()},
            {
                "name": "Too far",
                "balance_target": "1000.00",
                "balance_target_date": years_out(today, 101).isoformat(),
            },
        ):
            assert (await command("POST", "/investments", body)).status_code == 422
        giving = await command(
            "POST",
            "/giving-recipients",
            {
                "name": "Synthetic charity",
                "balance_target": "1000.00",
                "balance_target_date": due.isoformat(),
            },
        )
        assert giving.status_code == 422

        # A saving goal's check says what it takes: the gap and the monthly need.
        account = await accepted(
            "POST",
            "/savings-accounts",
            {
                "name": "Synthetic cash",
                "opening_date": today.isoformat(),
                "opening_amount": "900.00",
                "goals": [
                    {
                        "name": "Bicycle",
                        "kind": "finite",
                        "target": "1500.00",
                        "opening_amount": "900.00",
                    }
                ],
            },
        )
        goal = next(g for g in account["goals"] if g["name"] == "Bicycle")
        assert goal["target_date"] is None and goal["target_check"] is None
        goal_path = f"/savings-accounts/{account['uuid']}/goals/{goal['uuid']}"
        goal_due = years_out(today, 1)
        edited = await accepted(
            "PUT",
            goal_path,
            {
                "name": "Bicycle",
                "kind": "finite",
                "target": "1500.00",
                "target_date": goal_due.isoformat(),
                "active": True,
                "expected_revision": goal["revision"],
            },
        )
        goal = next(g for g in edited["goals"] if g["name"] == "Bicycle")
        check = goal["target_check"]
        assert check["status"] == "in_progress"
        assert check["gap"] == "600.00"
        assert check["projected"] is None and check["monthly_contribution"] is None
        assert Decimal(check["needed_monthly"]) * check["months"] >= Decimal("600")

        # Omitting the date keeps it; making the goal ongoing without a target
        # clears it; a date without a target is refused.
        def body(**overrides):
            return {
                "name": "Bicycle",
                "kind": "finite",
                "target": "1500.00",
                "active": True,
                "expected_revision": goal["revision"],
            } | overrides

        kept = await accepted("PUT", goal_path, body())
        goal = next(g for g in kept["goals"] if g["name"] == "Bicycle")
        assert goal["target_date"] == goal_due.isoformat()
        refused = await command(
            "PUT",
            goal_path,
            body(kind="ongoing", target=None, target_date=goal_due.isoformat()),
        )
        assert refused.status_code == 422
        cleared = await accepted("PUT", goal_path, body(kind="ongoing", target=None))
        goal = next(g for g in cleared["goals"] if g["name"] == "Bicycle")
        assert goal["target_date"] is None and goal["target_check"] is None
    await engine.dispose()
