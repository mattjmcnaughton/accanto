"""Operator commands for provisioned OpenRouter keys (TDD 24). Run on the Box:

    python -m accanto.agent_keys provision a@example.test
    python -m accanto.agent_keys provision a@example.test --limit-usd 1 --reset none
    python -m accanto.agent_keys revoke a@example.test

provision creates a key in OpenRouter with OPENROUTER_MANAGEMENT_KEY, limited to
that many USD per reset period (by default $10 a month; --reset none for a
one-off amount), and gives it to the User who signed in with that email. The key
itself is stored encrypted and never printed. revoke deletes it in OpenRouter and
here; the User then cannot use Vicino until they get or add another.
"""

import argparse
import asyncio
import json
import sys
from decimal import Decimal

from accanto.config import settings
from accanto.db import async_session, engine
from accanto.services import agent_keys
from accanto.services.access import RejectionError


async def run(args) -> int:
    try:
        async with async_session() as session:
            if args.command == "provision":
                result = await agent_keys.provision(
                    session,
                    args.email,
                    args.limit_usd,
                    None if args.reset == "none" else args.reset,
                    settings,
                )
            else:
                result = await agent_keys.revoke(session, args.email, settings)
    except RejectionError as error:
        print(json.dumps({"error": error.code, "message": error.message}))
        return 1
    finally:
        await engine.dispose()
    print(json.dumps(result))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    provision = commands.add_parser("provision", help="Create and assign a key")
    provision.add_argument("email")
    provision.add_argument(
        "--limit-usd", type=Decimal, default=agent_keys.DEFAULT_LIMIT_USD
    )
    provision.add_argument(
        "--reset",
        choices=["daily", "weekly", "monthly", "none"],
        default=agent_keys.DEFAULT_RESET,
    )
    revoke = commands.add_parser("revoke", help="Delete a provisioned key")
    revoke.add_argument("email")
    sys.exit(asyncio.run(run(parser.parse_args())))


if __name__ == "__main__":
    main()
