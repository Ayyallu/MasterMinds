"""Check that the college tables hold everything the old tables hold (US-34).

Run from backend/ against the database in DATABASE_URL:
    python -m scripts.verify_college_migration          # check only
    python -m scripts.verify_college_migration --sync   # re-run the backfill, then check

Prints row counts and every mismatch (ids only, never names or emails) and
exits with status 1 if anything is missing, so it can gate a release.
"""
from __future__ import annotations

import argparse
import asyncio
import sys

from app.college_backfill import sync, verify
from app.db import engine


async def main(do_sync: bool) -> int:
    async with engine.begin() as conn:
        if do_sync:
            result = await conn.run_sync(sync)
            print(f"sync created={result.created} updated={result.updated} removed={result.removed}")
        counts, problems = await conn.run_sync(verify)
    await engine.dispose()
    for name, value in counts.items():
        print(f"{name:28} {value}")
    if problems:
        print(f"\n{len(problems)} problem(s):")
        for p in problems[:200]:
            print(f"  - {p}")
        return 1
    print("\nOK: every class group, enrolment, teacher assignment and exam target is in the college model.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sync", action="store_true", help="re-run the backfill before checking")
    sys.exit(asyncio.run(main(parser.parse_args().sync)))
