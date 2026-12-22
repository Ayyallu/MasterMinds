"""US-07: login and AI limits are counted in one shared, persistent store."""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import rate_limit
from app.config import get_settings
from app.models import RateLimitHit


async def test_limit_survives_restart(sessionmaker):
    """Hits from 10 minutes ago still count after the process "restarts"."""
    rate_limit.use_sessionmaker(sessionmaker)
    key = "ai:42"
    ten_min_ago = datetime.now(timezone.utc) - timedelta(minutes=10)
    async with sessionmaker() as s:
        for _ in range(10):
            s.add(RateLimitHit(key_hash=rate_limit._hash(key), hit_at=ten_min_ago))
        await s.commit()
    # Nothing is held in process memory: a fresh limiter reads the same rows.
    rate_limit.use_sessionmaker(None)
    rate_limit.use_sessionmaker(sessionmaker)
    assert await rate_limit.is_limited(key, 10, 3600) is True
    # Once the window has passed, the old hits no longer count.
    assert await rate_limit.is_limited(key, 10, 300) is False
    rate_limit.use_sessionmaker(None)


async def test_keys_are_stored_hashed(client, factory, sessionmaker):
    await factory.user(email="private.person@example.com")
    r = await client.post("/auth/login", json={"email": "private.person@example.com", "password": "wrong-pass"})
    assert r.status_code == 401
    async with sessionmaker() as s:
        rows = (await s.execute(select(RateLimitHit.key_hash))).scalars().all()
    # One per-account counter and one per-IP ceiling counter, both hashed.
    assert len(rows) == 2 and all(len(r) == 64 for r in rows)
    assert not any("private" in r or "example" in r for r in rows)


async def test_successful_login_clears_failures(client, factory, sessionmaker):
    await factory.user(email="mostly.right@example.com")
    for _ in range(get_settings().login_max_attempts - 1):
        await client.post("/auth/login", json={"email": "mostly.right@example.com", "password": "nope-nope"})
    ok = await client.post("/auth/login", json={"email": "mostly.right@example.com", "password": "Password123!"})
    assert ok.status_code == 200
    # The account's failures are cleared; only the per-IP ceiling keeps counting.
    async with sessionmaker() as s:
        left = (await s.execute(select(RateLimitHit.key_hash))).scalars().all()
    assert len(set(left)) == 1 and len(left) == get_settings().login_max_attempts


# --- Real PostgreSQL: two instances and concurrent requests -----------------
PG_URL = os.getenv("PG_TEST_DATABASE_URL")
pg_only = pytest.mark.skipif(not PG_URL, reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")


@pytest.fixture
async def two_instances():
    """Two independent engines = two API instances sharing one database."""
    engines = [create_async_engine(PG_URL, pool_size=10) for _ in range(2)]
    makers = [async_sessionmaker(e, class_=AsyncSession, expire_on_commit=False) for e in engines]
    yield makers
    rate_limit.use_sessionmaker(None)
    for e in engines:
        await e.dispose()


@pg_only
async def test_login_limit_shared_across_instances(two_instances):
    a, b = two_instances
    key = f"attacker@example.com|203.0.113.{uuid.uuid4().int % 250}-{uuid.uuid4().hex}"
    assert get_settings().login_max_attempts == 5
    try:
        for maker in (a, b):  # 3 failures on each instance
            rate_limit.use_sessionmaker(maker)
            for _ in range(3):
                await rate_limit.record_attempt(key)
        for maker in (a, b):  # whichever instance gets the next one refuses it
            rate_limit.use_sessionmaker(maker)
            assert await rate_limit.is_rate_limited(key) is True
    finally:
        await rate_limit.reset(key)


@pg_only
async def test_concurrent_requests_cannot_exceed_limit(two_instances):
    a, b = two_instances
    key = f"ai:race-{uuid.uuid4().hex}"
    makers = [a, b] * 15  # 30 simultaneous requests split over two instances

    async def attempt(maker):
        rate_limit.use_sessionmaker(maker)
        return await rate_limit.is_limited(key, 10, 3600)

    try:
        results = await asyncio.gather(*(attempt(m) for m in makers))
        assert results.count(False) == 10  # exactly the limit got through
    finally:
        rate_limit.use_sessionmaker(a)
        await rate_limit.reset(key)


@pg_only
async def test_parallel_login_guesses_cannot_exceed_limit(two_instances):
    a, b = two_instances
    key = f"burst@example.com|198.51.100.{uuid.uuid4().hex}"
    limit = get_settings().login_max_attempts

    async def guess(maker):
        rate_limit.use_sessionmaker(maker)
        return await rate_limit.reserve_login_attempt(key)

    try:
        results = await asyncio.gather(*(guess(m) for m in [a, b] * 10))
        assert results.count(False) == limit  # only 5 password checks happen
    finally:
        rate_limit.use_sessionmaker(a)
        await rate_limit.reset(key)
