"""Run the flagship seed on a migrated demo database."""

import argparse
import asyncio

from opsdesk.core import db
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load


async def main() -> None:
    parser = argparse.ArgumentParser(prog="opsdesk.seed")
    parser.add_argument("--scenario", choices=["flagship"], default="flagship")
    parser.add_argument("--archive-rows", type=int, default=0, help="Add missing archive rows, e.g. 60000")
    args = parser.parse_args()
    if not 0 <= args.archive_rows <= 999_999:
        parser.error("--archive-rows must be between 0 and 999999")
    scenario = flagship(archive_rows=args.archive_rows)
    try:
        print(scenario.name, scenario.t0.isoformat(), await load(scenario, reset=True))
    finally:
        await db.dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
