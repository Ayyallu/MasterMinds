"""Shared sliding-window rate limiter (US-07).

Counters live in the database (``rate_limit_hits``), so every API instance
sees the same counts and they survive restarts. Keys contain emails and IPs,
so only their SHA-256 hash is stored.

Each operation runs in its own short transaction and commits at once: a hit
is counted even if the request that caused it later fails or rolls back.
On PostgreSQL a per-key transaction advisory lock makes "check, then record"
atomic across instances, so concurrent requests cannot slip past the limit.
"""
from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import get_settings
from app.models import RateLimitHit

_settings = get_settings()
_sessionmaker: async_sessionmaker[AsyncSession] | None = None

#: Rows older than this are swept occasionally (longest window is 1 hour).
RETENTION = timedelta(days=1)
#: Chance that a recorded hit also sweeps expired rows for all keys.
SWEEP_PROBABILITY = 0.02


def use_sessionmaker(maker: async_sessionmaker[AsyncSession] | None) -> None:
    """Point the limiter at another database (tests)."""
    global _sessionmaker
    _sessionmaker = maker


def _maker() -> async_sessionmaker[AsyncSession]:
    if _sessionmaker is not None:
        return _sessionmaker
    from app.db import SessionLocal

    return SessionLocal


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _lock(session: AsyncSession, key_hash: str) -> None:
    if session.bind.dialect.name == "postgresql":
        # 64-bit lock id from the key hash; released at commit/rollback.
        lock_id = int(key_hash[:15], 16)
        await session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": lock_id})


async def _count(session: AsyncSession, key_hash: str, since: datetime) -> int:
    return await session.scalar(
        select(func.count())
        .select_from(RateLimitHit)
        .where(RateLimitHit.key_hash == key_hash, RateLimitHit.hit_at > since)
    ) or 0


async def _add(session: AsyncSession, key_hash: str, now: datetime) -> None:
    session.add(RateLimitHit(key_hash=key_hash, hit_at=now))
    if random.random() < SWEEP_PROBABILITY:
        await session.execute(delete(RateLimitHit).where(RateLimitHit.hit_at < now - RETENTION))


async def hits_in_window(key: str, window_seconds: int) -> int:
    async with _maker()() as session:
        return await _count(session, _hash(key), _now() - timedelta(seconds=window_seconds))


async def is_rate_limited(key: str) -> bool:
    """Login check: has this key used up its failed attempts?"""
    count = await hits_in_window(key, _settings.login_window_seconds)
    return count >= _settings.login_max_attempts


async def record_attempt(key: str) -> None:
    """Count one failed login."""
    key_hash = _hash(key)
    async with _maker()() as session:
        await _add(session, key_hash, _now())
        await session.commit()


async def is_limited(key: str, max_attempts: int, window_seconds: int) -> bool:
    """Atomically check and, when allowed, record one use (e.g. AI generation)."""
    key_hash = _hash(key)
    now = _now()
    async with _maker()() as session:
        await _lock(session, key_hash)
        if await _count(session, key_hash, now - timedelta(seconds=window_seconds)) >= max_attempts:
            await session.rollback()
            return True
        await _add(session, key_hash, now)
        await session.commit()
        return False


async def reserve_login_attempt(key: str) -> bool:
    """Login: True if the key is already limited; otherwise count this attempt."""
    return await is_limited(key, _settings.login_max_attempts, _settings.login_window_seconds)


async def reset(key: str) -> None:
    """Forget a key's hits (successful login)."""
    async with _maker()() as session:
        await session.execute(delete(RateLimitHit).where(RateLimitHit.key_hash == _hash(key)))
        await session.commit()


async def clear_all() -> None:
    async with _maker()() as session:
        await session.execute(delete(RateLimitHit))
        await session.commit()


async def enforce(key: str, max_attempts: int, window_seconds: int, message: str) -> None:
    """Raise 429 when the key is over its limit; otherwise count this use."""
    from fastapi import HTTPException

    if await is_limited(key, max_attempts, window_seconds):
        raise HTTPException(status_code=429, detail=message)
