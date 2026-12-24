"""Release step: bring the database up to date before the server starts.

The backend image runs `python -m app.migrate` first and starts the server only
when it succeeds. It does nothing unless RUN_MIGRATIONS=true, for hosts without
a separate release step (Render's free plan). Migrations stay in Alembic; the
API process itself never changes the schema.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import get_settings


async def _current() -> tuple[str, ...]:
    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(lambda c: MigrationContext.configure(c).get_current_heads())
    finally:
        await engine.dispose()


def main() -> None:
    if os.getenv("RUN_MIGRATIONS", "").strip().lower() != "true":
        return
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
    known = {revision.revision for revision in ScriptDirectory.from_config(config).walk_revisions()}
    current = asyncio.run(_current())
    if not set(current) <= known:
        # An older version was put back: its database is ahead, which must not stop it.
        print(f"migrate: database is at {', '.join(current)}, newer than this version; nothing to run", file=sys.stderr)
        return
    command.upgrade(config, "head")
    print("migrate: database is up to date", file=sys.stderr)


if __name__ == "__main__":
    main()
