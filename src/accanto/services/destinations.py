"""Destination commands under the shared authorized Entity transaction."""

from datetime import UTC, date, datetime
from decimal import Decimal

import logfire
from sqlalchemy import BigInteger, any_, bindparam, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import ARRAY

from accanto.db import read_snapshot
from accanto.domains.destinations import (
    contribution_amount,
    contribution_target,
    opening_date_allowed,
    opening_move_allowed,
    require_new_destination,
)
from accanto.domains.entity import entity_today
from accanto.domains.targets import dated_target_check, target_date_allowed
from accanto.dtos.destinations import EXPECTATIONS, TRAITS
from accanto.dtos.targets import check_view
from accanto.models import destinations as d
from accanto.models import monthly as m
from accanto.services.access import RejectionError
from accanto.services.monthly import authorize, check_revision, scoped


def assignment_field(kind):
    """The entry field naming a contribution's assignment."""
    return "investment_id" if kind == "investment" else "giving_recipient_id"


def resources(kind):
    if kind == "investment":
        return d.investments, d.investment_entries, "investment_id", "investing"
    if kind == "giving":
        return d.recipients, d.giving_entries, "giving_recipient_id", "giving"
    raise ValueError("Unsupported destination type")


async def snapshots(session, kind, rows, entity=None):
    """Destinations as the API reports them. With the Entity, each investment
    with a balance target carries its on-track check (TDD 29)."""
    if not rows:
        return []
    _, assignments, foreign_key, category = resources(kind)
    ids = any_(bindparam("ids", [row["id"] for row in rows], type_=ARRAY(BigInteger)))
    destination = assignments.c[foreign_key]
    totals = dict(
        (
            await session.execute(
                select(destination, func.sum(m.entries.c.amount))
                .select_from(
                    m.entries.join(
                        assignments, assignments.c.actual_entry_id == m.entries.c.id
                    )
                )
                .where(
                    destination == ids,
                    m.entries.c.deleted_at.is_(None),
                    m.entries.c.category == category,
                )
                .group_by(destination)
            )
        ).all()
    )
    today = (
        None if entity is None else entity_today(datetime.now(UTC), entity["time_zone"])
    )
    openings = {}
    latest = {}
    if kind == "investment":
        obs = d.observations.c
        query = select(obs.investment_id, obs.financial_date, obs.amount).where(
            obs.investment_id == ids
        )
        for result, statement in (
            (openings, query.where(obs.is_opening)),
            (
                latest,
                query.where(obs.deleted_at.is_(None))
                .distinct(obs.investment_id)
                .order_by(
                    obs.investment_id, obs.financial_date.desc(), obs.is_opening.asc()
                ),
            ),
        ):
            for investment, day, amount in await session.execute(statement):
                result[investment] = {"date": day.isoformat(), "amount": str(amount)}
    return [
        {
            "uuid": str(row["uuid"]),
            "name": row["name"],
            "target": str(row["target"]) if row["target"] is not None else None,
            "active": row["active"],
            "revision": row["revision"],
            "contribution_progress": str(totals.get(row["id"], Decimal("0.00"))),
            "opening": openings.get(row["id"]),
            "latest": latest.get(row["id"]),
            **(expectations(row) if kind == "investment" else {}),
            **(
                balance_target(row, latest.get(row["id"]), entity, today)
                if kind == "investment"
                else {}
            ),
        }
        for row in rows
    ]


def balance_target(row, latest, entity, today) -> dict:
    """An investment's balance target and, with the Entity, its on-track check.

    It grows from the latest observation at the investment's expected return
    (else the Entity default) with its expected contribution, as Projections do;
    an inactive investment takes no new contributions.
    """
    target, target_date = row["balance_target"], row["balance_target_date"]
    result = {
        "balance_target": None if target is None else str(target),
        "balance_target_date": None if target_date is None else target_date.isoformat(),
        "target_check": None,
    }
    if target is None or entity is None:
        return result
    own = row["expected_return_percent"]
    contribution = row["expected_contribution"] if row["active"] else None
    monthly = Decimal(contribution or 0)
    if contribution is not None and row["expected_contribution_frequency"] == "annual":
        monthly = monthly / 12
    check = dated_target_check(
        target,
        target_date,
        today,
        start=None if latest is None else Decimal(latest["amount"]),
        monthly=monthly,
        annual_percent=entity["default_return_percent"] if own is None else own,
        inflation_percent=entity["inflation_percent"],
    )
    check["return_source"] = "default" if own is None else "investment"
    return result | {"target_check": check_view(check)}


def expectations(row) -> dict:
    """An investment's projection assumptions as the API reports them."""
    return {
        "expected_return_percent": None
        if row["expected_return_percent"] is None
        else str(row["expected_return_percent"]),
        "expected_contribution": None
        if row["expected_contribution"] is None
        else str(row["expected_contribution"]),
        "expected_contribution_frequency": row["expected_contribution_frequency"],
        "tax_treatment": row["tax_treatment"],
        "liquidity": row["liquidity"],
    }


def expectation_values(kind, payload, today, unchanged=()) -> dict:
    """Column values for the assumptions and traits a write sets; giving has none.

    A trait left null keeps its current value, or the column default on create.
    """
    given = {f: payload.get(f) for f in EXPECTATIONS if f not in unchanged}
    traits = {f: payload[f] for f in TRAITS if payload.get(f) is not None}
    if kind == "giving":
        if traits:
            raise RejectionError(
                "invalid_traits",
                "Giving recipients do not have a tax treatment or liquidity.",
                422,
            )
        if any(
            given.get(field) is not None
            for field in (
                "expected_return_percent",
                "expected_contribution",
                "balance_target",
            )
        ):
            raise RejectionError(
                "invalid_expectations",
                "Giving recipients do not have projection assumptions.",
                422,
            )
        return {}
    if "expected_contribution_frequency" in given:
        given["expected_contribution_frequency"] = (
            given["expected_contribution_frequency"] or "monthly"
        )
    if given.get("balance_target_date"):
        given["balance_target_date"] = date.fromisoformat(given["balance_target_date"])
        try:
            target_date_allowed(given["balance_target_date"], today)
        except ValueError as error:
            raise RejectionError("invalid_target_date", str(error), 422) from None
    return given | traits


async def read_destinations(session, token, entity_uuid, kind):
    async with read_snapshot(session):
        _, entity = await authorize(session, token, entity_uuid, lock=False)
        table, _, _, _ = resources(kind)
        rows = (
            (
                await session.execute(
                    select(table)
                    .where(table.c.entity_id == entity["id"])
                    .order_by(table.c.id)
                )
            )
            .mappings()
            .all()
        )
        return await snapshots(session, kind, rows, entity)


async def write_destination(session, entity, operation, payload, target, audit):
    action, kind = operation.split("_", 1)
    table, _, _, _ = resources(kind)
    today = entity_today(datetime.now(UTC), entity["time_zone"])
    if action == "create":
        if kind == "giving" and payload.get("opening"):
            raise RejectionError(
                "invalid_opening",
                "Giving recipients do not have opening balances.",
                422,
            )
        row = (
            (
                await session.execute(
                    insert(table)
                    .values(
                        entity_id=entity["id"],
                        name=payload["name"],
                        target=contribution_target(payload["target"]),
                        **expectation_values(kind, payload, today),
                    )
                    .returning(table)
                )
            )
            .mappings()
            .one()
        )
        await audit(table, row["uuid"], None, dict(row))
        if kind == "investment" and payload.get("opening"):
            observation = (
                (
                    await session.execute(
                        insert(d.observations)
                        .values(
                            entity_id=entity["id"],
                            investment_id=row["id"],
                            financial_date=date.fromisoformat(
                                payload["opening"]["date"]
                            ),
                            amount=payload["opening"]["amount"],
                            is_opening=True,
                        )
                        .returning(d.observations)
                    )
                )
                .mappings()
                .one()
            )
            await audit(d.observations, observation["uuid"], None, dict(observation))
        return (await snapshots(session, kind, [row], entity))[0]
    row = await scoped(session, table, entity["id"], target)
    check_revision(row, payload["expected_revision"])
    if payload.get("opening_date"):
        await move_opening(session, kind, row, payload["opening_date"], audit)
    updated = (
        (
            await session.execute(
                update(table)
                .where(table.c.id == row["id"])
                .values(
                    name=payload["name"],
                    target=contribution_target(payload["target"]),
                    active=payload["active"],
                    revision=row["revision"] + 1,
                    **expectation_values(
                        kind, payload, today, payload.get("unchanged", EXPECTATIONS)
                    ),
                )
                .returning(table)
            )
        )
        .mappings()
        .one()
    )
    await audit(table, row["uuid"], dict(row), dict(updated))
    return (await snapshots(session, kind, [updated], entity))[0]


async def move_opening(session, kind, investment, value, audit):
    """Move the opening date; refuse when current activity would predate it."""
    if kind != "investment":
        raise RejectionError(
            "invalid_opening", "Giving recipients do not have opening balances.", 422
        )
    obs = d.observations.c
    opening = (
        (
            await session.execute(
                select(d.observations).where(
                    obs.investment_id == investment["id"], obs.is_opening
                )
            )
        )
        .mappings()
        .first()
    )
    if opening is None:
        raise RejectionError(
            "no_opening", "This investment has no opening value to move.", 422
        )
    new_date = date.fromisoformat(value)
    if new_date == opening["financial_date"]:
        return
    earliest = await session.scalar(
        select(func.min(obs.financial_date)).where(
            obs.investment_id == investment["id"],
            obs.is_opening.is_(False),
            obs.deleted_at.is_(None),
        )
    )
    entry = await session.scalar(
        select(func.min(m.entries.c.financial_date))
        .select_from(
            m.entries.join(
                d.investment_entries,
                d.investment_entries.c.actual_entry_id == m.entries.c.id,
            )
        )
        .where(
            d.investment_entries.c.investment_id == investment["id"],
            m.entries.c.deleted_at.is_(None),
        )
    )
    try:
        opening_move_allowed(
            new_date, min((day for day in (earliest, entry) if day), default=None)
        )
    except ValueError as error:
        raise RejectionError("activity_before_opening", str(error), 422) from None
    moved = (
        (
            await session.execute(
                update(d.observations)
                .where(obs.id == opening["id"])
                .values(financial_date=new_date, revision=opening["revision"] + 1)
                .returning(d.observations)
            )
        )
        .mappings()
        .one()
    )
    await audit(d.observations, opening["uuid"], dict(opening), dict(moved))


async def entry_snapshot(session, kind, entry):
    _, assignment, foreign_key, _ = resources(kind)
    destination_id = await session.scalar(
        select(assignment.c[foreign_key]).where(
            assignment.c.actual_entry_id == entry["id"]
        )
    )
    table, _, _, _ = resources(kind)
    destination_uuid = (
        await session.scalar(select(table.c.uuid).where(table.c.id == destination_id))
        if destination_id is not None
        else None
    )
    from accanto.models import savings as s
    from accanto.services.savings import current_link
    from accanto.services.tags import entry_tag_uuids

    link = await current_link(session, entry["id"])
    if link is None and entry["deleted_at"] is not None:
        link = (
            (
                await session.execute(
                    select(s.linked_activity)
                    .where(s.linked_activity.c.actual_entry_id == entry["id"])
                    .order_by(s.linked_activity.c.id.desc())
                    .limit(1)
                )
            )
            .mappings()
            .first()
        )
    goal_uuid = (
        await session.scalar(
            select(s.goals.c.uuid).where(s.goals.c.id == link["goal_id"])
        )
        if link
        else None
    )
    return {
        "uuid": str(entry["uuid"]),
        "financial_date": entry["financial_date"].isoformat(),
        "category": entry["category"],
        "amount": str(entry["amount"]),
        "note": entry["note"],
        "is_adjustment": entry["is_adjustment"],
        "is_refund": entry["is_refund"],
        "revision": entry["revision"],
        assignment_field(kind): str(destination_uuid) if destination_uuid else None,
        "funding_origin": "savings" if link else "income",
        "funding_goal_id": str(goal_uuid) if goal_uuid else None,
        "tag_ids": await entry_tag_uuids(session, entry["id"]),
    }


async def read_contributions(session, token, entity_uuid, kind):
    async with read_snapshot(session):
        _, entity = await authorize(session, token, entity_uuid, lock=False)
        _, _, _, category = resources(kind)
        rows = (
            (
                await session.execute(
                    select(m.entries)
                    .where(
                        m.entries.c.entity_id == entity["id"],
                        m.entries.c.category == category,
                        m.entries.c.deleted_at.is_(None),
                    )
                    .order_by(m.entries.c.financial_date, m.entries.c.recording_order)
                )
            )
            .mappings()
            .all()
        )
        with logfire.span("destinations.entry_snapshots", entry_count=len(rows)):
            return [await entry_snapshot(session, kind, row) for row in rows]


async def write_contribution(session, entity, operation, payload, target, audit):
    action, kind, _ = operation.split("_", 2)
    table, assignment, foreign_key, category = resources(kind)
    other = "giving_recipient_id" if kind == "investment" else "investment_id"
    if payload.get(other):
        raise RejectionError(
            "invalid_contribution",
            f"A {kind} contribution names its assignment as {assignment_field(kind)}.",
            422,
        )
    if payload.get("destination_id"):  # transition: the old shared field
        payload = {**payload, assignment_field(kind): payload["destination_id"]}
    old = None
    before = None
    previous_id = None
    if action in {"edit", "delete"}:
        old = await scoped(session, m.entries, entity["id"], target)
        if old["category"] != category:
            raise RejectionError(
                "entry_category", "Use the matching contribution workflow.", 422
            )
        check_revision(old, payload["expected_revision"])
        if old["deleted_at"] is not None:
            raise RejectionError("deleted_entry", "Entry has already been deleted.")
        before = await entry_snapshot(session, kind, old)
        from accanto.models import refunds as r
        from accanto.services.refunds import validate_purchase_edit

        if await session.scalar(
            select(r.refunds.c.id).where(r.refunds.c.refund_entry_id == old["id"])
        ):
            raise RejectionError(
                "linked_refund", "Use the linked refund workflow.", 422
            )
        if category == "giving":
            await validate_purchase_edit(
                session, old, before, payload, deleting=action == "delete"
            )
        previous_id = await session.scalar(
            select(assignment.c[foreign_key]).where(
                assignment.c.actual_entry_id == old["id"]
            )
        )
    if action == "delete":
        assert old is not None
        updated = (
            (
                await session.execute(
                    update(m.entries)
                    .where(m.entries.c.id == old["id"])
                    .values(deleted_at=datetime.now(UTC), revision=old["revision"] + 1)
                    .returning(m.entries)
                )
            )
            .mappings()
            .one()
        )
        from accanto.services.savings import attach_entry, current_link

        previous_link = await current_link(session, old["id"])
        await attach_entry(
            session, entity, updated, previous_link, None, audit, category
        )
        response = await entry_snapshot(session, kind, updated)
        await audit(m.entries, updated["uuid"], before, response)
        return response
    assigned = payload.get(assignment_field(kind))
    destination = (
        await scoped(session, table, entity["id"], assigned) if assigned else None
    )
    if destination and (old is None or destination["id"] != previous_id):
        try:
            require_new_destination(destination["active"])
        except ValueError as error:
            raise RejectionError("inactive_destination", str(error), 422) from None
    entry_date = date.fromisoformat(payload["date"])
    if kind == "investment" and destination:
        opening = await session.scalar(
            select(d.observations.c.financial_date).where(
                d.observations.c.investment_id == destination["id"],
                d.observations.c.is_opening,
            )
        )
        try:
            opening_date_allowed(opening, entry_date)
        except ValueError as error:
            raise RejectionError("before_opening", str(error), 422) from None
    amount = contribution_amount(payload["amount"], adjustment=payload["is_adjustment"])
    values = {
        "entity_id": entity["id"],
        "financial_date": entry_date,
        "category": category,
        "amount": amount,
        "note": payload["note"],
        "is_adjustment": payload["is_adjustment"],
        "revision": old["revision"] + 1 if old else 1,
    }
    statement = (
        update(m.entries).where(m.entries.c.id == old["id"])
        if old
        else insert(m.entries)
    )
    updated = (
        (await session.execute(statement.values(**values).returning(m.entries)))
        .mappings()
        .one()
    )
    from accanto.services.savings import attach_entry, current_link

    previous_link = await current_link(session, old["id"]) if old else None
    await attach_entry(
        session,
        entity,
        updated,
        previous_link,
        payload.get("funding_goal_id"),
        audit,
        category if old else None,
    )
    if destination and destination["id"] != previous_id:
        if previous_id is not None:
            await session.execute(
                delete(assignment).where(assignment.c.actual_entry_id == updated["id"])
            )
        await session.execute(
            insert(assignment).values(
                entity_id=entity["id"],
                actual_entry_id=updated["id"],
                **{foreign_key: destination["id"]},
            )
        )
    elif destination is None and previous_id is not None:
        await session.execute(
            delete(assignment).where(assignment.c.actual_entry_id == updated["id"])
        )
    from accanto.services.tags import tag_entry

    await tag_entry(session, entity, updated, payload.get("tag_ids"), audit)
    response = await entry_snapshot(session, kind, updated)
    await audit(m.entries, updated["uuid"], before, response)
    return response
