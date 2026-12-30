from __future__ import annotations

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import main, rate_limit
from app.services import generation_queue, ops_alert_service, scheduler_service
from app.db import Base, get_session
from app.models import (
    Institution,
    InstitutionMembership,
    InstitutionStatus,
    Role,
    RoleName,
    User,
    UserRole,
    UserStatus,
)
from app.security import hash_password

ROLE_NAMES = [r.value for r in RoleName]


@pytest.fixture(autouse=True)
def _super_admin_mfa_optional(monkeypatch):
    """Most tests sign Super Admins in with a password only; the MFA gate has
    its own tests (test_mfa_required.py), which turn it back on."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "super_admin_mfa_required", False)


@pytest.fixture(autouse=True)
def _mock_ai_provider(monkeypatch):
    """Tests never call a real AI provider, whatever backend/.env says."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "ai_provider", "mock")


@pytest.fixture(autouse=True)
def _private_storage(tmp_path):
    """Uploads go to a per-test folder, never backend/var/uploads (US-43)."""
    from app.storage import LocalStorage, set_storage

    set_storage(LocalStorage(str(tmp_path / "storage")))
    yield
    set_storage(None)


@pytest.fixture(autouse=True)
def _no_real_email():
    """Tests never send real email, whatever backend/.env says.
    test_account_emails.py swaps in a capturing provider."""
    from app.email import set_email_provider
    from app.email.providers import ConsoleProvider

    set_email_provider(ConsoleProvider())
    yield
    set_email_provider(None)


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Seed roles.
    sm = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
    async with sm() as s:
        for name in ROLE_NAMES:
            s.add(Role(name=name))
        await s.commit()
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def sessionmaker(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class _Client(httpx.AsyncClient):
    """Does queued AI requests (US-119) right after they are asked for, and
    answers with the finished job, unless a test turns ``queue_runs`` off."""

    queue_runs = True
    maker = None

    async def post(self, url, **kwargs):
        r = await super().post(url, **kwargs)
        if self.queue_runs and r.status_code == 202 and str(url).endswith("/ai/generate"):
            await generation_queue.drain(self.maker)
            base = str(url).removesuffix("/generate")
            job = await self.get(f"{base}/jobs/{r.json()['id']}", headers=kwargs.get("headers"))
            r._content = job.content
        return r


@pytest_asyncio.fixture
async def client(sessionmaker):
    async def _override_get_session():
        async with sessionmaker() as s:
            yield s

    main.app.dependency_overrides[get_session] = _override_get_session
    rate_limit.use_sessionmaker(sessionmaker)
    scheduler_service.use_sessionmaker(sessionmaker)
    ops_alert_service.use_sessionmaker(sessionmaker)
    transport = httpx.ASGITransport(app=main.app)
    async with _Client(transport=transport, base_url="http://test") as c:
        c.maker = sessionmaker
        yield c
    main.app.dependency_overrides.clear()
    rate_limit.use_sessionmaker(None)
    scheduler_service.use_sessionmaker(None)
    ops_alert_service.use_sessionmaker(None)


# --- Factory helpers ---
@pytest_asyncio.fixture
async def factory(sessionmaker):
    async def _make_institution(code: str, name: str | None = None) -> Institution:
        async with sessionmaker() as s:
            inst = Institution(
                name=name or code,
                code=code,
                status=InstitutionStatus.active.value,
                chat_allowed=True,  # off for real colleges (test_chat_switch)
            )
            s.add(inst)
            await s.commit()
            await s.refresh(inst)
            return inst

    async def _make_user(
        *,
        email: str | None = None,
        password: str = "Password123!",
        full_name: str = "Test User",
        status: str = UserStatus.active.value,
        is_super_admin: bool = False,
        role: RoleName | None = None,
        institution: Institution | None = None,
        register_number: str | None = None,
    ) -> User:
        async with sessionmaker() as s:
            user = User(
                email=email.lower() if email else None,
                full_name=full_name,
                hashed_password=hash_password(password),
                status=status,
                is_super_admin=is_super_admin,
            )
            s.add(user)
            await s.commit()
            await s.refresh(user)

            if role is not None:
                role_row = (
                    await s.execute(
                        __import__("sqlalchemy").select(Role).where(
                            Role.name == role.value
                        )
                    )
                ).scalar_one()
                s.add(
                    UserRole(
                        user_id=user.id,
                        role_id=role_row.id,
                        institution_id=institution.id if institution else None,
                    )
                )
            if institution is not None:
                s.add(
                    InstitutionMembership(
                        user_id=user.id,
                        institution_id=institution.id,
                        register_number=register_number,
                        status=UserStatus.active.value,
                    )
                )
            await s.commit()
            await s.refresh(user)
            return user

    return type(
        "Factory",
        (),
        {"institution": staticmethod(_make_institution), "user": staticmethod(_make_user)},
    )
