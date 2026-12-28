"""Wish list (TDD 31): groups, items, the Overall rank and Promotion.

Writes run inside services.monthly.write under the Entity lock, with retry
identity and audit. Open items hold positions 1..n in the Overall rank; every
write that adds, closes or moves an item rewrites the positions it changes.
Promotion creates the saving goal through the savings service in the same
transaction, so the goal and the closed item succeed or fail together. Marking
an item purchased takes it out of the rank too; reflections are free-form notes
on a purchased item. None of it is money.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import delete, func, insert, select, update

from accanto.db import read_snapshot
from accanto.domains import wish_list as rules
from accanto.domains.entity import entity_today
from accanto.domains.monthly import money
from accanto.models import savings as s
from accanto.models import wish_list as w
from accanto.services.access import RejectionError
from accanto.services.monthly import authorize, check_revision, json_values, scoped


def _rejection(error: rules.WishListRejectionError) -> RejectionError:
    return RejectionError(error.code, str(error), 422)


def _cost(value: str) -> Decimal:
    try:
        amount = money(value)
    except ValueError as error:
        raise RejectionError("invalid_wish_list", str(error), 422) from None
    if amount <= 0:
        raise RejectionError(
            "invalid_wish_list", "Enter a cost greater than zero.", 422
        )
    return amount


async def _groups(session, entity_id):
    return (
        (
            await session.execute(
                select(w.groups)
                .where(w.groups.c.entity_id == entity_id)
                .order_by(func.lower(w.groups.c.name), w.groups.c.id)
            )
        )
        .mappings()
        .all()
    )


async def _items(session, entity_id):
    return (
        (
            await session.execute(
                select(w.items)
                .where(w.items.c.entity_id == entity_id)
                .order_by(
                    w.items.c.position, w.items.c.promoted_at.desc(), w.items.c.id
                )
            )
        )
        .mappings()
        .all()
    )


async def _promoted_goals(session, entity_id, goal_ids) -> dict:
    """The saving goal behind each promoted item: name, account, target, saved."""
    if not goal_ids:
        return {}
    from accanto.services.savings import saving_facts

    goals, balances, _ = await saving_facts(session, entity_id)
    accounts = {
        row.id: (row.uuid, row.name)
        for row in await session.execute(
            select(s.accounts.c.id, s.accounts.c.uuid, s.accounts.c.name).where(
                s.accounts.c.entity_id == entity_id
            )
        )
    }
    views = {}
    for goal in goals:
        if goal["id"] not in goal_ids:
            continue
        account_uuid, account_name = accounts[goal["account_id"]]
        views[goal["id"]] = {
            "uuid": str(goal["uuid"]),
            "name": goal["name"],
            "saving_account_id": str(account_uuid),
            "saving_account_name": account_name,
            "target": None if goal["target"] is None else str(goal["target"]),
            "target_date": None
            if goal["target_date"] is None
            else goal["target_date"].isoformat(),
            "remaining_saved": str(balances[str(goal["uuid"])]),
            "active": goal["active"],
            "completed": goal["completed"],
        }
    return views


async def _reflections(session, entity_id) -> dict:
    """Every reflection of the Entity by item id, oldest first."""
    found: dict = {}
    for row in (
        await session.execute(
            select(w.reflections)
            .where(w.reflections.c.entity_id == entity_id)
            .order_by(w.reflections.c.created_at, w.reflections.c.id)
        )
    ).mappings():
        found.setdefault(row["wish_list_item_id"], []).append(
            {
                "uuid": str(row["uuid"]),
                "body": row["body"],
                "created_at": row["created_at"].isoformat(),
                "revision": row["revision"],
            }
        )
    return found


def _item_view(
    row, group_uuids, *, overall=None, group_rank=None, goal=None, reflections=None
) -> dict:
    return {
        "uuid": str(row["uuid"]),
        "name": row["name"],
        "cost": str(row["cost"]),
        "wish_list_group_id": group_uuids.get(row["wish_list_group_id"]),
        "note": row["note"],
        "overall_rank": overall,
        "group_rank": group_rank,
        "saving_goal": goal,
        "promoted_at": None
        if row["promoted_at"] is None
        else row["promoted_at"].isoformat(),
        "purchased_on": None
        if row["purchased_on"] is None
        else row["purchased_on"].isoformat(),
        "reflections": reflections or [],
        "revision": row["revision"],
    }


async def wish_list_view(session, entity_id) -> dict:
    groups = await _groups(session, entity_id)
    group_uuids = {g["id"]: str(g["uuid"]) for g in groups}
    rows = await _items(session, entity_id)
    open_rows = [r for r in rows if r["position"] is not None]
    promoted_rows = [
        r for r in rows if r["position"] is None and r["purchased_on"] is None
    ]
    purchased_rows = sorted(
        (r for r in rows if r["purchased_on"] is not None),
        key=lambda r: (r["purchased_on"], r["id"]),
        reverse=True,
    )
    ranks = rules.group_ranks(
        [r["id"] for r in open_rows], {r["id"]: r["wish_list_group_id"] for r in rows}
    )
    goals = await _promoted_goals(
        session,
        entity_id,
        {r["saving_goal_id"] for r in rows if r["saving_goal_id"] is not None},
    )
    reflections = await _reflections(session, entity_id) if purchased_rows else {}
    return {
        "groups": [
            {"uuid": str(g["uuid"]), "name": g["name"], "revision": g["revision"]}
            for g in groups
        ],
        "items": [
            _item_view(r, group_uuids, overall=n + 1, group_rank=ranks[r["id"]])
            for n, r in enumerate(open_rows)
        ],
        "promoted": [
            _item_view(r, group_uuids, goal=goals.get(r["saving_goal_id"]))
            for r in promoted_rows
        ],
        "purchased": [
            _item_view(
                r,
                group_uuids,
                goal=goals.get(r["saving_goal_id"]),
                reflections=reflections.get(r["id"]),
            )
            for r in purchased_rows
        ],
        "total": str(sum((r["cost"] for r in open_rows), Decimal("0.00"))),
    }


async def read_wish_list(session, token, entity_uuid) -> dict:
    async with read_snapshot(session):
        _, entity = await authorize(session, token, entity_uuid, lock=False)
        return json_values(await wish_list_view(session, entity["id"]))


async def _open_order(session, entity_id) -> list[int]:
    return list(
        await session.scalars(
            select(w.items.c.id)
            .where(w.items.c.entity_id == entity_id, w.items.c.position.is_not(None))
            .order_by(w.items.c.position)
        )
    )


async def _set_order(session, order: list[int]) -> None:
    """Write positions 1..n; the unique position check runs at commit."""
    for position, item_id in enumerate(order, start=1):
        await session.execute(
            update(w.items)
            .where(w.items.c.id == item_id, w.items.c.position != position)
            .values(position=position)
        )


async def _group_id(session, entity_id, group_uuid):
    if group_uuid is None:
        return None
    return (await scoped(session, w.groups, entity_id, group_uuid))["id"]


async def _unique_group_name(session, entity_id, name, own_id=None) -> None:
    clash = await session.scalar(
        select(w.groups.c.id).where(
            w.groups.c.entity_id == entity_id,
            func.lower(w.groups.c.name) == name.lower(),
            w.groups.c.id != (own_id or 0),
        )
    )
    if clash is not None:
        raise RejectionError(
            "wish_list_group_exists", "A group already has this name.", 409
        )


def _group_record(row) -> dict:
    return {"uuid": str(row["uuid"]), "name": row["name"], "revision": row["revision"]}


async def _item_record(session, entity_id, item_id) -> dict:
    """One item as its current wish list read shows it."""
    view = await wish_list_view(session, entity_id)
    row = (
        await session.execute(select(w.items.c.uuid).where(w.items.c.id == item_id))
    ).scalar_one()
    every = view["items"] + view["promoted"] + view["purchased"]
    return next(i for i in every if i["uuid"] == str(row))


def _open(row) -> None:
    if row["purchased_on"] is not None:
        raise RejectionError(
            "wish_list_item_purchased",
            "This item is marked purchased; undo that first to change it.",
            409,
        )
    if row["position"] is None:
        raise RejectionError(
            "wish_list_item_promoted",
            "This item is already a saving goal; change the goal in Savings.",
            409,
        )


async def write_group(session, entity, operation, payload, target, audit):
    """Create, rename or delete a group; the caller owns lock, retry and commit."""
    entity_id = entity["id"]
    if operation == "delete_wish_list_group":
        row = await scoped(session, w.groups, entity_id, target)
        check_revision(row, payload["expected_revision"])
        # Its items become Ungrouped and keep their ranks.
        await session.execute(
            update(w.items)
            .where(w.items.c.wish_list_group_id == row["id"])
            .values(wish_list_group_id=None)
        )
        await session.execute(delete(w.groups).where(w.groups.c.id == row["id"]))
        before = _group_record(row)
        after = {**before, "deleted": True}
        await audit(w.groups, row["uuid"], before, after)
        return after
    try:
        name = rules.clean_name(payload["name"], "group")
    except rules.WishListRejectionError as error:
        raise _rejection(error) from None
    if operation == "create_wish_list_group":
        await _unique_group_name(session, entity_id, name)
        row = (
            (
                await session.execute(
                    insert(w.groups)
                    .values(entity_id=entity_id, name=name)
                    .returning(w.groups)
                )
            )
            .mappings()
            .one()
        )
        after = _group_record(row)
        await audit(w.groups, row["uuid"], None, after)
        return after
    row = await scoped(session, w.groups, entity_id, target)
    check_revision(row, payload["expected_revision"])
    await _unique_group_name(session, entity_id, name, row["id"])
    updated = (
        (
            await session.execute(
                update(w.groups)
                .where(w.groups.c.id == row["id"])
                .values(name=name, revision=row["revision"] + 1)
                .returning(w.groups)
            )
        )
        .mappings()
        .one()
    )
    after = _group_record(updated)
    await audit(w.groups, row["uuid"], _group_record(row), after)
    return after


async def write_item(session, entity, operation, payload, target, audit):
    """Add, edit, remove, rank or promote an item; the caller owns lock and commit."""
    entity_id = entity["id"]
    if operation == "create_wish_list_item":
        try:
            name = rules.clean_name(payload["name"], "item")
            note = rules.clean_note(payload.get("note"))
        except rules.WishListRejectionError as error:
            raise _rejection(error) from None
        group_id = await _group_id(
            session, entity_id, payload.get("wish_list_group_id")
        )
        order = await _open_order(session, entity_id)
        row = (
            (
                await session.execute(
                    insert(w.items)
                    .values(
                        entity_id=entity_id,
                        name=name,
                        cost=_cost(payload["cost"]),
                        wish_list_group_id=group_id,
                        note=note,
                        position=len(order) + 1,
                    )
                    .returning(w.items)
                )
            )
            .mappings()
            .one()
        )
        after = await _item_record(session, entity_id, row["id"])
        await audit(w.items, row["uuid"], None, after)
        return after

    row = await scoped(session, w.items, entity_id, target)
    check_revision(row, payload["expected_revision"])
    if operation == "purchase_wish_list_item":
        return await _purchase(session, entity, row, payload, audit)
    _open(row)
    before = await _item_record(session, entity_id, row["id"])

    if operation == "edit_wish_list_item":
        try:
            name = rules.clean_name(payload["name"], "item")
            note = rules.clean_note(payload.get("note"))
        except rules.WishListRejectionError as error:
            raise _rejection(error) from None
        await session.execute(
            update(w.items)
            .where(w.items.c.id == row["id"])
            .values(
                name=name,
                cost=_cost(payload["cost"]),
                wish_list_group_id=await _group_id(
                    session, entity_id, payload.get("wish_list_group_id")
                ),
                note=note,
                revision=row["revision"] + 1,
            )
        )
    elif operation == "delete_wish_list_item":
        order = [i for i in await _open_order(session, entity_id) if i != row["id"]]
        await session.execute(delete(w.items).where(w.items.c.id == row["id"]))
        await _set_order(session, order)
        after = {**before, "deleted": True}
        await audit(w.items, row["uuid"], before, after)
        return after
    elif operation == "rank_wish_list_item":
        order = await _open_order(session, entity_id)
        try:
            if payload.get("group_rank") is not None:
                group_of = {
                    item_id: group_id
                    for item_id, group_id in await session.execute(
                        select(w.items.c.id, w.items.c.wish_list_group_id).where(
                            w.items.c.id.in_(order)
                        )
                    )
                }
                order = rules.move_in_group(
                    order, group_of, row["id"], payload["group_rank"]
                )
            else:
                order = rules.move_overall(order, row["id"], payload["overall_rank"])
        except rules.WishListRejectionError as error:
            raise _rejection(error) from None
        await _set_order(session, order)
        await session.execute(
            update(w.items)
            .where(w.items.c.id == row["id"])
            .values(revision=row["revision"] + 1)
        )
    elif operation == "promote_wish_list_item":
        from accanto.services.savings import write_savings

        account = await scoped(
            session, s.accounts, entity_id, payload["saving_account_id"]
        )
        await write_savings(
            session,
            entity,
            "create_saving_goal",
            {
                "name": payload["name"],
                "kind": "finite",
                "target": payload["target"],
                "target_date": payload.get("target_date"),
                "expected_account_revision": account["revision"],
            },
            account["uuid"],
            audit,
        )
        # The goal just inserted under this Entity lock is the account's newest.
        goal_id = await session.scalar(
            select(s.goals.c.id)
            .where(s.goals.c.account_id == account["id"])
            .order_by(s.goals.c.id.desc())
            .limit(1)
        )
        order = [i for i in await _open_order(session, entity_id) if i != row["id"]]
        await session.execute(
            update(w.items)
            .where(w.items.c.id == row["id"])
            .values(
                position=None,
                saving_goal_id=goal_id,
                promoted_at=datetime.now(UTC),
                revision=row["revision"] + 1,
            )
        )
        await _set_order(session, order)
    after = await _item_record(session, entity_id, row["id"])
    await audit(w.items, row["uuid"], before, after)
    return after


async def _purchase(session, entity, row, payload, audit):
    """Mark an open or promoted item purchased, change its date, or undo the mark.

    Undoing is refused while it has reflections; an undone open item rejoins the
    bottom of the Overall rank, an undone promoted item stays promoted.
    """
    entity_id = entity["id"]
    before = await _item_record(session, entity_id, row["id"])
    chosen = payload.get("purchased_on")
    order = await _open_order(session, entity_id)
    if chosen is None:
        if row["purchased_on"] is None:
            raise RejectionError(
                "wish_list_item_not_purchased",
                "This item is not marked purchased.",
                409,
            )
        has_reflection = await session.scalar(
            select(w.reflections.c.id)
            .where(w.reflections.c.wish_list_item_id == row["id"])
            .limit(1)
        )
        if has_reflection is not None:
            raise RejectionError(
                "wish_list_item_has_reflections",
                "Delete its reflections before undoing the purchase.",
                409,
            )
        values = {"purchased_on": None}
        if row["saving_goal_id"] is None:
            values["position"] = len(order) + 1
    else:
        today = entity_today(datetime.now(UTC), entity["time_zone"])
        try:
            day = rules.purchase_date(date.fromisoformat(chosen), today)
        except rules.WishListRejectionError as error:
            raise _rejection(error) from None
        values = {"purchased_on": day, "position": None}
    await session.execute(
        update(w.items)
        .where(w.items.c.id == row["id"])
        .values(**values, revision=row["revision"] + 1)
    )
    if row["position"] is not None and chosen is not None:
        await _set_order(session, [i for i in order if i != row["id"]])
    after = await _item_record(session, entity_id, row["id"])
    await audit(w.items, row["uuid"], before, after)
    return after


def _reflection_record(row) -> dict:
    return {
        "uuid": str(row["uuid"]),
        "body": row["body"],
        "created_at": row["created_at"].isoformat(),
        "revision": row["revision"],
    }


async def write_reflection(session, entity, operation, payload, target, audit):
    """Add, edit or delete a reflection; the caller owns lock, retry and commit."""
    entity_id = entity["id"]
    if operation != "delete_wish_list_reflection":
        try:
            body = rules.clean_reflection(payload["body"])
        except rules.WishListRejectionError as error:
            raise _rejection(error) from None
    if operation == "create_wish_list_reflection":
        item = await scoped(session, w.items, entity_id, target)
        if item["purchased_on"] is None:
            raise RejectionError(
                "wish_list_item_not_purchased",
                "Mark the item purchased before reflecting on it.",
                409,
            )
        row = (
            (
                await session.execute(
                    insert(w.reflections)
                    .values(
                        entity_id=entity_id, wish_list_item_id=item["id"], body=body
                    )
                    .returning(w.reflections)
                )
            )
            .mappings()
            .one()
        )
        after = {**_reflection_record(row), "wish_list_item_id": str(item["uuid"])}
        await audit(w.reflections, row["uuid"], None, after)
        return after
    row = await scoped(session, w.reflections, entity_id, target)
    check_revision(row, payload["expected_revision"])
    before = _reflection_record(row)
    if operation == "delete_wish_list_reflection":
        await session.execute(
            delete(w.reflections).where(w.reflections.c.id == row["id"])
        )
        after = {**before, "deleted": True}
        await audit(w.reflections, row["uuid"], before, after)
        return after
    updated = (
        (
            await session.execute(
                update(w.reflections)
                .where(w.reflections.c.id == row["id"])
                .values(body=body, revision=row["revision"] + 1)
                .returning(w.reflections)
            )
        )
        .mappings()
        .one()
    )
    after = _reflection_record(updated)
    await audit(w.reflections, row["uuid"], before, after)
    return after
