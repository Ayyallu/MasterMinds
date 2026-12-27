"""B5: a refresh whose reply was lost can be sent again for a few seconds.

Nothing else may become possible: a second session, a longer life for a stolen
token, or a way back in after sign-out or a password change.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import AuditEvent, RefreshToken, User, UserStatus
from app.security import hash_token
from app.services import auth_service

PASSWORD = "Password123!"


@pytest_asyncio.fixture
async def first(client, factory) -> str:
    await factory.user(email="grace@example.com")
    r = await client.post("/auth/login", json={"email": "grace@example.com", "password": PASSWORD})
    return r.json()["refresh_token"]


async def _refresh(client, token):
    return await client.post("/auth/refresh", json={"refresh_token": token})


async def _ok(client, token) -> str:
    r = await _refresh(client, token)
    assert r.status_code == 200, r.text
    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200
    return r.json()["refresh_token"]


async def _count(sessionmaker, what, *where) -> int:
    async with sessionmaker() as s:
        return (await s.execute(select(func.count()).select_from(what).where(*where))).scalar_one()


async def _age(sessionmaker, token, seconds):
    async with sessionmaker() as s:
        await s.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(token))
            .values(used_at=datetime.now(timezone.utc) - timedelta(seconds=seconds))
        )
        await s.commit()


async def test_lost_reply_gets_the_same_token_again(client, first, sessionmaker):
    second = await _ok(client, first)
    assert await _ok(client, first) == second
    assert await _ok(client, first) == second
    assert await _count(sessionmaker, RefreshToken) == 2  # no extra session
    assert await _count(sessionmaker, AuditEvent, AuditEvent.event_type == "refresh_token.reissued") == 2
    third = await _ok(client, second)
    assert third not in (first, second)


async def test_too_late_ends_the_session(client, first, sessionmaker):
    second = await _ok(client, first)
    await _age(sessionmaker, first, 31)
    assert (await _refresh(client, first)).status_code == 401
    assert (await _refresh(client, second)).status_code == 401


async def test_old_token_is_a_replay_once_the_new_one_was_used(client, first):
    """The owner got the reply, so whoever shows the old token is not them."""
    second = await _ok(client, first)
    third = await _ok(client, second)
    assert (await _refresh(client, first)).status_code == 401
    assert (await _refresh(client, third)).status_code == 401


async def test_stolen_token_is_still_detected(client, first, sessionmaker):
    """A thief inside the grace time holds the owner's token, not their own:
    the second of the two to use it ends the session for both."""
    owner = await _ok(client, first)
    thief = await _ok(client, first)
    next_one = await _ok(client, thief)
    await _age(sessionmaker, owner, 31)
    assert (await _refresh(client, owner)).status_code == 401
    assert (await _refresh(client, next_one)).status_code == 401


async def test_not_after_sign_out(client, first):
    second = await _ok(client, first)
    await client.post("/auth/logout", json={"refresh_token": second})
    assert (await _refresh(client, first)).status_code == 401


async def test_not_after_password_change(client, first):
    r = await _refresh(client, first)
    changed = await client.post(
        "/auth/password/change",
        json={"current_password": PASSWORD, "new_password": "Another-pass-1"},
        headers={"Authorization": f"Bearer {r.json()['access_token']}"},
    )
    assert changed.status_code == 204
    assert (await _refresh(client, first)).status_code == 401


async def test_not_for_a_disabled_account(client, first, sessionmaker):
    await _ok(client, first)
    async with sessionmaker() as s:
        await s.execute(update(User).values(status=UserStatus.disabled.value))
        await s.commit()
    assert (await _refresh(client, first)).status_code == 403


async def test_can_be_turned_off(client, first, monkeypatch):
    monkeypatch.setattr(auth_service._settings, "refresh_grace_seconds", 0)
    second = await _ok(client, first)
    assert (await _refresh(client, first)).status_code == 401
    assert (await _refresh(client, second)).status_code == 401


async def test_new_token_needs_the_server_secret(client, first, monkeypatch):
    from app import security

    second = await _ok(client, first)
    assert security.next_refresh_token(first) == second
    monkeypatch.setattr(security.get_settings(), "jwt_secret", "another-synthetic-secret-0123456789")
    assert security.next_refresh_token(first) != second


@pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="needs a migrated PostgreSQL DB")
async def test_together_on_postgres_give_one_token():
    engine = create_async_engine(os.environ["PG_TEST_DATABASE_URL"], pool_size=10)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    email = f"grace-{uuid.uuid4().hex}@example.com"
    try:
        async with maker() as s:
            user = User(email=email, full_name="Grace Test", hashed_password="x", status="active")
            s.add(user)
            await s.flush()
            _, raw = await auth_service.issue_tokens(s, user)
            await s.commit()

        async def rotate():
            async with maker() as s:
                _, new = await auth_service.rotate_refresh(s, raw)
                await s.commit()
                return new

        assert len(set(await asyncio.gather(*(rotate() for _ in range(6))))) == 1
        async with maker() as s:
            n = select(func.count()).select_from(RefreshToken).where(RefreshToken.user_id == user.id)
            assert (await s.execute(n)).scalar_one() == 2
    finally:
        async with maker() as s:
            user = (await s.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if user:
                await s.delete(user)
                await s.commit()
        await engine.dispose()
