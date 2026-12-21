"""US-54: safety guard of the load-test seed script."""

from types import SimpleNamespace

import pytest

from scripts import seed_loadtest


def _settings(env: str, url: str):
    return lambda: SimpleNamespace(environment=env, database_url=url)


def test_seed_refuses_production(monkeypatch):
    monkeypatch.setattr(seed_loadtest, "get_settings", _settings("production", "postgresql+asyncpg://u@h/perf_db"))
    with pytest.raises(SystemExit, match="production"):
        seed_loadtest._check_target(allow_any_db=True)


def test_seed_refuses_database_without_perf_or_load(monkeypatch):
    monkeypatch.setattr(seed_loadtest, "get_settings", _settings("staging", "postgresql+asyncpg://u@h/masterminds"))
    with pytest.raises(SystemExit, match="perf"):
        seed_loadtest._check_target(allow_any_db=False)
    assert seed_loadtest._check_target(allow_any_db=True) == "masterminds"


def test_seed_accepts_perf_database(monkeypatch):
    monkeypatch.setattr(seed_loadtest, "get_settings", _settings("staging", "postgresql+asyncpg://u@h/masterminds_PERF"))
    assert seed_loadtest._check_target(allow_any_db=False) == "masterminds_PERF"
