"""Money system (TDD 27): the owner's notes on how their money works, versioned.

Each save appends the next numbered version; nothing is ever edited or deleted.
Not a financial record and not agent instructions: agents read it as data.
"""

from sqlalchemy import func, insert, select

from accanto.db import read_snapshot
from accanto.models import money_system as ms
from accanto.models import monthly as m
from accanto.models import routines as r
from accanto.services.access import RejectionError
from accanto.services.monthly import authorize, json_values

LISTED = 100


def _summary(row) -> dict:
    return {
        "number": row["number"],
        "note": row["note"],
        "saved_at": row["created_at"],
        "saved_by": row["email"],
        "interface": row["created_interface"],
    }


def _rows():
    return select(ms.versions, m.users.c.email).join(
        m.users, m.users.c.id == ms.versions.c.created_by
    )


async def _full(session, row) -> dict:
    routines = (
        await session.execute(
            select(r.routines.c.uuid, r.routines.c.name, r.routines.c.active)
            .join(
                ms.version_routines,
                ms.version_routines.c.routine_id == r.routines.c.id,
            )
            .where(ms.version_routines.c.version_id == row["id"])
            .order_by(r.routines.c.name, r.routines.c.id)
        )
    ).mappings()
    return {
        **_summary(row),
        "body": row["body"],
        "routines": [dict(x) for x in routines],
    }


async def read_system(session, token, entity_uuid) -> dict:
    """The latest version in full, and up to 100 summaries, newest first."""
    async with read_snapshot(session):
        _, entity = await authorize(session, token, entity_uuid, lock=False)
        rows = (
            (
                await session.execute(
                    _rows()
                    .where(ms.versions.c.entity_id == entity["id"])
                    .order_by(ms.versions.c.number.desc())
                    .limit(LISTED)
                )
            )
            .mappings()
            .all()
        )
        count = rows[0]["number"] if rows else 0
        latest = await _full(session, rows[0]) if rows else None
        return json_values(
            {
                "latest": latest,
                "versions": [_summary(x) for x in rows],
                "count": count,
            }
        )


async def read_version(session, token, entity_uuid, number: int) -> dict:
    async with read_snapshot(session):
        _, entity = await authorize(session, token, entity_uuid, lock=False)
        row = (
            (
                await session.execute(
                    _rows().where(
                        ms.versions.c.entity_id == entity["id"],
                        ms.versions.c.number == number,
                    )
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise RejectionError(
                "record_not_found", "This version is unavailable.", 404
            )
        return json_values(await _full(session, row))


async def write_version(session, entity, actor, payload, audit):
    """Append the next version; the caller owns the Entity lock, retry and commit."""
    latest = await session.scalar(
        select(func.max(ms.versions.c.number)).where(
            ms.versions.c.entity_id == entity["id"]
        )
    )
    latest = latest or 0
    if payload["expected_number"] != latest:
        raise RejectionError(
            "stale_revision",
            f"Version {latest} was saved since; reload it and reconcile your changes.",
        )
    if not payload["body"].strip():
        raise RejectionError("invalid_money_system", "Write something first.", 422)
    wanted = {str(x) for x in payload["routine_ids"]}
    routines = (
        (
            await session.execute(
                select(r.routines.c.id, r.routines.c.uuid).where(
                    r.routines.c.entity_id == entity["id"],
                    r.routines.c.uuid.in_(wanted),
                )
            )
        )
        .mappings()
        .all()
    )
    if len(routines) != len(wanted):
        raise RejectionError(
            "record_not_found", "A linked Routine is unavailable.", 404
        )
    row = (
        (
            await session.execute(
                insert(ms.versions)
                .values(
                    entity_id=entity["id"],
                    number=latest + 1,
                    body=payload["body"],
                    note=payload["note"],
                    created_by=actor.user_id,
                    created_interface=actor.interface,
                )
                .returning(ms.versions)
            )
        )
        .mappings()
        .one()
    )
    if routines:
        await session.execute(
            insert(ms.version_routines),
            [
                {
                    "version_id": row["id"],
                    "routine_id": x["id"],
                    "entity_id": entity["id"],
                }
                for x in routines
            ],
        )
    email = await session.scalar(
        select(m.users.c.email).where(m.users.c.id == actor.user_id)
    )
    after = json_values(await _full(session, {**row, "email": email}))
    await audit(ms.versions, row["uuid"], None, after)
    return after
