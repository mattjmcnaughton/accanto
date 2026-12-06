"""Setup progress for Home's checklist: which first steps an Entity has taken."""

from sqlalchemy import exists, func, select

from accanto.db import read_snapshot
from accanto.models import agent as agent_models
from accanto.models import debts as debt_models
from accanto.models import destinations as destination_models
from accanto.models import inbox as inbox_models
from accanto.models import monthly as m
from accanto.models import savings as saving_models
from accanto.services.monthly import authorize


def _any(table, entity_id, *where):
    return exists().where(table.c.entity_id == entity_id, *where)


async def read_setup(session, token, entity_uuid):
    """One query: a source connected, balances added, a Plan, the inbox, the assistant.

    ``inbox_sorted`` is whether any import was ever recorded or skipped (a conflict is a
    recorded one whose source later changed); the sync's own ``removed`` does not count.

    Booleans and a count only; never a name or an amount.
    """
    async with read_snapshot(session):
        _, entity = await authorize(session, token, entity_uuid, lock=False)
        e = entity["id"]
        sources = inbox_models.sources
        staged = inbox_models.staged
        row = (
            await session.execute(
                select(
                    _any(sources, e, sources.c.disconnected_at.is_(None)).label(
                        "transactions_connected"
                    ),
                    (
                        _any(saving_models.accounts, e)
                        | _any(destination_models.investments, e)
                        | _any(debt_models.debts, e)
                    ).label("balances_added"),
                    _any(m.plans, e).label("plan_created"),
                    select(func.count())
                    .select_from(staged)
                    .where(staged.c.entity_id == e, staged.c.status == "waiting")
                    .scalar_subquery()
                    .label("inbox_waiting"),
                    # Someone sorted an import before: the inbox step is learned, and
                    # transactions waiting later are routine work, not setup.
                    _any(
                        staged,
                        e,
                        staged.c.status.in_(("recorded", "skipped", "conflict")),
                    ).label("inbox_sorted"),
                    _any(
                        agent_models.settings, e, agent_models.settings.c.enabled
                    ).label("assistant_enabled"),
                )
            )
        ).one()
        return dict(row._mapping)
