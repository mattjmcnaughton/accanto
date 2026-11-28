"""Operator-only: list the emails left on the landing page (TDD 25).

Run in a trusted terminal on the Box. Prints one JSON line per request, oldest
first. To let someone in, add their email to OIDC_ALLOWED_EMAILS and redeploy.
"""

import argparse
import asyncio
import json

from accanto.db import async_session, engine
from accanto.services.access_requests import list_requests


async def main():
    async with async_session() as session:
        rows = await list_requests(session)
    await engine.dispose()
    for email, created_at in rows:
        print(json.dumps({"email": email, "requested_at": created_at.isoformat()}))


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    asyncio.run(main())
