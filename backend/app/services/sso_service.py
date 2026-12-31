"""Which college accepts which Google or Microsoft accounts, and whose account
it is here (US-53). No account is ever created by signing in."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import sso
from app.config import get_settings
from app.models import (
    ExternalIdentity,
    Institution,
    InstitutionMembership,
    InstitutionSso,
    InstitutionStatus,
    RoleName,
    User,
    UserStatus,
)
from app.services import auth_service
from app.services.auth_service import AuthError, record_audit

NO_ACCOUNT = "No account for this email. Ask your college admin."
OTHER_ACCOUNT = (
    "This MasterMinds account is connected to a different {company} account. Ask your college admin to "
    "reset your password, which also removes that connection."
)
NEW_PASSWORD_FIRST = (
    "Your password was reset. Choose a new one first, with the link you were given or with "
    "\"Forgot password\". After that you can sign in with {company} again."
)
START_MINUTES, MFA_MINUTES = 10, 5
MAX_DOMAINS = 5
_DOMAIN = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
# Everybody can get an address there, and no organisation stands behind it.
PUBLIC_DOMAINS = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com",
                  "yahoo.com", "icloud.com"}


# Microsoft's directory for private accounts.
PRIVATE_ACCOUNTS = "9188040d-6c67-4c5b-b112-36a304b66dad"


# --- Tickets that the browser holds between two steps ---
def _sign(kind: str, minutes: int, data: dict) -> str:
    s = get_settings()
    # ``type`` keeps them apart from access tokens, which check theirs.
    return jwt.encode(
        {**data, "type": kind, "exp": datetime.now(timezone.utc) + timedelta(minutes=minutes)},
        s.jwt_secret, algorithm=s.jwt_algorithm,
    )


def _open(kind: str, ticket: str) -> dict:
    s = get_settings()
    try:
        data = jwt.decode(ticket, s.jwt_secret, algorithms=[s.jwt_algorithm])
    except jwt.PyJWTError:
        data = {}
    if data.get("type") != kind:
        raise AuthError("This took too long. Start signing in again.", 400)
    return data


def start(provider: str) -> dict:
    if provider not in sso.configured():
        raise AuthError("Signing in with this company is not available", 404)
    url, secret = sso.begin(provider)
    return {"url": url, "ticket": _sign("sso", START_MINUTES, {"provider": provider, **secret})}


async def finish(session: AsyncSession, *, code: str, state: str, ticket: str) -> tuple[User, str]:
    """The user of the account, and the company. The second factor of a Super
    Admin is still to be asked."""
    data = _open("sso", ticket)
    # The ticket never leaves the browser that began, so a link made by
    # somebody else cannot sign this browser in to their account.
    if data["state"] != state:
        raise AuthError("Start signing in again.", 400)
    company = sso.PROVIDERS[data["provider"]].name
    try:
        who = await sso.finish(data["provider"], code, nonce=data["nonce"], verifier=data["verifier"])
    except sso.SsoError as exc:
        sso.logger.warning("sign-in with %s failed: %s", data["provider"], exc)
        raise AuthError(f"Signing in with {company} did not work. Please try again.", 400)
    user = await _user_of(session, who, company)
    auth_service.check_active(user)
    if await auth_service.institution_access_blocked(session, user):
        raise AuthError(auth_service.COLLEGE_DISABLED, 403)
    if user.must_change_password:
        raise AuthError(NEW_PASSWORD_FIRST.format(company=company), 403)
    return user, data["provider"]


async def _user_of(session: AsyncSession, who: sso.Identity, company: str) -> User:
    domain = who.email.rpartition("@")[2]
    colleges = [
        row.institution_id for row in (await session.scalars(
            select(InstitutionSso).join(Institution, Institution.id == InstitutionSso.institution_id)
            .where(InstitutionSso.provider == who.provider, Institution.status == InstitutionStatus.active.value)
        )).all()
        if domain in row.domains
        and (who.organisation in row.domains if who.provider == "google" else who.organisation == row.tenant_id)
    ]
    if not colleges:
        raise AuthError(f"Signing in with this {company} account is not turned on. Ask your college admin.", 403)
    # Locked, so that two first sign-ins at once connect one account.
    user = await session.scalar(select(User).where(User.email == who.email).with_for_update())
    if user is None or not (user.is_super_admin or await _belongs(session, user.id, colleges)):
        raise AuthError(NO_ACCOUNT, 403)
    known = await session.scalar(select(ExternalIdentity).where(
        ExternalIdentity.user_id == user.id, ExternalIdentity.provider == who.provider))
    if known is None:
        # Whoever signed in first keeps it: an address that the college later
        # gives to somebody else does not open the old account.
        session.add(ExternalIdentity(user_id=user.id, provider=who.provider, subject=who.subject))
        await session.flush()
    elif known.subject != who.subject:
        raise AuthError(OTHER_ACCOUNT.format(company=company), 403)
    return user


async def _belongs(session: AsyncSession, user_id: int, colleges: list[int]) -> bool:
    if RoleName.central_academic_reviewer.value in await auth_service.get_user_roles(session, user_id):
        return True
    return await session.scalar(select(func.count()).select_from(InstitutionMembership).where(
        InstitutionMembership.user_id == user_id, InstitutionMembership.institution_id.in_(colleges),
        InstitutionMembership.status == UserStatus.active.value,
    )) > 0


def second_factor_ticket(user: User, provider: str) -> str:
    return _sign("sso-mfa", MFA_MINUTES, {"sub": str(user.id), "provider": provider})


async def second_factor(
    session: AsyncSession, ticket: str, *, totp_code: str | None, recovery_code: str | None
) -> tuple[User, str]:
    data = _open("sso-mfa", ticket)
    user = await session.get(User, int(data["sub"]))
    if user is None:
        raise AuthError(NO_ACCOUNT, 403)
    auth_service.check_active(user)
    await auth_service.check_second_factor(session, user, totp_code=totp_code, recovery_code=recovery_code)
    return user, data["provider"]


async def disconnect(session: AsyncSession, user_ids: list[int]) -> None:
    """An administrator reset the account: the next sign-in connects again."""
    if user_ids:
        await session.execute(delete(ExternalIdentity).where(ExternalIdentity.user_id.in_(user_ids))
                              .execution_options(synchronize_session=False))


# --- What the sign-in page offers ---
async def offered(session: AsyncSession, institution_id: int | None) -> list[str]:
    """With a college its own, else what any college uses."""
    stmt = select(InstitutionSso.provider).join(
        Institution, Institution.id == InstitutionSso.institution_id
    ).where(Institution.status == InstitutionStatus.active.value).distinct()
    if institution_id is not None:
        stmt = stmt.where(InstitutionSso.institution_id == institution_id)
    used = set((await session.scalars(stmt)).all())
    return [p for p in sso.configured() if p in used]


# --- A college's settings ---
async def settings_out(session: AsyncSession, institution_id: int) -> dict:
    rows = {r.provider: r for r in (await session.scalars(
        select(InstitutionSso).where(InstitutionSso.institution_id == institution_id))).all()}
    return {
        p: {"available": sso.credentials(p) is not None,
            "domains": list(rows[p].domains) if p in rows else [],
            "tenant_id": rows[p].tenant_id if p in rows else None}
        for p in sso.PROVIDERS
    }


def _clean_domains(domains: list[str]) -> list[str]:
    out = list(dict.fromkeys(d.strip().lower().lstrip("@") for d in domains if d.strip()))
    if len(out) > MAX_DOMAINS:
        raise AuthError(f"Enter up to {MAX_DOMAINS} domains", 422)
    for d in out:
        if not _DOMAIN.fullmatch(d):
            raise AuthError(f"\"{d[:80]}\" is not a domain. Enter it like abc.edu.in", 422)
        if d in PUBLIC_DOMAINS:
            raise AuthError(f"Enter your college's own domain. Everybody can have an address at {d}.", 422)
    return out


async def save_settings(
    session: AsyncSession, institution_id: int, actor_id: int, provider: str,
    domains: list[str], tenant_id: str | None,
) -> None:
    """No domains turns it off. The password keeps working either way."""
    domains = _clean_domains(domains)
    tenant = (tenant_id or "").strip().lower() or None if provider == "microsoft" else None
    if domains and provider not in sso.configured():
        raise AuthError("Signing in with this company is not set up on this server", 409)
    if domains and provider == "microsoft" and (
        not tenant or tenant == PRIVATE_ACCOUNTS or not sso._GUID.fullmatch(tenant)
    ):
        raise AuthError("Enter the directory (tenant) ID of your college's Microsoft account", 422)
    row = await session.scalar(select(InstitutionSso).where(
        InstitutionSso.institution_id == institution_id, InstitutionSso.provider == provider))
    before = {"domains": list(row.domains), "tenant_id": row.tenant_id} if row else {"domains": [], "tenant_id": None}
    after = {"domains": domains, "tenant_id": tenant if domains else None}
    if before == after:
        return
    if not domains:
        await session.delete(row)
    elif row is None:
        session.add(InstitutionSso(institution_id=institution_id, provider=provider, **after))
    else:
        row.domains, row.tenant_id = domains, tenant
    await record_audit(
        session, "sso.settings_changed", actor_user_id=actor_id, institution_id=institution_id,
        target=provider, detail={"previous": before, "new": after},
    )
