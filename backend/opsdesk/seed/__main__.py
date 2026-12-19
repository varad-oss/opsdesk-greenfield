"""Run the flagship seed on a migrated demo database."""

import argparse
import asyncio

from opsdesk.core import db
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load


async def main() -> None:
    parser = argparse.ArgumentParser(prog="opsdesk.seed")
    parser.add_argument("--scenario", choices=["flagship"], default="flagship")
    parser.add_argument("--archive-rows", type=int, default=0)
    args = parser.parse_args()
    if args.archive_rows < 0:
        parser.error("--archive-rows cannot be negative")
    if args.archive_rows:
        print("Archive volume requested. The cases seed currently loads live tickets only.")
    scenario = flagship(archive_rows=args.archive_rows)
    try:
        print(scenario.name, scenario.t0.isoformat(), await load(scenario))
    finally:
        await db.dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
