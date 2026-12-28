"""Transactions inbox against real PostgreSQL and the fake YNAB server.

Every value is synthetic. Covers the TDD's rule-to-verification table: staging is
not recording, proposals never write entries, recording goes through the normal
entry/refund commands, failures change nothing, and retries do not duplicate.
"""

import asyncio
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import event, func, insert, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.config import settings
from accanto.db import get_session
from accanto.domains.inbox import StagedTransactionInput
from accanto.models import agent as a
from accanto.models import inbox as st
from accanto.models import monthly as m
from accanto.services.access import RejectionError, issue_session
from accanto.services.api_keys import issue_key
from accanto.services.browser_auth import csrf_token
from accanto.services.inbox import read_inbox, read_item
from tests.fakes import ynab_server as y
from tests.integration.read_cost import counted_get

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not URL, reason="Use an isolated migrated test database"
)

TRANSACTIONS = [
    y.transaction("t-repair", "2026-11-06", -640000, "Sample Plumbing Co", "Rent"),
    y.transaction("t-shirt", "2026-11-03", -90000, "Example Outfitters", "Clothing"),
    y.transaction("t-return1", "2026-11-09", 48000, "Example Outfitters", "Clothing"),
    y.transaction("t-return2", "2026-11-10", 48000, "Example Outfitters", "Clothing"),
    y.transaction("t-coffee", "2026-11-04", -6500, "Example Coffee Cart", "Dining Out"),
    y.transaction("t-gift", "2026-11-12", -30000, "Fixture Food Bank", "Charity"),
    # Selected out: a card account is not imported in this scenario.
    y.transaction("t-card", "2026-11-05", -10000, "Mock Air", "Vacation", acct=y.CARD),
]


def test_transactions_inbox_end_to_end():
    asyncio.run(scenario())


def test_record_many_statement_budget():
    asyncio.run(record_many_budget())


async def record_many_budget():
    from accanto.dtos.inbox import BulkRecordInput
    from accanto.routers.inbox import record_many

    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    try:
        async with sessions.begin() as session:
            actor = await session.scalar(
                insert(m.users)
                .values(issuer="batch", subject=str(uuid4()))
                .returning(m.users.c.id)
            )
            token = (await issue_key(session, actor, "Synthetic batch"))["key"]
            entity_id, entity = (
                await session.execute(
                    insert(m.entities)
                    .values(owner_id=actor, name="Batch test", time_zone="UTC")
                    .returning(m.entities.c.id, m.entities.c.uuid)
                )
            ).one()
            day = date(2026, 11, 1)
            source = await session.scalar(
                insert(st.sources)
                .values(
                    entity_id=entity_id,
                    kind="ynab",
                    external_ref="synthetic",
                    name="Test",
                    start_date=day,
                )
                .returning(st.sources.c.id)
            )
            group = await session.scalar(
                insert(m.spending_subcategories)
                .values(entity_id=entity_id, name="Synthetic group")
                .returning(m.spending_subcategories.c.uuid)
            )
            tag = await session.scalar(
                insert(m.tags)
                .values(entity_id=entity_id, name="Synthetic tag")
                .returning(m.tags.c.uuid)
            )
            rows = []
            for i in range(48):
                ref = f"sample-{i}"
                facts = StagedTransactionInput(
                    ref, "test", "Synthetic", day, Decimal(-i - 1), "Test", "ordinary"
                )
                rows.append(
                    dict(
                        entity_id=entity_id,
                        source_id=source,
                        source_ref=ref,
                        financial_date=day,
                        latest=facts.latest(),
                        proposal={
                            "category": "spending",
                            "assignment": str(group),
                            "tag_ids": [str(tag)],
                        },
                        proposed_by_user_id=actor,
                    )
                )
            ids = list(
                (
                    await session.scalars(
                        insert(st.staged).returning(st.staged.c.uuid), rows
                    )
                ).all()
            )

        counts = []
        for batch in (ids[:1], ids[1:]):
            statements = 0

            def count_statement(*_args):
                nonlocal statements
                statements += 1

            body = BulkRecordInput.model_validate(
                {"items": [{"item_id": item, "expected_revision": 1} for item in batch]}
            )
            async with sessions() as session:
                event.listen(
                    engine.sync_engine, "before_cursor_execute", count_statement
                )
                try:
                    result = await record_many(entity, body, session, token)
                finally:
                    event.remove(
                        engine.sync_engine, "before_cursor_execute", count_statement
                    )
                counts.append(statements)
                assert [r["item_id"] for r in result["results"]] == list(
                    map(str, batch)
                )
                for row in result["results"]:
                    assert (
                        row["ok"]
                        and row["item"]["actual_entry_id"] == row["entry"]["uuid"]
                    )
                    assert row["entry"]["tag_ids"] == [str(tag)]
                    assert row["entry"]["spending_subcategory_id"] == str(group)
                assert await record_many(entity, body, session, token) == result
        assert counts[0] == counts[1] <= 20
        async with sessions.begin() as session:
            for table, expected in ((m.entries, 48), (m.outcomes, 48), (m.audit, 96)):
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(table)
                        .where(table.c.entity_id == entity_id)
                    )
                    == expected
                )
            # Each item, rather than the whole request, has its own audit identity.
            assert (
                await session.scalar(
                    select(func.count(func.distinct(m.audit.c.operation_uuid))).where(
                        m.audit.c.entity_id == entity_id
                    )
                )
                == 48
            )
    finally:
        await engine.dispose()


async def scenario():
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    async with sessions() as session, session.begin():
        user = await session.scalar(
            insert(m.users)
            .values(issuer="inbox-test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity_row = await session.execute(
            insert(m.entities)
            .values(owner_id=user, name="Synthetic inbox Entity", time_zone="UTC")
            .returning(m.entities.c.uuid, m.entities.c.id)
        )
        entity, entity_id = entity_row.one()
        key = await issue_key(session, user, "Synthetic inbox test")
        # Source setup needs a browser session; API keys cannot reach it (TDD 03).
        browser = await issue_session(session, user)

    fake = y.FakeYnab(transactions=TRANSACTIONS)
    app = create_app()
    app.state.auth_settings = settings.model_copy(
        update={
            "source_secret_key": SecretStr(Fernet.generate_key().decode()),
            "ynab_api_url": "http://fake-ynab/v1",
            "agent_model": "stub",
            "browser_origin": "http://test",
            "browser_csrf_secret": SecretStr("synthetic-inbox-csrf-secret-long-enough"),
        }
    )
    app.state.ynab_transport = httpx.ASGITransport(app=fake.app)

    async def dependency():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = dependency
    prefix = f"/api/entities/{entity}"

    async def count(table, *where):
        async with sessions() as session:
            return await session.scalar(
                select(func.count()).select_from(table).where(*where)
            )

    async def entries():
        return await count(
            m.entries,
            m.entries.c.entity_id == entity_id,
            m.entries.c.deleted_at.is_(None),
        )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {key['key']}"},
    ) as client:

        async def command(method, suffix, body, *, request_key=None):
            return await client.request(
                method,
                prefix + suffix,
                json=body,
                headers={"Idempotency-Key": request_key or str(uuid4())},
            )

        async def setup(method, suffix, body=None):
            """Source setup as the signed-in owner (cookie + CSRF, no API key)."""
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

        async def item(ref):
            rows = (
                await client.get(
                    prefix + "/inbox",
                    params={
                        "status": [
                            "waiting",
                            "skipped",
                            "recorded",
                            "conflict",
                            "removed",
                        ]
                    },
                )
            ).json()
            return next(r for r in rows if r["source_ref"] == ref)

        # Setup: a goal with $180 saved, and a Review for November.
        account = await command(
            "POST",
            "/savings-accounts",
            {
                "name": "Synthetic reserve",
                "opening_date": "2026-10-01",
                "opening_amount": "180.00",
                "goals": [
                    {
                        "name": "Home repair",
                        "kind": "ongoing",
                        "opening_amount": "180.00",
                    }
                ],
            },
        )
        assert account.status_code == 200, account.text
        goal = next(g for g in account.json()["goals"] if g["name"] == "Home repair")
        plan = await command(
            "POST",
            "/plans",
            {
                "name": "Synthetic inbox Plan",
                "incomes": [{"name": "Synthetic pay", "amount": "2000.00"}],
                "spending": "1000.00",
            },
        )
        saved = await command(
            "POST",
            f"/plans/{plan.json()['plan_id']}/versions",
            {"expected_revision": 1},
        )
        review = await command(
            "POST",
            "/reviews",
            {"month": "2026-11-01", "version_id": saved.json()["version"]["uuid"]},
        )
        assert review.status_code == 200, review.text

        # The token lives in Settings; sources cannot be set up before it.
        missing = await setup("GET", "/sources/ynab/plans")
        assert missing.status_code == 409
        assert missing.json()["detail"]["code"] == "provider_not_configured"
        keyed = await command(
            "PUT",
            "/transaction-provider",
            {"kind": "ynab", "access_token": y.FAKE_TOKEN, "expected_revision": 0},
        )
        assert keyed.status_code == 403
        wrong = await setup(
            "PUT",
            "/transaction-provider",
            {
                "kind": "ynab",
                "access_token": "synthetic-wrong-token",
                "expected_revision": 0,
            },
        )
        assert wrong.json()["detail"]["code"] == "source_unauthorized"
        assert (await setup("GET", "/transaction-provider")).json() == {
            "kind": None,
            "configured": False,
            "revision": 0,
        }
        saved = await setup(
            "PUT",
            "/transaction-provider",
            {"kind": "ynab", "access_token": y.FAKE_TOKEN, "expected_revision": 0},
        )
        assert saved.status_code == 200, saved.text
        assert saved.json() == {"kind": "ynab", "configured": True, "revision": 1}
        assert y.FAKE_TOKEN not in (await setup("GET", "/transaction-provider")).text
        async with sessions() as session:
            stored = await session.scalar(
                select(st.providers.c.secret_ciphertext).where(
                    st.providers.c.entity_id == entity_id
                )
            )
        assert stored and y.FAKE_TOKEN not in stored
        plans = await setup("GET", "/sources/ynab/plans")
        assert {p["id"] for p in plans.json()} >= {y.PLAN, y.EURO_PLAN}

        # Connect: only a USD plan the saved token can read.
        keyed = await command(
            "POST", "/sources/ynab", {"plan_id": y.PLAN, "start_date": "2026-11-01"}
        )
        assert keyed.status_code == 403
        euro = await setup(
            "POST",
            "/sources/ynab",
            {"plan_id": y.EURO_PLAN, "start_date": "2026-11-01"},
        )
        assert euro.status_code == 422
        assert euro.json()["detail"]["code"] == "unsupported_currency"
        connected = await setup(
            "POST",
            "/sources/ynab",
            {"plan_id": y.PLAN, "start_date": "2026-11-01"},
        )
        assert connected.status_code == 200, connected.text
        source = connected.json()
        sync_path = f"/sources/{source['id']}/sync"
        unselected = await client.post(prefix + sync_path)
        assert unselected.status_code == 422
        accounts = (await setup("GET", f"/sources/{source['id']}/accounts")).json()
        assert {a["id"] for a in accounts} == {
            y.CHECKING,
            y.CARD,
            y.SAVINGS,
            y.BROKERAGE,
        }
        selected = await setup(
            "PUT",
            f"/sources/{source['id']}/accounts",
            {"expected_revision": source["revision"], "account_ids": [y.CHECKING]},
        )
        assert selected.status_code == 200, selected.text

        # Failures change nothing: a YNAB 5xx leaves cursor and inbox unchanged.
        fake.failure = 500
        failed = await client.post(prefix + sync_path)
        fake.failure = None
        assert failed.status_code == 502
        assert failed.json()["detail"]["code"] == "source_unavailable"
        assert (await client.get(prefix + "/inbox")).json() == []
        assert not (await client.get(prefix + "/sources")).json()[0]["synced"]

        synced = await client.post(prefix + sync_path)
        assert synced.status_code == 200, synced.text
        assert synced.json()["counts"]["added"] == 6
        assert synced.json()["counts"]["ignored"] == 1
        detail = (await client.get(prefix + "/reviews/2026-11-01")).json()
        assert detail["inbox_waiting"] == 6
        assert detail["actual"]["spending_recorded"] is None
        again = await client.post(prefix + sync_path)
        assert again.json()["counts"]["added"] == 0
        assert again.json()["counts"]["unchanged"] == 0  # delta returned nothing

        # Sync and propose: the sync stands when the run cannot start, and says why.
        woke = asyncio.Event()
        app.state.wake_jobs = woke.set
        both_path = f"/sources/{source['id']}/sync-and-propose"
        off = await client.post(prefix + both_path)
        assert off.status_code == 200, off.text
        assert off.json()["counts"]["added"] == 0 and off.json()["proposals"] is None
        assert off.json()["proposal_error"]["code"] == "agent_disabled"
        async with sessions() as session, session.begin():
            await session.execute(
                insert(a.settings).values(
                    entity_id=entity_id, enabled=True, mode="read_only"
                )
            )
        read_only = (await client.post(prefix + both_path)).json()
        assert read_only["proposal_error"]["code"] == "read_only"
        assert (await client.get(prefix + "/inbox/proposal-run")).json()[
            "blocked"
        ] == "read_only"
        assert not woke.is_set()
        async with sessions() as session, session.begin():
            await session.execute(
                update(a.settings)
                .where(a.settings.c.entity_id == entity_id)
                .values(mode="ask_first")
            )
        started = (await client.post(prefix + both_path)).json()
        assert started["proposal_error"] is None
        assert started["proposals"]["run"]["state"] == "queued"
        assert woke.is_set()
        assert (
            started["proposals"]["waiting"] == 6 and not started["proposals"]["blocked"]
        )
        # No runner here; stop the run so the manual proposals below stand alone.
        await client.delete(prefix + "/inbox/proposal-run")

        # Proposals for every item create no entries; dry runs store rejections.
        # Guilt-free spending's assignment is a Spending subcategory (TDD 07).
        clothing = (
            await command("POST", "/spending-subcategories", {"name": "Clothing"})
        ).json()
        refs = {
            r: await item(r)
            for r in ("t-repair", "t-shirt", "t-return1", "t-return2", "t-coffee")
        }
        proposals = await command(
            "PUT",
            "/inbox/proposals",
            {
                "proposals": [
                    {
                        "item_id": refs["t-repair"]["id"],
                        "expected_revision": refs["t-repair"]["revision"],
                        "category": "spending",
                        "funding": goal["uuid"],
                        "rationale": "Home repair payee",
                    },
                    {
                        "item_id": refs["t-shirt"]["id"],
                        "expected_revision": refs["t-shirt"]["revision"],
                        "category": "spending",
                        "assignment": clothing["uuid"],
                        "rationale": "Clothing is guilt-free",
                    },
                    {
                        "item_id": refs["t-coffee"]["id"],
                        "expected_revision": refs["t-coffee"]["revision"],
                        "category": "saving",
                        "rationale": "Deliberately incomplete",
                    },
                    {
                        "item_id": refs["t-return2"]["id"],
                        "expected_revision": 99,
                        "skip": True,
                    },
                ]
            },
        )
        assert proposals.status_code == 200, proposals.text
        results = {r["item_id"]: r for r in proposals.json()["results"]}
        repair = results[refs["t-repair"]["id"]]["item"]
        assert repair["proposal"]["rationale"] == "Home repair payee"
        assert repair["proposal_rejection"] is not None  # $640 from $180 saved
        assert results[refs["t-shirt"]["id"]]["item"]["proposal_rejection"] is None
        coffee = results[refs["t-coffee"]["id"]]["item"]
        assert coffee["proposal_rejection"]["code"] == "needs_choice"
        assert results[refs["t-return2"]["id"]]["error"]["code"] == "stale_revision"
        assert await entries() == 0

        # The proposed filter, including an item whose proposal was cleared.
        async def proposed_refs(proposed):
            listed = await client.get(prefix + "/inbox", params={"proposed": proposed})
            return {r["source_ref"] for r in listed.json()}

        cleared = await command(
            "DELETE",
            f"/inbox/{coffee['id']}/proposal",
            {"expected_revision": coffee["revision"]},
        )
        assert cleared.status_code == 200, cleared.text
        assert await proposed_refs("true") == {"t-repair", "t-shirt"}
        unproposed = await proposed_refs("false")
        assert {"t-coffee", "t-return2"} <= unproposed
        assert not unproposed & {"t-repair", "t-shirt"}
        coffee_proposal = await command(
            "PUT",
            f"/inbox/{coffee['id']}/proposal",
            {
                "expected_revision": cleared.json()["revision"],
                "category": "saving",
                "rationale": "Deliberately incomplete",
            },
        )
        assert coffee_proposal.status_code == 200, coffee_proposal.text
        detail = (await client.get(prefix + "/reviews/2026-11-01")).json()
        assert detail["inbox_waiting"] == 6
        assert detail["actual"]["spending_recorded"] is None

        # Recording runs the real savings check under the Entity lock.
        rejected = await client.post(
            prefix + f"/inbox/{repair['id']}/record",
            json={"expected_revision": repair["revision"]},
        )
        assert rejected.status_code in {409, 422}, rejected.text
        repair = await item("t-repair")
        assert repair["status"] == "waiting"
        assert repair["rejection"]["code"] == rejected.json()["detail"]["code"]
        assert await entries() == 0
        recorded = await client.post(
            prefix + f"/inbox/{repair['id']}/record",
            json={
                "expected_revision": repair["revision"],
                "completion": {"category": "spending", "funding": "income"},
            },
        )
        assert recorded.status_code == 200, recorded.text
        assert recorded.json()["entry"]["amount"] == "640.00"
        assert recorded.json()["entry"]["funding_origin"] == "income"
        assert recorded.json()["item"]["status"] == "recorded"

        # A refund links to its purchase; the cap rejects a second $48.
        shirt = await item("t-shirt")
        purchase = await client.post(
            prefix + f"/inbox/{shirt['id']}/record",
            json={"expected_revision": shirt["revision"]},
        )
        assert purchase.status_code == 200, purchase.text
        purchase_id = purchase.json()["entry"]["uuid"]
        assert purchase.json()["entry"]["spending_subcategory_id"] == clothing["uuid"]
        first = await item("t-return1")
        candidates = prefix + f"/inbox/{first['id']}/refund-candidates"
        matched = (await client.get(candidates, params={"q": "outfitters"})).json()
        assert matched[0]["uuid"] == purchase_id
        assert matched[0]["remaining_refundable"] == "90.00"
        assert (await client.get(candidates, params={"q": "unmatched"})).json() == []
        spending_inflow = await client.post(
            prefix + f"/inbox/{first['id']}/record",
            json={
                "expected_revision": first["revision"],
                "completion": {"category": "spending"},
            },
        )
        assert spending_inflow.json()["detail"]["code"] == "needs_refund_link"
        second = await item("t-return2")
        refunds = (
            await command(
                "POST",
                "/inbox/record",
                {
                    "items": [
                        {
                            "item_id": it["id"],
                            "expected_revision": it["revision"],
                            "completion": {"refund_of": purchase_id},
                        }
                        for it in (first, second)
                    ]
                },
            )
        ).json()["results"]
        assert (
            refunds[0]["ok"] and refunds[0]["entry"]["remaining_refundable"] == "42.00"
        )
        assert refunds[1]["error"]["code"] == "invalid_refund"
        refund = await client.post(
            prefix + f"/inbox/{first['id']}/record",
            json={
                "expected_revision": first["revision"],
                "completion": {"refund_of": purchase_id},
            },
        )
        assert refund.status_code == 200, refund.text
        assert refund.json()["entry"]["remaining_refundable"] == "42.00"
        assert refund.json()["entry"]["spending_subcategory_name"] == "Clothing"
        linked = (await client.get(prefix + "/inbox/linked-entries")).json()
        assert any(
            row["uuid"] == purchase_id
            and row["spending_subcategory_name"] == "Clothing"
            for row in linked["entries"]
        )
        assert any(
            row["uuid"] == purchase_id and row["remaining_refundable"] == "42.00"
            for row in linked["purchases"]
        )
        assert (await client.get(candidates, params={"q": "outfitters"})).json() == []
        second = await item("t-return2")
        capped = await client.post(
            prefix + f"/inbox/{second['id']}/record",
            json={
                "expected_revision": second["revision"],
                "completion": {"refund_of": purchase_id},
            },
        )
        assert capped.status_code == 422
        assert capped.json()["detail"]["code"] == "invalid_refund"
        assert (await item("t-return2"))["rejection"]["code"] == "invalid_refund"

        # Contributions record through their own command; the proposal dry run too.
        recipient = await command(
            "POST", "/giving-recipients", {"name": "Fixture food bank", "target": None}
        )
        gift = await item("t-gift")
        gift_proposal = await command(
            "PUT",
            f"/inbox/{gift['id']}/proposal",
            {
                "expected_revision": gift["revision"],
                "category": "giving",
                "assignment": recipient.json()["uuid"],
                "rationale": "Synthetic: donations go to the food bank",
            },
        )
        assert gift_proposal.status_code == 200, gift_proposal.text
        assert gift_proposal.json()["proposal_rejection"] is None
        # A stale row does not consume the retry key or the goal balance. The
        # accepted contribution can be replayed through the single-item route.
        choices = {
            "category": "giving",
            "assignment": recipient.json()["uuid"],
            "funding": goal["uuid"],
        }
        gifts = (
            await command(
                "POST",
                "/inbox/record",
                {
                    "items": [
                        {
                            "item_id": gift["id"],
                            "expected_revision": revision,
                            "completion": choices,
                        }
                        for revision in (
                            gift_proposal.json()["revision"] + 1,
                            gift_proposal.json()["revision"],
                        )
                    ]
                },
            )
        ).json()["results"]
        assert gifts[0]["error"]["code"] == "stale_revision"
        assert gifts[1]["entry"]["funding_goal_id"] == goal["uuid"]
        donated = await client.post(
            prefix + f"/inbox/{gift['id']}/record",
            json={
                "expected_revision": gift_proposal.json()["revision"],
                "completion": choices,
            },
        )
        assert donated.status_code == 200, donated.text
        assert donated.json()["entry"]["category"] == "giving"
        assert (
            donated.json()["entry"]["giving_recipient_id"] == recipient.json()["uuid"]
        )

        # Skip and return to waiting.
        second = await item("t-return2")
        skipped = await command(
            "POST",
            f"/inbox/{second['id']}/skip",
            {"expected_revision": second["revision"]},
        )
        assert skipped.json()["status"] == "skipped"
        unskipped = await command(
            "POST",
            f"/inbox/{second['id']}/unskip",
            {"expected_revision": skipped.json()["revision"]},
        )
        assert unskipped.json()["status"] == "waiting"

        # Batch resolve: each item is its own write, so one rejection keeps the rest.
        coffee, second = await item("t-coffee"), await item("t-return2")
        audits = await count(m.audit, m.audit.c.entity_id == entity_id)
        batch = {
            "items": [
                {"item_id": coffee["id"], "expected_revision": coffee["revision"]},
                {"item_id": second["id"], "expected_revision": second["revision"] + 5},
            ]
        }
        ignored = await command("POST", "/inbox/skip", batch, request_key="batch-1")
        retried = await command("POST", "/inbox/skip", batch, request_key="batch-1")
        assert ignored.status_code == retried.status_code == 200, ignored.text
        assert ignored.json() == retried.json()
        first_result, stale = ignored.json()["results"]
        assert first_result["ok"] and first_result["item"]["status"] == "skipped"
        assert stale == {
            "item_id": second["id"],
            "ok": False,
            "error": {"code": "stale_revision", "message": stale["error"]["message"]},
        }
        assert (await item("t-return2"))["status"] == "waiting"
        assert await count(m.audit, m.audit.c.entity_id == entity_id) == audits + 1
        returned = await command(
            "POST",
            "/inbox/unskip",
            {
                "items": [
                    {
                        "item_id": coffee["id"],
                        "expected_revision": first_result["item"]["revision"],
                    }
                ]
            },
        )
        assert returned.json()["results"][0]["item"]["status"] == "waiting"

        # One choice for several items records the valid ones; undo returns them.
        coffee, second = await item("t-coffee"), await item("t-return2")
        before_entries = await entries()
        batch_record = await client.post(
            prefix + "/inbox/record",
            json={
                "items": [
                    {
                        "item_id": it["id"],
                        "expected_revision": it["revision"],
                        "completion": {"category": "spending", "funding": "income"},
                    }
                    for it in (coffee, second)
                ]
            },
        )
        coffee_result, inflow_result = batch_record.json()["results"]
        assert coffee_result["ok"] and coffee_result["entry"]["amount"] == "6.50"
        assert inflow_result["error"]["code"] == "needs_refund_link"
        assert await entries() == before_entries + 1
        assert (await item("t-return2"))["rejection"]["code"] == "needs_refund_link"
        undone = await command(
            "POST",
            "/inbox/undo",
            {
                "items": [
                    {
                        "item_id": coffee["id"],
                        "expected_revision": coffee_result["item"]["revision"],
                    }
                ]
            },
        )
        assert undone.json()["results"][0]["item"]["status"] == "waiting"
        assert await entries() == before_entries

        # The owner's note: one note on several items, each its own write; it
        # survives a re-sync and recording keeps it after the payee and memo.
        coffee, second = await item("t-coffee"), await item("t-return2")
        noted = await command(
            "PUT",
            "/inbox/note",
            {
                "note": "  A gift card for a friend, not dining out.  ",
                "items": [
                    {"item_id": coffee["id"], "expected_revision": coffee["revision"]},
                    {"item_id": second["id"], "expected_revision": 1},
                ],
            },
        )
        assert noted.status_code == 200, noted.text
        noted_coffee, stale_note = noted.json()["results"]
        assert (
            noted_coffee["item"]["note"] == "A gift card for a friend, not dining out."
        )
        assert noted_coffee["item"]["noted_at"] is not None
        assert stale_note["error"]["code"] == "stale_revision"
        assert (await item("t-return2"))["note"] == ""
        await client.post(prefix + sync_path)
        assert (await item("t-coffee"))["note"] == noted_coffee["item"]["note"]
        too_long = await command(
            "PUT",
            f"/inbox/{coffee['id']}/note",
            {"expected_revision": noted_coffee["item"]["revision"], "note": "x" * 1001},
        )
        assert too_long.status_code == 422

        # Retries don't duplicate: Enter twice records one entry and one audit.
        coffee = await item("t-coffee")
        body = {
            "expected_revision": coffee["revision"],
            "completion": {"category": "spending"},
        }
        before_entries = await entries()
        first_press = await client.post(
            prefix + f"/inbox/{coffee['id']}/record", json=body
        )
        audits = await count(m.audit, m.audit.c.entity_id == entity_id)
        second_press = await client.post(
            prefix + f"/inbox/{coffee['id']}/record", json=body
        )
        assert first_press.status_code == second_press.status_code == 200
        assert first_press.json() == second_press.json()
        assert first_press.json()["entry"]["note"] == (
            "Example Coffee Cart · A gift card for a friend, not dining out."
        )
        locked = await command(
            "PUT",
            f"/inbox/{coffee['id']}/note",
            {"expected_revision": first_press.json()["item"]["revision"], "note": ""},
        )
        assert locked.status_code == 409
        assert locked.json()["detail"]["code"] == "inbox_status"
        assert await entries() == before_entries + 1
        assert await count(m.audit, m.audit.c.entity_id == entity_id) == audits
        entry_audit = await count(
            m.audit,
            m.audit.c.record_type == "actual_entry",
            m.audit.c.interface == "inbox",
            m.audit.c.action == "create_entry",
            m.audit.c.record_uuid == first_press.json()["entry"]["uuid"],
        )
        assert entry_audit == 1

        # Undo soft-deletes through the normal delete command.
        coffee = await item("t-coffee")
        undone = await command(
            "POST",
            f"/inbox/{coffee['id']}/undo",
            {"expected_revision": coffee["revision"]},
        )
        assert undone.status_code == 200, undone.text
        assert undone.json()["item"]["status"] == "waiting"
        assert undone.json()["entry"]["deleted_at"] is not None
        assert await entries() == before_entries

        detail = (await client.get(prefix + "/reviews/2026-11-01")).json()
        assert detail["actual"]["spending_recorded"] == "682.00"  # 640 + 90 - 48
        assert detail["inbox_waiting"] == 2

        # The owner's financial date moves the entry to another month; the
        # item keeps YNAB's date. Proposals and ignores never carry one.
        coffee = await item("t-coffee")
        proposed_date = await command(
            "PUT",
            f"/inbox/{coffee['id']}/proposal",
            {
                "expected_revision": coffee["revision"],
                "category": "spending",
                "financial_date": "2026-12-01",
            },
        )
        assert proposed_date.status_code == 422
        skipped_date = await command(
            "POST",
            f"/inbox/{coffee['id']}/record",
            {
                "expected_revision": coffee["revision"],
                "completion": {"skip": True, "financial_date": "2026-12-01"},
            },
        )
        assert skipped_date.json()["detail"]["code"] == "invalid_proposal"
        coffee = await item("t-coffee")
        dated = await command(
            "POST",
            f"/inbox/{coffee['id']}/record",
            {
                "expected_revision": coffee["revision"],
                "completion": {"category": "spending", "financial_date": "2026-12-01"},
            },
        )
        assert dated.status_code == 200, dated.text
        dated_id = dated.json()["entry"]["uuid"]
        assert dated.json()["entry"]["financial_date"] == "2026-12-01"
        assert dated.json()["item"]["financial_date"] == "2026-11-04"
        linked = (await client.get(prefix + "/inbox/linked-entries")).json()
        dates = {row["uuid"]: row["financial_date"] for row in linked["entries"]}
        assert dates[dated_id] == "2026-12-01"
        november = (await client.get(prefix + "/reviews/2026-11-01")).json()
        assert november["actual"]["spending_recorded"] == "682.00"
        december = (
            await client.get(prefix + "/activity/page", params={"month": "2026-12-01"})
        ).json()
        assert [e["uuid"] for e in december["entries"]] == [dated_id]
        undone = await command(
            "POST",
            f"/inbox/{coffee['id']}/undo",
            {"expected_revision": dated.json()["item"]["revision"]},
        )
        assert undone.status_code == 200, undone.text

        # F7 default: a deletion after recording flags a conflict, never edits.
        fake.delete("t-repair")
        fake.delete("t-return2")
        changes = await client.post(prefix + sync_path)
        assert changes.json()["counts"]["conflicts"] == 1
        assert changes.json()["counts"]["removed"] == 1
        repair = await item("t-repair")
        assert repair["status"] == "conflict"
        assert (await item("t-return2"))["status"] == "removed"
        assert await entries() == before_entries
        kept = await command(
            "POST",
            f"/inbox/{repair['id']}/resolve",
            {"expected_revision": repair["revision"], "resolution": "keep"},
        )
        assert kept.status_code == 200, kept.text
        assert kept.json()["status"] == "recorded"
        assert (await client.get(prefix + "/reviews/2026-11-01")).json()[
            "inbox_waiting"
        ] == 1

        # Removing the Settings token stops syncing; the source stays connected.
        removed = await setup(
            "DELETE", "/transaction-provider", {"expected_revision": 1}
        )
        assert removed.json() == {"kind": None, "configured": False, "revision": 2}
        orphaned = await client.post(prefix + sync_path)
        assert orphaned.json()["detail"]["code"] == "provider_not_configured"
        assert (await client.get(prefix + "/sources")).json()[0]["connected"]

        path = prefix + "/inbox/linked-entries"
        before, cost = await counted_get(client, engine, path)
        async with sessions() as db, db.begin():
            await db.execute(
                insert(m.entries),
                [
                    dict(
                        entity_id=entity_id,
                        financial_date=date(2026, 9, 1),
                        category="spending",
                        amount=1,
                        note="Synthetic unrelated purchase",
                    )
                    for _ in range(1000)
                ],
            )
        after, larger_cost = await counted_get(client, engine, path)
        assert larger_cost == cost
        for field in ("entries", "purchases"):
            assert sorted(after[field], key=lambda r: r["uuid"]) == sorted(
                before[field], key=lambda r: r["uuid"]
            )
    await engine.dispose()


def test_inbox_reads_batch_item_views():
    asyncio.run(batch_read_scenario())


async def batch_read_scenario():
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine)
    month = date(2026, 11, 1)
    proposed_at = datetime(2026, 11, 2, tzinfo=UTC)
    parent_ref = "synthetic-split"

    async def add_source(session, entity_id, ref):
        return (
            await session.execute(
                insert(st.sources)
                .values(
                    entity_id=entity_id,
                    kind="ynab",
                    external_ref=ref,
                    name=ref,
                    start_date=month,
                )
                .returning(st.sources.c.id, st.sources.c.uuid)
            )
        ).one()

    def line(
        entity_id, source_id, ref, amount, *, day=month, parent=parent_ref, **fields
    ):
        facts = StagedTransactionInput(
            ref,
            "synthetic-account",
            "Test account",
            day,
            Decimal(amount),
            "Test payee",
            "ordinary",
            parent_ref=parent,
            deleted=fields.get("status") == "removed",
        )
        return dict(
            entity_id=entity_id,
            source_id=source_id,
            source_ref=ref,
            parent_ref=parent,
            financial_date=day,
            latest=facts.latest(),
            **fields,
        )

    try:
        async with sessions.begin() as session:
            user_id, user_uuid = (
                await session.execute(
                    insert(m.users)
                    .values(issuer="inbox-test", subject=str(uuid4()))
                    .returning(m.users.c.id, m.users.c.uuid)
                )
            ).one()
            token = (await issue_key(session, user_id, "Synthetic batch test"))["key"]
            entity_id, entity = (
                await session.execute(
                    insert(m.entities)
                    .values(owner_id=user_id, name="Batch test", time_zone="UTC")
                    .returning(m.entities.c.id, m.entities.c.uuid)
                )
            ).one()
            other_entity = await session.scalar(
                insert(m.entities)
                .values(owner_id=user_id, name="Other Entity", time_zone="UTC")
                .returning(m.entities.c.id)
            )
            source_id, source = await add_source(session, entity_id, "Synthetic A")
            second_id, second = await add_source(session, entity_id, "Synthetic B")
            foreign_id, foreign = await add_source(session, other_entity, "Synthetic C")
            entry_id, entry_uuid = (
                await session.execute(
                    insert(m.entries)
                    .values(
                        entity_id=entity_id,
                        financial_date=month,
                        category="spending",
                        amount=Decimal("3.25"),
                        note="Synthetic",
                    )
                    .returning(m.entries.c.id, m.entries.c.uuid)
                )
            ).one()
            for values in (
                line(
                    entity_id,
                    source_id,
                    "a-recorded",
                    "-3.25",
                    status="recorded",
                    actual_entry_id=entry_id,
                    proposal={"category": "spending"},
                    proposed_by_user_id=user_id,
                    proposed_interface="web",
                    proposed_at=proposed_at,
                ),
                line(entity_id, source_id, "a-skipped", "-1.05", status="skipped"),
                line(
                    entity_id, source_id, "a-next-month", "0.30", day=date(2026, 12, 1)
                ),
                line(entity_id, source_id, "a-removed", "-8.00", status="removed"),
                line(entity_id, second_id, "b-waiting", "-2.71"),
                line(other_entity, foreign_id, "c-waiting", "-19.00"),
            ):
                await session.execute(insert(st.staged).values(values))

        async with sessions() as session:
            filters = dict(statuses=["recorded", "waiting"], month=month, source=None)
            statements = 0

            def count_statement(*_args):
                nonlocal statements
                statements += 1

            async def measured_list():
                nonlocal statements
                statements = 0
                event.listen(
                    engine.sync_engine, "before_cursor_execute", count_statement
                )
                try:
                    rows = await read_inbox(session, token, entity, **filters)
                    return rows, statements
                finally:
                    event.remove(
                        engine.sync_engine, "before_cursor_execute", count_statement
                    )

            small, small_count = await measured_list()
            assert [r["source_ref"] for r in small] == ["a-recorded", "b-waiting"]
            recorded, waiting = small
            assert recorded["source_id"] == str(source)
            assert recorded["actual_entry_id"] == str(entry_uuid)
            assert recorded["proposed_by"] == {
                "user_id": str(user_uuid),
                "interface": "web",
                "at": str(proposed_at),
            }
            assert recorded["split"] == {"lines": 3, "total": "-4.00"}
            assert waiting["source_id"] == str(second)
            assert waiting["actual_entry_id"] is None and waiting["proposed_by"] is None
            assert waiting["split"] == {"lines": 1, "total": "-2.71"}
            for row in small:
                assert await read_item(session, token, entity, UUID(row["id"])) == row
            assert await read_inbox(
                session, token, entity, **(filters | {"source": source})
            ) == [recorded]
            with pytest.raises(RejectionError, match="Record is unavailable"):
                await read_inbox(
                    session, token, entity, **(filters | {"source": foreign})
                )

            async with session.begin():
                entries = (
                    await session.execute(
                        insert(m.entries).returning(
                            m.entries.c.id,
                            m.entries.c.uuid,
                            sort_by_parameter_order=True,
                        ),
                        [
                            dict(
                                entity_id=entity_id,
                                financial_date=month,
                                category="spending",
                                amount=Decimal("1.09"),
                                note="Synthetic",
                            )
                            for _ in range(150)
                        ],
                    )
                ).all()
                await session.execute(
                    insert(st.staged),
                    [
                        line(
                            entity_id,
                            source_id,
                            f"z-{i:03}",
                            "-1.09",
                            parent=None,
                            status="recorded",
                            actual_entry_id=id_,
                            proposal={"category": "spending"},
                            proposed_by_user_id=user_id,
                        )
                        for i, (id_, _) in enumerate(entries)
                    ],
                )
            large, large_count = await measured_list()
            assert large[:2] == small
            assert [r["source_ref"] for r in large[2:]] == [
                f"z-{i:03}" for i in range(150)
            ]
            assert [r["actual_entry_id"] for r in large[2:]] == [
                str(uuid) for _, uuid in entries
            ]
            assert all(
                r["split"] is None and r["proposed_by"]["user_id"] == str(user_uuid)
                for r in large[2:]
            )
            assert large_count <= small_count + 1, (small_count, large_count)
    finally:
        await engine.dispose()
