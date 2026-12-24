"""The migration step that the backend image runs before the server starts."""
import pytest

from app import migrate


@pytest.fixture
def upgrades(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(migrate.command, "upgrade", lambda config, target: calls.append(target))
    monkeypatch.setenv("RUN_MIGRATIONS", "true")
    return calls


def _database_at(monkeypatch, *revisions: str) -> None:
    async def current() -> tuple[str, ...]:
        return revisions

    monkeypatch.setattr(migrate, "_current", current)


@pytest.mark.parametrize("value", [None, "", "false", "0"])
def test_does_nothing_unless_turned_on(monkeypatch, upgrades, value) -> None:
    monkeypatch.delenv("RUN_MIGRATIONS")
    if value is not None:
        monkeypatch.setenv("RUN_MIGRATIONS", value)

    async def never() -> tuple[str, ...]:
        raise AssertionError("the database must not be opened")

    monkeypatch.setattr(migrate, "_current", never)
    migrate.main()
    assert upgrades == []


@pytest.mark.parametrize("revisions", [(), ("0038_chat_threads",)])
def test_upgrades_an_empty_or_older_database(monkeypatch, upgrades, revisions) -> None:
    _database_at(monkeypatch, *revisions)
    migrate.main()
    assert upgrades == ["head"]


def test_a_newer_database_does_not_stop_an_older_version(monkeypatch, upgrades) -> None:
    _database_at(monkeypatch, "9999_from_a_later_release")
    migrate.main()
    assert upgrades == []


def test_a_failed_migration_stops_the_start(monkeypatch, upgrades) -> None:
    _database_at(monkeypatch, "0038_chat_threads")

    def fail(config, target) -> None:
        raise RuntimeError("migration failed")

    monkeypatch.setattr(migrate.command, "upgrade", fail)
    with pytest.raises(RuntimeError):
        migrate.main()
