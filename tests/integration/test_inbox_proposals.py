"""The inbox proposal run against real PostgreSQL with the stub model (TDD 12).

Synthetic data only. Covers the run's contract: it chunks every waiting item
without a proposal, leaves unsure items with an empty proposal, records
nothing, keeps existing proposals, and stops when its credential is revoked,
the agent is Read only, or the owner stops it.
"""

import asyncio
import json
import os
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from accanto.app import create_app
from accanto.config import settings
from accanto.db import get_session
from accanto.models import agent as a
from accanto.models import inbox as st
from accanto.models import jobs as j
from accanto.models import monthly as m
from accanto.services import inbox_proposals
from accanto.services.api_keys import issue_key
from accanto.services.jobs import JobRunner

URL = os.environ.get("ACCANTO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Requires isolated PostgreSQL")


def latest(ref, day, amount, payee, kind="ordinary"):
    return {
        "source_ref": ref,
        "parent_ref": None,
        "account_ref": "acct",
        "account_name": "Example Checking",
        "financial_date": day.isoformat(),
        "amount": amount,
        "payee": payee,
        "source_category": None,
        "memo": None,
        "kind": kind,
        "cleared": True,
        "approved": True,
        "deleted": False,
    }


def test_proposal_run_covers_the_batch_and_stops_when_it_must():
    asyncio.run(scenario())


async def scenario():
    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL, hide_parameters=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db, db.begin():
        user = await db.scalar(
            insert(m.users)
            .values(issuer="proposal-run-test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity, entity_id = (
            await db.execute(
                insert(m.entities)
                .values(owner_id=user, name="Synthetic run Entity", time_zone="UTC")
                .returning(m.entities.c.uuid, m.entities.c.id)
            )
        ).one()
        key = await issue_key(db, user, "Synthetic run test")
        await db.execute(
            insert(a.settings).values(
                entity_id=entity_id, enabled=True, mode="ask_first"
            )
        )
        source = await db.scalar(
            insert(st.sources)
            .values(
                entity_id=entity_id,
                kind="ynab",
                external_ref=f"synthetic-{uuid4()}",
                name="Synthetic source",
                start_date=date(2026, 10, 1),
            )
            .returning(st.sources.c.id)
        )
        rows = [
            latest(
                f"shop-{n}",
                date(2026, 10, 1 + n % 28),
                f"-{10 + n}.00",
                f"Sample Shop {n}",
            )
            for n in range(27)
        ] + [
            latest("unknown", date(2026, 10, 30), "-42.00", "Unknown Vendor"),
            latest(
                "transfer",
                date(2026, 10, 30),
                "-500.00",
                "Transfer",
                "transfer_on_budget",
            ),
            latest("pay", date(2026, 10, 31), "3100.00", "Demo Payroll Co"),
            latest("kept", date(2026, 10, 2), "-7.00", "Example Coffee Cart"),
        ]
        for row in rows:
            await db.execute(
                insert(st.staged).values(
                    entity_id=entity_id,
                    source_id=source,
                    source_ref=row["source_ref"],
                    financial_date=date.fromisoformat(row["financial_date"]),
                    latest=row,
                    # The owner's own proposal on one item must survive the run.
                    proposal={"category": "spending", "rationale": "Mine."}
                    if row["source_ref"] == "kept"
                    else None,
                )
            )

    config = settings.model_copy(
        update={"agent_model": "stub", "browser_origin": "http://test"}
    )
    app = create_app()
    app.state.auth_settings = config

    async def dependency():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_session] = dependency
    runner = JobRunner(
        config,
        sessions,
        {inbox_proposals.KIND: inbox_proposals.proposal_step(config, sessions)},
    )

    async def advance(run_id, limit=10):
        """Step the runner until this run finishes; leftover runs may also step."""
        for _ in range(limit):
            await runner.tick()
            await runner.registry.join()
            state = await stored(run_id)
            if state["state"] not in j.ACTIVE:
                return state
        raise AssertionError("the run did not finish")

    async def stored(run_id):
        async with sessions() as db:
            return (
                (await db.execute(select(j.runs).where(j.runs.c.uuid == run_id)))
                .one()
                ._mapping
            )

    async def item(ref):
        async with sessions() as db:
            return (
                (
                    await db.execute(
                        select(st.staged).where(
                            st.staged.c.source_id == source,
                            st.staged.c.source_ref == ref,
                        )
                    )
                )
                .one()
                ._mapping
            )

    path = f"/api/entities/{entity}/inbox/proposal-run"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {key['key']}"},
    ) as client:
        started = await client.post(path)
        assert started.status_code == 202, started.text
        again = (await client.post(path)).json()
        run_id = started.json()["run"]["id"]
        # One active run per Entity: starting again returns it.
        assert again["run"]["id"] == run_id
        assert again["waiting"] == 31 and again["proposed"] == 1

        finished = await advance(run_id)
        # 30 items without a proposal: a step of 25, then one of 5.
        assert finished["state"] == "succeeded" and finished["steps"] == 2
        assert finished["counts"] == {"proposed": 29, "needs_you": 1, "failed": 0}

        unsure = await item("unknown")
        assert unsure["proposal"]["category"] is None
        assert unsure["proposal"]["rationale"].startswith("Not sure")
        assert unsure["proposal_rejection"]["code"] == "needs_choice"
        assert (await item("transfer"))["proposal"]["skip"] is True
        assert (await item("pay"))["proposal"]["category"] == "income"
        assert (await item("kept"))["proposal"]["rationale"] == "Mine."
        shop = await item("shop-3")
        assert shop["proposal"]["category"] == "spending"
        assert shop["proposed_interface"] == "agent" and shop["status"] == "waiting"

        view = (await client.get(path)).json()
        assert view["run"]["state"] == "succeeded"
        assert (view["waiting"], view["proposed"], view["needs_you"]) == (31, 31, 1)
        # A chunked read for MCP clients and the flow.
        page = await client.get(
            f"/api/entities/{entity}/inbox", params={"status": "waiting", "limit": 5}
        )
        assert [i["payee"] for i in page.json()][:1] == ["Sample Shop 0"]
        assert len(page.json()) == 5

        async with sessions() as db:
            assert not await db.scalar(
                select(func.count())
                .select_from(m.entries)
                .where(m.entries.c.entity_id == entity_id)
            )

        # Read only: agents cannot change the Entity, so no run starts.
        async with sessions() as db, db.begin():
            await db.execute(
                update(a.settings)
                .where(a.settings.c.entity_id == entity_id)
                .values(mode="read_only")
            )
        blocked = await client.post(path)
        assert (
            blocked.status_code == 403
            and blocked.json()["detail"]["code"] == "read_only"
        )
        async with sessions() as db, db.begin():
            await db.execute(
                update(a.settings)
                .where(a.settings.c.entity_id == entity_id)
                .values(mode="ask_first")
            )
            await db.execute(
                update(st.staged)
                .where(
                    st.staged.c.source_ref == "shop-0", st.staged.c.source_id == source
                )
                .values(proposal=None)
            )

        # The owner stops a run: it is cancelled and its steps cannot settle.
        stopping = (await client.post(path)).json()["run"]["id"]
        stopped = (await client.delete(path)).json()
        assert (
            stopped["run"]["id"] == stopping and stopped["run"]["state"] == "cancelled"
        )

        # A crashed step leaves a lease and the proposals already committed.
        saved = await item("shop-3")
        interrupted = (await client.post(path)).json()["run"]["id"]
        async with sessions() as db, db.begin():
            await db.execute(
                update(j.runs)
                .where(j.runs.c.uuid == interrupted)
                .values(state="running", claims=1, claimed_at=datetime.now(UTC))
            )
        assert (await client.get(path)).json()["run"]["state"] == "running"
        async with sessions() as db, db.begin():
            await db.execute(
                update(j.runs)
                .where(j.runs.c.uuid == interrupted)
                .values(claimed_at=datetime.now(UTC) - timedelta(minutes=11))
            )
        view = (await client.get(path)).json()
        assert (view["run"]["state"], view["run"]["error_code"]) == (
            "failed",
            "interrupted",
        )
        assert view["run"]["finished_at"] is not None and view["proposed"] == 30
        assert (await stored(interrupted))["state"] == "running"  # GET is read-only.
        retried = (await client.post(path)).json()["run"]["id"]
        assert (
            retried != interrupted and (await stored(interrupted))["state"] == "failed"
        )
        assert (await advance(retried))["counts"] == {
            "proposed": 1,
            "needs_you": 0,
            "failed": 0,
        }
        assert (await item("shop-3")) == saved
        assert (await item("shop-0"))["proposal"] is not None

        # A revoked key stops the run at its next step, with a fixed code.
        async with sessions() as db, db.begin():
            await db.execute(
                update(st.staged)
                .where(
                    st.staged.c.source_ref == "shop-0", st.staged.c.source_id == source
                )
                .values(proposal=None)
            )
        response = await client.post(path)
        assert response.status_code == 202, response.text
        revoked_run = response.json()["run"]["id"]
        async with sessions() as db, db.begin():
            await db.execute(
                update(m.keys)
                .where(m.keys.c.user_id == user)
                .values(revoked_at=datetime.now(UTC))
            )
        failed = await advance(revoked_run)
        assert failed["state"] == "failed"
        assert failed["error_code"] == "invalid_credential"
        assert (await item("shop-0"))["proposal"] is None

    await engine.dispose()


def test_proposal_run_sends_payee_history_and_corrections():
    asyncio.run(history_scenario())


async def history_scenario():
    """Recorded and skipped items with the batch's payees reach the prompt,
    with the agent's earlier proposal marked accepted or corrected."""
    import json

    from pydantic_ai.models.function import FunctionModel

    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL, hide_parameters=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db, db.begin():
        user = await db.scalar(
            insert(m.users)
            .values(issuer="proposal-history-test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity, entity_id = (
            await db.execute(
                insert(m.entities)
                .values(owner_id=user, name="Synthetic history Entity", time_zone="UTC")
                .returning(m.entities.c.uuid, m.entities.c.id)
            )
        ).one()
        key = await issue_key(db, user, "Synthetic history test")
        await db.execute(
            insert(a.settings).values(
                entity_id=entity_id, enabled=True, mode="ask_first"
            )
        )
        source = await db.scalar(
            insert(st.sources)
            .values(
                entity_id=entity_id,
                kind="ynab",
                external_ref=f"synthetic-{uuid4()}",
                name="Synthetic source",
                start_date=date(2026, 10, 1),
            )
            .returning(st.sources.c.id)
        )
        groceries = await db.scalar(
            insert(m.spending_subcategories)
            .values(entity_id=entity_id, name="Groceries")
            .returning(m.spending_subcategories.c.uuid)
        )
        agent_guess = {
            "category": "fixed_cost",
            "assignment": "unassigned",
            "funding": None,
            "refund_of": None,
            "skip": False,
            "tag_ids": [],
            "rationale": "Looks recurring.",
        }
        agent_right = {
            **agent_guess,
            "category": "spending",
            "assignment": str(groceries),
            "rationale": "A grocer.",
        }
        for ref, day, amount, payee, proposal in [
            ("grocer-old", date(2026, 10, 3), "-61.00", "Sample Grocer", agent_guess),
            ("grocer-older", date(2026, 10, 1), "-44.00", "Sample Grocer", agent_right),
            ("mover", date(2026, 10, 4), "-200.00", "Example Mover", None),
            ("cafe", date(2026, 10, 5), "-4.00", "Elsewhere Cafe", None),
            ("grocer-new", date(2026, 11, 2), "-58.00", " sample grocer ", None),
            ("mover-new", date(2026, 11, 3), "-210.00", "Example Mover", None),
        ]:
            await db.execute(
                insert(st.staged).values(
                    entity_id=entity_id,
                    source_id=source,
                    source_ref=ref,
                    financial_date=day,
                    latest=latest(ref, day, amount, payee),
                    proposal=proposal,
                    proposed_by_user_id=user if proposal else None,
                    proposed_interface="agent" if proposal else None,
                )
            )

    config = settings.model_copy(
        update={"agent_model": "stub", "browser_origin": "http://test"}
    )
    app = create_app()
    app.state.auth_settings = config

    async def dependency():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_session] = dependency
    prompts = []

    def capture(messages, info):
        prompts.append(
            "".join(
                str(part.content)
                for message in messages
                for part in message.parts
                if getattr(part, "part_kind", "") == "user-prompt"
            )
        )
        return inbox_proposals._stub(messages, info)

    runner = JobRunner(
        config,
        sessions,
        {
            inbox_proposals.KIND: inbox_proposals.proposal_step(
                config, sessions, lambda config, key: FunctionModel(capture)
            )
        },
    )
    prefix = f"/api/entities/{entity}/inbox"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {key['key']}"},
    ) as client:
        items = {
            i["source_ref"]: i
            for i in (await client.get(prefix, params={"status": "waiting"})).json()
        }

        async def act(ref, action, body=None):
            response = await client.post(
                f"{prefix}/{items[ref]['id']}/{action}",
                json={"expected_revision": items[ref]["revision"], **(body or {})},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert response.status_code == 200, response.text

        # The owner corrects the agent's fixed-cost guess to Groceries.
        chosen = {"category": "spending", "assignment": str(groceries)}
        await act("grocer-old", "record", {"completion": chosen})
        await act("grocer-older", "record", {"completion": chosen})
        await act("mover", "skip")
        await act("cafe", "record", {"completion": {"category": "spending"}})

        run = (await client.post(f"{prefix}/proposal-run")).json()["run"]["id"]
        for _ in range(5):
            await runner.tick()
            await runner.registry.join()
        view = (await client.get(f"{prefix}/proposal-run")).json()
        assert view["run"]["id"] == run and view["run"]["state"] == "succeeded"

    assert len(prompts) == 1
    history = json.loads(prompts[0].split("HISTORY:\n", 1)[1].split("\n\n", 1)[0])
    # Newest first; payees match ignoring case and spaces; Elsewhere Cafe is
    # not in the batch, so it is left out.
    assert [(h["payee"]["untrusted"], h["date"]) for h in history] == [
        ("Example Mover", "2026-10-04"),
        ("Sample Grocer", "2026-10-03"),
        ("Sample Grocer", "2026-10-01"),
    ]
    mover, corrected, accepted = history
    assert mover["owner_chose"] == {"skip": True} and "agent" not in mover
    assert corrected["agent"] == "corrected"
    assert corrected["agent_proposed"] == {
        "category": "fixed_cost",
        "assignment": "unassigned",
    }
    assert corrected["owner_chose"] == {
        "category": "spending",
        "assignment": str(groceries),
        "funding": "income",
        "tag_ids": [],
    }
    assert accepted["agent"] == "accepted" and "agent_proposed" not in accepted
    assert accepted["owner_chose"] == corrected["owner_chose"]
    await engine.dispose()


@pytest.mark.parametrize("lookup", [True, False])
def test_payee_lookup_searches_only_clean_merchant_names(lookup):
    asyncio.run(lookup_scenario(lookup))


async def lookup_scenario(lookup):
    """Payee lookup (TDD 28): when on, unsure outflows are searched by their
    cleaned merchant name only and re-proposed with the evidence; an outage
    leaves the item unsure; people, inflows and amounts never reach a search.
    When off, nothing is searched."""
    from pydantic_ai.models.function import FunctionModel

    from accanto.services.retrieval import StubRetriever

    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL, hide_parameters=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db, db.begin():
        user = await db.scalar(
            insert(m.users)
            .values(issuer="payee-lookup-test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity, entity_id = (
            await db.execute(
                insert(m.entities)
                .values(owner_id=user, name="Synthetic lookup Entity", time_zone="UTC")
                .returning(m.entities.c.uuid, m.entities.c.id)
            )
        ).one()
        key = await issue_key(db, user, "Synthetic lookup test")
        await db.execute(
            insert(a.settings).values(
                entity_id=entity_id, enabled=True, mode="ask_first", payee_lookup=lookup
            )
        )
        source = await db.scalar(
            insert(st.sources)
            .values(
                entity_id=entity_id,
                kind="ynab",
                external_ref=f"synthetic-{uuid4()}",
                name="Synthetic source",
                start_date=date(2026, 10, 1),
            )
            .returning(st.sources.c.id)
        )
        for ref, amount, payee in [
            ("vendor", "-42.17", "SQ *Unknown Vendor 0412"),
            ("vendor-again", "-13.00", "SQ *UNKNOWN VENDOR 9921"),
            ("offline", "-9.00", "Unknown Offline Shop"),
            ("person", "-60.00", "Zelle payment Unknown Person"),
            ("payer", "75.00", "Unknown Payer"),
            ("known", "-5.00", "Sample Grocer"),
        ]:
            day = date(2026, 10, 7)
            await db.execute(
                insert(st.staged).values(
                    entity_id=entity_id,
                    source_id=source,
                    source_ref=ref,
                    financial_date=day,
                    latest=latest(ref, day, amount, payee),
                )
            )

    config = settings.model_copy(
        update={"agent_model": "stub", "browser_origin": "http://test"}
    )
    app = create_app()
    app.state.auth_settings = config

    async def dependency():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_session] = dependency
    prompts, search = [], StubRetriever()

    def capture(messages, info):
        prompts.append(
            "".join(
                str(part.content)
                for message in messages
                for part in message.parts
                if getattr(part, "part_kind", "") == "user-prompt"
            )
        )
        return inbox_proposals._stub(messages, info)

    runner = JobRunner(
        config,
        sessions,
        {
            inbox_proposals.KIND: inbox_proposals.proposal_step(
                config,
                sessions,
                lambda config, key: FunctionModel(capture),
                lambda model: search,
            )
        },
    )
    prefix = f"/api/entities/{entity}/inbox"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {key['key']}"},
    ) as client:
        await client.post(f"{prefix}/proposal-run")
        for _ in range(5):
            await runner.tick()
            await runner.registry.join()
        view = (await client.get(f"{prefix}/proposal-run")).json()
        items = {
            i["source_ref"]: i
            for i in (await client.get(prefix, params={"status": "waiting"})).json()
        }
    await engine.dispose()

    assert view["run"]["state"] == "succeeded"
    if not lookup:
        assert search.queries == [] and len(prompts) == 1
        assert items["vendor"]["proposal"]["category"] is None
        return
    # One search per cleaned name: no amounts, processor prefixes or references.
    # Both vendor payees share one search, whichever item came first.
    assert sorted(q.casefold() for q in search.queries) == [
        "unknown offline shop",
        "unknown vendor",
    ]
    assert view["run"]["counts"] == {
        "proposed": 3,
        "needs_you": 3,
        "failed": 0,
        "looked_up": 1,
        "lookup_failed": 1,
    }
    # The second request carries only the looked-up items and fenced evidence.
    assert len(prompts) == 2 and "<web_evidence>" in prompts[1]
    again = json.loads(prompts[1].split("ITEMS:\n", 1)[1].split("\n\n", 1)[0])
    assert {i["item_id"] for i in again} == {
        items["vendor"]["id"],
        items["vendor-again"]["id"],
    }
    for ref in ("vendor", "vendor-again"):
        proposal = items[ref]["proposal"]
        assert proposal["category"] == "spending"
        assert proposal["rationale"] == "Looked up unknown-vendor.example.test."
    for ref in ("offline", "person", "payer"):
        assert items[ref]["proposal"]["category"] is None
    assert items["known"]["proposal"]["category"] == "spending"


def test_a_note_answers_needs_you_and_reaches_the_next_run():
    asyncio.run(note_scenario())


async def note_scenario():
    """The owner's note reaches the proposer. A new note on a Needs you item
    clears that unsure proposal so the next run proposes again with it; a note
    on a confident proposal keeps it."""
    from pydantic_ai.models.function import FunctionModel

    assert URL and URL.rsplit("/", 1)[-1].endswith("_test")
    engine = create_async_engine(URL, hide_parameters=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db, db.begin():
        user = await db.scalar(
            insert(m.users)
            .values(issuer="proposal-note-test", subject=str(uuid4()))
            .returning(m.users.c.id)
        )
        entity, entity_id = (
            await db.execute(
                insert(m.entities)
                .values(owner_id=user, name="Synthetic note Entity", time_zone="UTC")
                .returning(m.entities.c.uuid, m.entities.c.id)
            )
        ).one()
        key = await issue_key(db, user, "Synthetic note test")
        await db.execute(
            insert(a.settings).values(
                entity_id=entity_id, enabled=True, mode="ask_first"
            )
        )
        source = await db.scalar(
            insert(st.sources)
            .values(
                entity_id=entity_id,
                kind="ynab",
                external_ref=f"synthetic-{uuid4()}",
                name="Synthetic source",
                start_date=date(2026, 10, 1),
            )
            .returning(st.sources.c.id)
        )
        for ref, amount, payee in [
            # The stub leaves payees with "Unknown" unsure.
            ("mixed", "-83.40", "Unknown Marketplace"),
            ("grocer", "-21.00", "Sample Grocer"),
        ]:
            day = date(2026, 10, 9)
            await db.execute(
                insert(st.staged).values(
                    entity_id=entity_id,
                    source_id=source,
                    source_ref=ref,
                    financial_date=day,
                    latest=latest(ref, day, amount, payee),
                )
            )

    config = settings.model_copy(
        update={"agent_model": "stub", "browser_origin": "http://test"}
    )
    app = create_app()
    app.state.auth_settings = config

    async def dependency():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_session] = dependency
    prompts = []

    def capture(messages, info):
        prompts.append(
            "".join(
                str(part.content)
                for message in messages
                for part in message.parts
                if getattr(part, "part_kind", "") == "user-prompt"
            )
        )
        return inbox_proposals._stub(messages, info)

    runner = JobRunner(
        config,
        sessions,
        {
            inbox_proposals.KIND: inbox_proposals.proposal_step(
                config, sessions, lambda config, key: FunctionModel(capture)
            )
        },
    )
    prefix = f"/api/entities/{entity}/inbox"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {key['key']}"},
    ) as client:

        async def waiting():
            response = await client.get(prefix, params={"status": "waiting"})
            return {i["source_ref"]: i for i in response.json()}

        async def run():
            await client.post(f"{prefix}/proposal-run")
            for _ in range(5):
                await runner.tick()
                await runner.registry.join()

        async def note(item, text):
            response = await client.put(
                f"{prefix}/{item['id']}/note",
                json={"expected_revision": item["revision"], "note": text},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert response.status_code == 200, response.text
            return response.json()

        await run()
        items = await waiting()
        assert items["mixed"]["proposal"]["category"] is None
        assert items["grocer"]["proposal"]["category"] == "spending"
        first = json.loads(prompts[0].split("ITEMS:\n", 1)[1].split("\n\n", 1)[0])
        assert all(i["note"] is None for i in first)

        mixed = await note(items["mixed"], "Diapers and paper towels")
        grocer = await note(items["grocer"], "Weekly shop")
        assert mixed["proposal"] is None and mixed["note"] == "Diapers and paper towels"
        assert grocer["proposal"]["category"] == "spending"
        view = (await client.get(f"{prefix}/proposal-run")).json()
        assert (view["waiting"], view["proposed"], view["needs_you"]) == (2, 1, 0)

        await run()
        items = await waiting()
    await engine.dispose()

    # Only the noted item is proposed again, and its note reaches the model.
    assert len(prompts) == 2
    again = json.loads(prompts[1].split("ITEMS:\n", 1)[1].split("\n\n", 1)[0])
    assert [(i["item_id"], i["note"]) for i in again] == [
        (items["mixed"]["id"], {"untrusted": "Diapers and paper towels"})
    ]
    assert items["mixed"]["proposal"] is not None
