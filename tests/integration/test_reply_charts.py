"""Reply charts over HTTP with the stub model and real PostgreSQL.

show_chart builds each chart on the server from recorded activity or Reviews;
the turn streams it as a chart frame and stores it with the reply. Synthetic
data only; figures are worked out by hand in the comments.
"""

import asyncio
import os
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.config import settings
from accanto.db import get_session
from accanto.models import monthly as m
from accanto.services.access import issue_session
from accanto.services.api_keys import issue_key
from accanto.services.browser_auth import csrf_token
from tests.integration.test_agent_turns import frames

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Requires isolated Postgres")
MONTHS = ["May 2026", "Jun 2026", "Jul 2026", "Aug 2026", "Sep 2026", "Oct 2026"]


def test_reply_charts_come_from_records_and_are_stored():
    asyncio.run(scenario())


async def scenario():
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    async with sessions() as db, db.begin():
        user = await db.scalar(
            insert(m.users)
            .values(issuer="reply-chart-test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity = await db.scalar(
            insert(m.entities)
            .values(owner_id=user, name="Synthetic chart Entity", time_zone="UTC")
            .returning(m.entities.c.uuid)
        )
        key = await issue_key(db, user, "Synthetic chart key")
        browser = await issue_session(db, user)

    config = settings.model_copy(
        update={
            "browser_origin": "http://test",
            "browser_csrf_secret": SecretStr("synthetic-chart-csrf-secret-long-enough"),
            "agent_model": "stub",
        }
    )
    app = create_app()
    app.state.auth_settings = config
    app.state.sessions = sessions

    async def dependency():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_session] = dependency
    prefix = f"/api/entities/{entity}"
    headers = {
        "Origin": "http://test",
        "X-CSRF-Token": csrf_token(browser["token"], config),
    }
    transport = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
            cookies={"accanto_session": browser["token"]},
        ) as client,
        httpx.AsyncClient(transport=transport, base_url="http://test") as api,
    ):

        async def keyed(method, path, body=None):
            response = await api.request(
                method,
                prefix + path,
                json=body,
                headers={
                    "Authorization": f"Bearer {key['key']}",
                    "Idempotency-Key": str(uuid4()),
                },
            )
            assert response.status_code == 200, response.text
            return response.json()

        enabled = await client.put(
            prefix + "/agent/settings",
            json={
                "enabled": True,
                "mode": "read_only",
                "instructions": "",
                "expected_revision": 0,
            },
            headers={**headers, "Idempotency-Key": str(uuid4())},
        )
        assert enabled.status_code == 200, enabled.text

        # A Plan with 600.00 guilt-free spending, reviewed in October only.
        plan = await keyed(
            "POST",
            "/plans",
            {
                "name": "Synthetic chart Plan",
                "incomes": [{"name": "Synthetic pay", "amount": "4000.00"}],
                "spending": "600.00",
            },
        )
        version = (
            await keyed(
                "POST", f"/plans/{plan['plan_id']}/versions", {"expected_revision": 1}
            )
        )["version"]
        await keyed(
            "POST", "/reviews", {"month": "2026-10-01", "version_id": version["uuid"]}
        )
        # September 120.00; October 40.00 + 25.50 = 65.50. No other month has any.
        for day, amount in (
            ("2026-09-14", "120.00"),
            ("2026-10-12", "40.00"),
            ("2026-10-20", "25.50"),
        ):
            await keyed(
                "POST",
                "/activity",
                {
                    "date": day,
                    "category": "spending",
                    "amount": amount,
                    "note": "Synthetic",
                },
            )

        async def chart(text):
            response = await client.post(
                prefix + "/agent/conversation/messages",
                data={"content": text, "month": "2026-10-01"},
                headers=headers,
            )
            events = frames(response.text)
            assert events[-1][0] == "done", response.text
            assert ("tool", {"name": "show_chart", "status": "done"}) in events
            charts = [d for name, d in events if name == "chart"]
            assert len(charts) == 1, events
            return charts[0]

        spending = await chart("Chart my spending")
        assert (spending["kind"], spending["points"]) == ("bars", MONTHS)
        by_key = {s["key"]: s["values"] for s in spending["series"]}
        assert list(by_key) == [
            "fixed_cost",
            "spending",
            "saving",
            "investing",
            "giving",
        ]
        # Months without entries are unknown (null), never zero.
        assert by_key["spending"] == [None, None, None, None, "120.00", "65.50"]
        assert by_key["fixed_cost"] == [None] * 6

        plan_chart = await chart("Chart my plan against what I spent")
        values = {s["key"]: s["values"] for s in plan_chart["series"]}
        # Only October has a Review, so the other months are unknown.
        assert values == {
            "planned": [None] * 5 + ["600.00"],
            "recorded": [None] * 5 + ["65.50"],
        }

        # Two what-ifs share one chart, one line each: 100.00 and 200.00 a
        # month at 0% for 24 months reach 1,200 / 2,400 after a year and
        # 2,400 / 4,800 after two.
        compared = await chart("Compare saving rates in a chart")
        assert (compared["kind"], compared["points"]) == ("line", ["Year 1", "Year 2"])
        assert [(s["name"], s["values"]) for s in compared["series"]] == [
            ("100 a month", ["1200.00", "2400.00"]),
            ("200 a month", ["2400.00", "4800.00"]),
        ]

        # The charts are stored with their replies, exactly as streamed.
        stored = (await client.get(prefix + "/agent/conversation")).json()
        assert [s["charts"] for s in stored] == [
            [],
            [spending],
            [],
            [plan_chart],
            [],
            [compared],
        ]

        # Chart controls: the server rebuilds a growth chart from changed
        # values, keeps each within its range, and starts from the chosen
        # investments' latest balances. 24,000.00 + 31,000.00 = 55,000.00 at
        # 0% with nothing added stays 55,000.00, so the 55,000.00 target is
        # reached in year 1 (point 0).
        async def fund(name, opening, path=prefix):
            body = {"name": name, "target": None, "opening": opening}
            response = await api.post(
                path + "/investments",
                json=body,
                headers={
                    "Authorization": f"Bearer {key['key']}",
                    "Idempotency-Key": str(uuid4()),
                },
            )
            assert response.status_code == 200, response.text
            return response.json()["uuid"]

        index = await fund(
            "Synthetic index", {"date": "2026-01-01", "amount": "24000.00"}
        )
        retire = await fund(
            "Synthetic retire", {"date": "2026-01-01", "amount": "31000.00"}
        )
        unknown = await fund("Synthetic unvalued", None)
        async with sessions() as db, db.begin():
            other = await db.scalar(
                insert(m.entities)
                .values(owner_id=user, name="Synthetic other Entity", time_zone="UTC")
                .returning(m.entities.c.uuid)
            )
        foreign = await fund(
            "Synthetic foreign",
            {"date": "2026-01-01", "amount": "999.00"},
            f"/api/entities/{other}",
        )
        request = {
            "title": "Synthetic what-if",
            "basis": "real",
            "start": "1.00",
            "monthly_contribution": "-5",
            "annual_return_percent": "0.004",
            "years": "2.4",
            "target": "55000",
            "investment_ids": [index, retire],
        }
        before = (await client.get(prefix + "/agent/conversation")).json()

        async def rebuild(body):
            return await client.post(
                prefix + "/projections/growth-chart", json=body, headers=headers
            )

        rebuilt = await rebuild(request)
        assert rebuilt.status_code == 200, rebuilt.text
        result = rebuilt.json()
        assert result["adjusted"] == [
            "monthly_contribution",
            "annual_return_percent",
            "years",
        ]
        built = result["chart"]
        assert built["points"] == ["Year 1", "Year 2"]
        assert [(x["key"], x["values"]) for x in built["series"]] == [
            ("balance", ["55000.00", "55000.00"]),
            ("contributed", ["0.00", "0.00"]),
            ("target", ["55000.00", "55000.00"]),
        ]
        assert built["marker"] == 0
        assert {c["key"]: c["value"] for c in built["controls"]["numbers"]} == {
            "start": "55000.00",
            "monthly_contribution": "0.00",
            "annual_return_percent": "0.00",
            "years": "2",
            "target": "55000.00",
        }
        # Only this Entity's investments are offered, the unvalued one with no
        # balance, never a zero.
        assert {(i["name"], i["balance"]) for i in result["investments"]} == {
            ("Synthetic index", "24000.00"),
            ("Synthetic retire", "31000.00"),
            ("Synthetic unvalued", None),
        }
        # Hostile input: another Entity's investment, one without a balance, a
        # repeated one, an unknown field, a non-decimal and inflation on a
        # real return are all refused.
        for change, code in (
            ({"investment_ids": [foreign]}, "unknown_investment"),
            ({"investment_ids": [unknown]}, "unknown_investment"),
            ({"investment_ids": [index, index]}, "unknown_investment"),
            ({"html": "<script>alert(1)</script>"}, None),
            ({"years": "1e3"}, None),
            ({"inflation_percent": "2"}, "invalid_arguments"),
        ):
            refused = await rebuild({**request, **change})
            assert refused.status_code == 422, (change, refused.text)
            if code:
                assert refused.json()["detail"]["code"] == code
        # The browser session's CSRF token is required, as for every POST.
        assert (
            await client.post(
                prefix + "/projections/growth-chart",
                json=request,
                headers={"Origin": "http://test"},
            )
        ).status_code == 403
        # Nothing was saved: the stored replies and their charts are unchanged.
        assert (await client.get(prefix + "/agent/conversation")).json() == before
    await engine.dispose()
