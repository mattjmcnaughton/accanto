"""Agent skills per Entity (TDD 26): named instructions Vicino loads when relevant.

Any caller with Entity access reads and changes them: a browser session or API
key directly over REST, and agents (Vicino, MCP clients) through the catalog
tools save_skill and delete_skill, which always draft a Pending change the owner
applies (Read only refuses them). A skill is text the model treats like
AGENT.md, fenced in its block: it can shape how an agent works, never what the
Agent mode lets it do.
"""

import re

from sqlalchemy import delete, func, insert, select, update

from accanto.db import read_snapshot
from accanto.models import agent as a
from accanto.services.access import RejectionError
from accanto.services.monthly import authorize, check_revision, scoped

NAME = re.compile(r"\s+")


def skill_view(row) -> dict:
    return {
        "id": str(row["uuid"]),
        "name": row["name"],
        "description": row["description"],
        "instructions": row["instructions"],
        "enabled": row["enabled"],
        "revision": row["revision"],
    }


async def enabled_skills(session, entity_id) -> list[dict]:
    """Names and descriptions for the agent context, in the caller transaction."""
    rows = await session.execute(
        select(a.skills.c.name, a.skills.c.description)
        .where(a.skills.c.entity_id == entity_id, a.skills.c.enabled)
        .order_by(func.lower(a.skills.c.name))
    )
    return [dict(row) for row in rows.mappings()]


async def read_skills(session, actor, entity_uuid, *, enabled_only=False) -> list[dict]:
    async with read_snapshot(session):
        _, entity = await authorize(session, actor, entity_uuid, lock=False)
        query = select(a.skills).where(a.skills.c.entity_id == entity["id"])
        if enabled_only:
            query = query.where(a.skills.c.enabled)
        rows = await session.execute(query.order_by(func.lower(a.skills.c.name)))
        return [skill_view(row) for row in rows.mappings()]


async def read_skill(session, actor, entity_uuid, name: str) -> dict:
    """One enabled skill by name, ignoring case: what load_skill returns."""
    async with read_snapshot(session):
        _, entity = await authorize(session, actor, entity_uuid, lock=False)
        row = (
            (
                await session.execute(
                    select(a.skills).where(
                        a.skills.c.entity_id == entity["id"],
                        a.skills.c.enabled,
                        func.lower(a.skills.c.name) == clean(name).lower(),
                    )
                )
            )
            .mappings()
            .first()
        )
    if row is None:
        raise RejectionError("skill_not_found", "No enabled skill has that name.", 404)
    return skill_view(row)


def clean(name: str) -> str:
    return NAME.sub(" ", name).strip()


async def write_agent_skill(session, entity, operation, payload, target, audit):
    """Dispatched by monthly.write() under the Entity lock; audited like edits."""
    row = None
    if operation != "create_agent_skill":
        row = await scoped(session, a.skills, entity["id"], target)
        check_revision(row, payload["expected_revision"])
    if operation == "delete_agent_skill":
        assert row is not None
        await session.execute(delete(a.skills).where(a.skills.c.id == row["id"]))
        await audit(a.skills, row["uuid"], dict(row), None)
        return {"id": str(row["uuid"]), "deleted": True}
    # An agent's edit may leave fields out (None); they keep their current values.
    current = row or {}
    name = clean(payload.get("name") or current.get("name", ""))
    if not name:
        raise RejectionError("invalid_skill", "Give the skill a name.", 422)
    taken = await session.scalar(
        select(a.skills.c.id).where(
            a.skills.c.entity_id == entity["id"],
            func.lower(a.skills.c.name) == name.lower(),
            a.skills.c.id != (row["id"] if row else -1),
        )
    )
    if taken:
        raise RejectionError(
            "skill_exists", "A skill with this name already exists.", 409
        )
    values = {
        "name": name,
        **{
            field: current[field] if payload.get(field) is None else payload[field]
            for field in ("description", "instructions", "enabled")
        },
    }
    if row is None:
        statement = (
            insert(a.skills)
            .values(entity_id=entity["id"], **values)
            .returning(a.skills)
        )
    else:
        statement = (
            update(a.skills)
            .where(a.skills.c.id == row["id"])
            .values(**values, revision=row["revision"] + 1)
            .returning(a.skills)
        )
    record = (await session.execute(statement)).mappings().one()
    await audit(a.skills, record["uuid"], dict(row) if row else None, dict(record))
    return skill_view(record)
