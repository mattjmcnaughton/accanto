"""Request access (TDD 25): anyone signed out may leave an email.

The answer never says whether the email was already listed or allowlisted, so
the form cannot be used to learn who uses Accanto. The email is never logged or
put on a span (Constitution §6); only the operator's CLI prints the list.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from accanto.models.access_requests import access_requests
from accanto.services.access import RejectionError


async def request_access(session, email, *, hourly_limit):
    async with session.begin():
        recent = await session.scalar(
            select(func.count()).where(
                access_requests.c.created_at > datetime.now(UTC) - timedelta(hours=1)
            )
        )
        if recent >= hourly_limit:
            raise RejectionError(
                "too_many_requests",
                "Too many requests right now. Try again later.",
                429,
            )
        await session.execute(
            insert(access_requests)
            .values(email=email)
            .on_conflict_do_nothing(index_elements=["email"])
        )


async def list_requests(session):
    rows = await session.execute(
        select(access_requests.c.email, access_requests.c.created_at).order_by(
            access_requests.c.id
        )
    )
    return rows.all()
