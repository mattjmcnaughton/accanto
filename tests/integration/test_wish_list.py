"""Wish list on real PostgreSQL (TDD 31): groups, both rankings, Promotion, tools.

Every name and amount is synthetic.
"""

import asyncio
import os
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.db import get_session
from accanto.models import monthly as m
from accanto.models import savings as s
from accanto.services import agent_settings
from accanto.services.access import resolve_actor
from accanto.services.api_keys import issue_key
from accanto.services.tools import TOOLS, ToolContext
from tests.integration.read_cost import counted_get

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Requires isolated PostgreSQL")


def test_wish_list_end_to_end():
    asyncio.run(scenario())


async def scenario():
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    async with sessions() as db, db.begin():
        user = await db.scalar(
            insert(m.users)
            .values(issuer="wish-list-test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity, other = [
            await db.scalar(
                insert(m.entities)
                .values(owner_id=user, name=f"Synthetic wishes {i}", time_zone="UTC")
                .returning(m.entities.c.uuid)
            )
            for i in (1, 2)
        ]
        key = await issue_key(db, user, "Synthetic wish list key")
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

        async def send(method, suffix, body=None, *, key=None, base=prefix):
            return await client.request(
                method,
                base + suffix,
                json=body,
                headers={"Idempotency-Key": key or str(uuid4())},
            )

        async def wishes():
            response = await client.get(prefix + "/wish-list")
            assert response.status_code == 200, response.text
            return response.json()

        def names(listing):
            return [i["name"] for i in listing["items"]]

        assert await wishes() == {
            "groups": [],
            "items": [],
            "promoted": [],
            "purchased": [],
            "total": "0.00",
        }
        watches = (
            await send("POST", "/wish-list/groups", {"name": " Watches "})
        ).json()
        assert watches["name"] == "Watches"
        kitchen = (await send("POST", "/wish-list/groups", {"name": "Kitchen"})).json()
        clash = await send("POST", "/wish-list/groups", {"name": "watches"})
        assert clash.status_code == 409
        assert clash.json()["detail"]["code"] == "wish_list_group_exists"

        items = {}
        for name, cost, group in [
            ("Field watch", "450", watches),
            ("Road bike", "1200.00", None),
            ("Espresso machine", "650", kitchen),
            ("Dive watch", "800", watches),
            ("Chef's knife", "180", kitchen),
            ("Chronograph", "2400", watches),
        ]:
            response = await send(
                "POST",
                "/wish-list/items",
                {
                    "name": name,
                    "cost": cost,
                    "wish_list_group_id": group and group["uuid"],
                },
            )
            assert response.status_code == 200, response.text
            items[name] = response.json()
        assert items["Chronograph"]["overall_rank"] == 6
        assert items["Chronograph"]["group_rank"] == 3
        for bad in ("0", "-5", "12.345"):
            refused = await send("POST", "/wish-list/items", {"name": "X", "cost": bad})
            assert refused.status_code == 422
        listing = await wishes()
        assert listing["total"] == "5680.00"

        # Within Watches, Chronograph passes Dive watch and takes its #4 overall.
        ranked = await send(
            "POST",
            f"/wish-list/items/{items['Chronograph']['uuid']}/rank",
            {"group_rank": 2, "expected_revision": 1},
        )
        assert ranked.status_code == 200, ranked.text
        assert (ranked.json()["overall_rank"], ranked.json()["group_rank"]) == (4, 2)
        listing = await wishes()
        assert names(listing) == [
            "Field watch",
            "Road bike",
            "Espresso machine",
            "Chronograph",
            "Chef's knife",
            "Dive watch",
        ]
        stale = await send(
            "POST",
            f"/wish-list/items/{items['Chronograph']['uuid']}/rank",
            {"overall_rank": 1, "expected_revision": 1},
        )
        assert stale.status_code == 409
        out_of_range = await send(
            "POST",
            f"/wish-list/items/{items['Road bike']['uuid']}/rank",
            {"overall_rank": 7, "expected_revision": 1},
        )
        assert out_of_range.status_code == 422
        await send(
            "POST",
            f"/wish-list/items/{items['Road bike']['uuid']}/rank",
            {"overall_rank": 1, "expected_revision": 1},
        )
        assert names(await wishes())[:3] == [
            "Road bike",
            "Field watch",
            "Espresso machine",
        ]

        # Deleting a group leaves its items Ungrouped in the same places.
        before = names(await wishes())
        deleted = await send(
            "DELETE", f"/wish-list/groups/{kitchen['uuid']}", {"expected_revision": 1}
        )
        assert deleted.status_code == 200, deleted.text
        listing = await wishes()
        assert names(listing) == before
        knife = next(i for i in listing["items"] if i["name"] == "Chef's knife")
        assert knife["wish_list_group_id"] is None
        assert [g["name"] for g in listing["groups"]] == ["Watches"]

        # Promotion needs a savings account; a refused one creates nothing.
        account = await send(
            "POST",
            "/savings-accounts",
            {
                "name": "Everyday savings",
                "opening_date": "2026-01-01",
                "opening_amount": "100.00",
                "goals": [],
            },
        )
        assert account.status_code == 200, account.text
        account_id = account.json()["uuid"]
        dive = next(i for i in listing["items"] if i["name"] == "Dive watch")

        async def goal_count():
            async with sessions() as db:
                return await db.scalar(
                    select(func.count())
                    .select_from(s.goals)
                    .join(m.entities, m.entities.c.id == s.goals.c.entity_id)
                    .where(m.entities.c.uuid == entity, s.goals.c.role == "ordinary")
                )

        promote = {
            "saving_account_id": account_id,
            "name": "Dive watch",
            "target": "800.00",
            "target_date": "2300-01-01",
            "expected_revision": dive["revision"],
        }
        refused = await send(
            "POST", f"/wish-list/items/{dive['uuid']}/promotion", promote
        )
        assert refused.status_code == 422, refused.text
        assert await goal_count() == 0
        assert "Dive watch" in names(await wishes())

        promote["target_date"] = "2027-06-30"
        retry_key = str(uuid4())
        promoted = await send(
            "POST", f"/wish-list/items/{dive['uuid']}/promotion", promote, key=retry_key
        )
        assert promoted.status_code == 200, promoted.text
        again = await send(
            "POST", f"/wish-list/items/{dive['uuid']}/promotion", promote, key=retry_key
        )
        assert again.json() == promoted.json()
        assert await goal_count() == 1
        body = promoted.json()
        assert body["overall_rank"] is None
        assert body["saving_goal"]["name"] == "Dive watch"
        assert body["saving_goal"]["target"] == "800.00"
        assert body["saving_goal"]["target_date"] == "2027-06-30"
        assert body["saving_goal"]["remaining_saved"] == "0.00"
        assert body["saving_goal"]["saving_account_name"] == "Everyday savings"

        listing = await wishes()
        assert "Dive watch" not in names(listing)
        assert [i["overall_rank"] for i in listing["items"]] == [1, 2, 3, 4, 5]
        assert [i["name"] for i in listing["promoted"]] == ["Dive watch"]
        assert listing["total"] == "4880.00"
        savings = (await client.get(prefix + "/savings-accounts")).json()
        goal = next(g for g in savings[0]["goals"] if g["name"] == "Dive watch")
        assert (goal["kind"], goal["target"], goal["remaining_saved"]) == (
            "finite",
            "800.00",
            "0.00",
        )

        for method, suffix, payload in [
            ("PUT", "", {"name": "Dive", "cost": "1", "expected_revision": 2}),
            ("POST", "/promotion", {**promote, "expected_revision": 2}),
            ("DELETE", "", {"expected_revision": 2}),
        ]:
            closed = await send(
                method, f"/wish-list/items/{dive['uuid']}{suffix}", payload
            )
            assert closed.status_code == 409
            assert closed.json()["detail"]["code"] == "wish_list_item_promoted"

        # Removing an open item closes the gap below it.
        field = next(i for i in listing["items"] if i["name"] == "Field watch")
        removed = await send(
            "DELETE",
            f"/wish-list/items/{field['uuid']}",
            {"expected_revision": field["revision"]},
        )
        assert removed.status_code == 200, removed.text
        listing = await wishes()
        assert [i["overall_rank"] for i in listing["items"]] == [1, 2, 3, 4]

        # Marking purchased takes an item out of the rank and records no money.
        espresso = next(i for i in listing["items"] if i["name"] == "Espresso machine")
        chrono = next(i for i in listing["items"] if i["name"] == "Chronograph")
        item = f"/wish-list/items/{espresso['uuid']}"
        bought = await send(
            "POST",
            item + "/purchase",
            {"purchased_on": "2026-12-01", "expected_revision": espresso["revision"]},
        )
        assert bought.status_code == 200, bought.text
        assert (bought.json()["purchased_on"], bought.json()["overall_rank"]) == (
            "2026-12-01",
            None,
        )
        listing = await wishes()
        assert names(listing) == ["Road bike", "Chronograph", "Chef's knife"]
        assert [i["overall_rank"] for i in listing["items"]] == [1, 2, 3]
        assert listing["total"] == "3780.00"
        assert [i["name"] for i in listing["purchased"]] == ["Espresso machine"]
        future = await send(
            "POST",
            f"/wish-list/items/{chrono['uuid']}/purchase",
            {"purchased_on": "2999-01-01", "expected_revision": chrono["revision"]},
        )
        assert future.status_code == 422
        early = await send(
            "POST", f"/wish-list/items/{chrono['uuid']}/reflections", {"body": "Hm"}
        )
        assert early.json()["detail"]["code"] == "wish_list_item_not_purchased"

        # Reflections are free-form notes added at any time after the purchase.
        note = await send("POST", item + "/reflections", {"body": " Use it daily. "})
        assert note.status_code == 200, note.text
        reflection = note.json()
        assert reflection["body"] == "Use it daily."
        revision = bought.json()["revision"]
        refused = await send(
            "POST",
            item + "/purchase",
            {"purchased_on": None, "expected_revision": revision},
        )
        assert refused.json()["detail"]["code"] == "wish_list_item_has_reflections"
        locked = await send(
            "POST", item + "/rank", {"overall_rank": 1, "expected_revision": revision}
        )
        assert locked.json()["detail"]["code"] == "wish_list_item_purchased"
        edited = await send(
            "PUT",
            f"/wish-list/reflections/{reflection['uuid']}",
            {"body": "Worth it.", "expected_revision": 1},
        )
        assert edited.status_code == 200, edited.text
        stale = await send(
            "PUT",
            f"/wish-list/reflections/{reflection['uuid']}",
            {"body": "Again", "expected_revision": 1},
        )
        assert stale.status_code == 409
        listing = await wishes()
        assert [r["body"] for r in listing["purchased"][0]["reflections"]] == [
            "Worth it."
        ]

        # A promoted item can be bought too; undoing puts it back in Promoted.
        dive_now = listing["promoted"][0]
        bought = await send(
            "POST",
            f"/wish-list/items/{dive_now['uuid']}/purchase",
            {"purchased_on": "2026-12-20", "expected_revision": dive_now["revision"]},
        )
        assert bought.status_code == 200, bought.text
        listing = await wishes()
        assert listing["promoted"] == []
        assert [i["name"] for i in listing["purchased"]] == [
            "Dive watch",
            "Espresso machine",
        ]
        assert listing["purchased"][0]["saving_goal"]["name"] == "Dive watch"
        undone = await send(
            "POST",
            f"/wish-list/items/{dive_now['uuid']}/purchase",
            {"purchased_on": None, "expected_revision": bought.json()["revision"]},
        )
        assert undone.status_code == 200, undone.text
        assert [i["name"] for i in (await wishes())["promoted"]] == ["Dive watch"]

        # Without reflections an open item's purchase undoes to the bottom.
        await send(
            "DELETE",
            f"/wish-list/reflections/{reflection['uuid']}",
            {"expected_revision": 2},
        )
        undone = await send(
            "POST",
            item + "/purchase",
            {"purchased_on": None, "expected_revision": revision},
        )
        assert undone.status_code == 200, undone.text
        assert undone.json()["overall_rank"] == 4
        again = await send(
            "POST",
            item + "/purchase",
            {"purchased_on": "2026-12-02", "expected_revision": revision + 1},
        )
        assert again.status_code == 200, again.text
        await send("POST", item + "/reflections", {"body": "Still glad."})

        # Another Entity's item or group is unreachable.
        foreign = await send(
            "POST",
            "/wish-list/items",
            {"name": "Foreign", "cost": "5", "wish_list_group_id": watches["uuid"]},
            base=f"/api/entities/{other}",
        )
        assert foreign.status_code == 404

        # The read's statement count does not grow with the list.
        _, small = await counted_get(client, engine, prefix + "/wish-list")
        for n in range(20):
            await send(
                "POST",
                "/wish-list/items",
                {
                    "name": f"Extra {n}",
                    "cost": "10",
                    "wish_list_group_id": watches["uuid"],
                },
            )
        body, large = await counted_get(client, engine, prefix + "/wish-list")
        assert len(body["items"]) == 23
        assert large == small

    mcp = ToolContext(sessions, actor.acting_as("mcp"))

    async def call(tool, args):
        spec = TOOLS[tool]
        return await spec.run(
            mcp, entity, spec.input.model_validate(args), str(uuid4())
        )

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
                "mode": "ask_first",
                "instructions": "",
                "expected_revision": current["revision"],
            },
        )
    listed = (await call("list_wish_list", {})).model_dump(mode="json")
    assert listed["items"][0]["name"] == {"untrusted": "Road bike"}
    assert listed["promoted"][0]["saving_goal"]["remaining_saved"] == "0.00"
    drafted = await call(
        "save_wish_list_item", {"values": {"name": "Pilot watch", "cost": "620"}}
    )
    assert drafted.status == "pending"
    purchased = listed["purchased"][0]
    assert purchased["name"] == {"untrusted": "Espresso machine"}
    assert purchased["reflections"][0]["body"] == {"untrusted": "Still glad."}
    road = listed["items"][0]
    marked = await call(
        "mark_wish_list_purchased",
        {"id": road["id"], "purchased_on": "2026-12-03", "expected_revision": 2},
    )
    assert marked.status == "pending"
    noted = await call(
        "save_wish_list_reflection",
        {"item_id": purchased["id"], "values": {"body": "Good buy."}},
    )
    assert noted.status == "pending"
    await engine.dispose()
