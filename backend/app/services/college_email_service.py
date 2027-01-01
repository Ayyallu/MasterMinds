"""US-138: a College Admin sets up the college's own mail server.

Which server an email goes through:

* An email about the college (exams, results, invitations): the college's own
  server when it is in use, else the server's (``EMAIL_PROVIDER``).
* An email that opens an account (``for_account``): the college's own server
  only when the account belongs to that college and nothing else. The college
  can read what passes through its server, so a link for an account that also
  opens another college, or the platform, must never go that way.

A server that fails is never replaced silently by another one: callers show
the link instead, and the page tells the College Admin what is wrong.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import ai_key_crypto
from app.config import get_settings
from app.email.providers import CollegeSmtpProvider, ConsoleProvider, EmailError, EmailMessage, EmailProvider
from app.email.service import get_email_provider, send_email
from app.email import templates as email_templates
from app.models import Institution, InstitutionEmail, InstitutionMembership, Role, RoleName, User, UserRole
from app.services.auth_service import AuthError, record_audit

log = logging.getLogger("app.email")

PORTS = (587, 465, 2525)
SECRET = "email-smtp"  # what the encrypted password is bound to, next to the college
GIVE_UP_AFTER = 3      # failures in a row
PLATFORM_ROLES = (RoleName.super_admin.value, RoleName.central_academic_reviewer.value)

HOST_MSG = "Enter the name of the mail server, for example smtp.gmail.com"
PASSWORD_MSG = "Enter the password of the mail account"
AGAIN_MSG = "Enter the password again, because the mail server or user name changed"
STORE_MSG = "Saving mail passwords is not set up on this server. Ask the Super Admin."
NOT_SAVED_MSG = "Save the mail settings first"
OWN_EMAIL_MSG = "Your account has no email address to send a test to"
_HOST = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")

PROBLEMS = {
    "login": "The mail server refused the user name or password. Some providers, such as Gmail, need an app password.",
    "connect": "The mail server could not be reached. Check its name and port. If they are right, this server may "
               "not be allowed to send email directly; ask the Super Admin.",
    "address": "The mail server could not be reached. Its name must lead to a public address.",
    "tls": "The mail server does not offer a secure connection on this port, or its certificate is not valid.",
    "sender": "The mail server does not let this account send from this email address.",
    "recipient": "The mail server refused the address of the receiver.",
    "password": "The saved password cannot be read any more. Enter it again.",
    "other": "The mail server refused the email.",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def build(row: InstitutionEmail) -> EmailProvider:
    return CollegeSmtpProvider(
        host=row.host, port=row.port, username=row.username,
        password=ai_key_crypto.decrypt(row.encrypted_password, row.institution_id, SECRET),
        sender_name=row.sender_name, sender_email=row.sender_email, timeout=get_settings().email_timeout_seconds,
    )


# --- Which server -------------------------------------------------------------


async def _own(session: AsyncSession, institution_id: int) -> EmailProvider | None:
    row = await session.get(InstitutionEmail, institution_id)
    if row is None or not row.in_use:
        return None
    try:
        return build(row)
    except ai_key_crypto.KeyStoreError:
        log.warning("college %s: the saved mail password cannot be read", institution_id)
        return ConsoleProvider()


async def for_college(session: AsyncSession, institution_id: int | None) -> EmailProvider:
    own = None if institution_id is None else await _own(session, institution_id)
    return own or get_email_provider()


async def only_here(session: AsyncSession, institution_id: int, user_ids: list[int]) -> set[int]:
    """Those whose account opens this college and nothing else."""
    found: set[int] = set()
    for i in range(0, len(user_ids), 1000):
        part = user_ids[i:i + 1000]
        here = set(await session.scalars(
            select(User.id).join(InstitutionMembership, InstitutionMembership.user_id == User.id)
            .where(User.id.in_(part), User.is_super_admin.is_(False),
                   InstitutionMembership.institution_id == institution_id)))
        elsewhere = set(await session.scalars(select(InstitutionMembership.user_id).where(
            InstitutionMembership.user_id.in_(part), InstitutionMembership.institution_id != institution_id)))
        more = set(await session.scalars(
            select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
            .where(UserRole.user_id.in_(part),
                   (UserRole.institution_id != institution_id) | Role.name.in_(PLATFORM_ROLES))))
        found |= here - elsewhere - more
    return found


async def for_account(session: AsyncSession, user_id: int) -> EmailProvider:
    """For an email that lets its reader into the account."""
    colleges = (await session.scalars(
        select(InstitutionMembership.institution_id).where(InstitutionMembership.user_id == user_id).limit(2)
    )).all()
    if len(colleges) == 1 and await only_here(session, colleges[0], [user_id]):
        return await for_college(session, colleges[0])
    return get_email_provider()


async def reachable(session: AsyncSession, institution_id: int, user_ids: list[int]) -> set[int]:
    """Those to whom a link to their account can be emailed."""
    everybody = set(user_ids) if get_email_provider().delivers else set()
    own = await _own(session, institution_id)
    if own is None or own.delivers == bool(everybody):
        return everybody
    mine = await only_here(session, institution_id, user_ids)
    return everybody | mine if own.delivers else everybody - mine


async def ready(session: AsyncSession, institution_id: int) -> bool:
    return get_email_provider().delivers or (await for_college(session, institution_id)).delivers


# --- Sending ------------------------------------------------------------------


async def send_all(messages: list[EmailMessage], *, kind: str, provider: EmailProvider) -> int:
    """Returns how many were sent; stops when the server keeps failing."""
    sent = failed = 0
    for message in messages:
        if await send_email(message, kind=kind, provider=provider):
            sent, failed = sent + 1, 0
        else:
            failed += 1
            if failed >= GIVE_UP_AFTER:
                break
    return sent


async def send_to_account(
    maker: async_sessionmaker[AsyncSession], email: str, message: EmailMessage, *, kind: str
) -> None:
    """After the response, so that it takes as long for an unknown address."""
    async with maker() as session:
        user_id = await session.scalar(select(User.id).where(User.email == email))
        if user_id is None:
            return
        provider = await for_account(session, user_id)
    await send_email(message, kind=kind, provider=provider)


async def note_problem(maker: async_sessionmaker[AsyncSession], institution_id: int, code: str | None) -> None:
    """What the page shows the College Admin about the last emails."""
    async with maker() as session:
        await session.execute(
            update(InstitutionEmail)
            .where(InstitutionEmail.institution_id == institution_id, InstitutionEmail.in_use.is_(True))
            .values(problem=code, problem_at=_now() if code else None)
        )
        await session.commit()


# --- The College Admin's page ---------------------------------------------------


def _out(row: InstitutionEmail | None, college: Institution, platform: bool) -> dict:
    out: dict = {"saved": None, "in_use": False, "platform_sends": platform, "can_save": ai_key_crypto.ready(),
                 "college_name": college.name, "ports": list(PORTS), "problem": None, "problem_at": None}
    if row is not None:
        out |= {
            "saved": {"sender_name": row.sender_name, "sender_email": row.sender_email, "host": row.host,
                      "port": row.port, "username": row.username, "updated_at": row.updated_at},
            "in_use": row.in_use,
            "problem": PROBLEMS.get(row.problem) if row.problem else None, "problem_at": row.problem_at,
        }
    return out


async def read(session: AsyncSession, institution_id: int) -> dict:
    college = await session.get(Institution, institution_id)
    if college is None:
        raise AuthError("Institution not found", 404)
    return _out(await session.get(InstitutionEmail, institution_id), college, get_email_provider().delivers)


async def save(
    session: AsyncSession, institution_id: int, actor_id: int, *, sender_name: str, sender_email: str, host: str,
    port: int, username: str, password: str,
) -> dict:
    if not ai_key_crypto.ready():
        raise AuthError(STORE_MSG, 503)
    host = host.strip().lower().rstrip(".")
    if not _HOST.fullmatch(host):
        raise AuthError(HOST_MSG, 422)
    if port not in PORTS:
        raise AuthError("Choose port 587, 465 or 2525", 422)
    if len(password) > 500:
        raise AuthError("This password is too long", 422)
    row = await session.get(InstitutionEmail, institution_id, with_for_update=True)
    values = {"sender_name": sender_name, "sender_email": sender_email, "host": host, "port": port,
              "username": username}
    if not password:
        if row is None:
            raise AuthError(PASSWORD_MSG, 422)
        # Else the saved password could be sent to a server of somebody's choice.
        if (row.host, row.port, row.username) != (host, port, username):
            raise AuthError(AGAIN_MSG, 422)
        if all(getattr(row, k) == v for k, v in values.items()):
            return await read(session, institution_id)
    else:
        values["encrypted_password"] = ai_key_crypto.encrypt(password, institution_id, SECRET)
    values |= {"in_use": False, "problem": None, "problem_at": None, "updated_at": _now(),
               "updated_by_user_id": actor_id}
    if row is None:
        session.add(InstitutionEmail(institution_id=institution_id, **values))
    else:
        for key, value in values.items():
            setattr(row, key, value)
    await session.flush()
    await record_audit(session, "email.settings_saved", actor_user_id=actor_id, institution_id=institution_id,
                       detail={"host": host, "port": port})
    return await read(session, institution_id)


async def test(session: AsyncSession, institution_id: int, actor_id: int) -> dict:
    """Sends an email to the admin; the server is in use once that worked."""
    row = await session.get(InstitutionEmail, institution_id)
    if row is None:
        raise AuthError(NOT_SAVED_MSG, 409)
    to = await session.scalar(select(User.email).where(User.id == actor_id))
    if not to:
        raise AuthError(OWN_EMAIL_MSG, 409)
    college = await session.get(Institution, institution_id)
    tried, code = row.updated_at, None
    try:
        provider = build(row)
        await session.commit()  # no connection is held while the mail server answers
        await provider.send(email_templates.mail_server_test(to, college.name))
    except ai_key_crypto.KeyStoreError:
        code = "password"
    except EmailError as exc:
        code = exc.code if exc.code in PROBLEMS else "other"
    row = await session.get(InstitutionEmail, institution_id, with_for_update=True, populate_existing=True)
    if row is None or row.updated_at != tried:
        raise AuthError("The mail settings were changed meanwhile. Test them again.", 409)
    row.in_use = code is None
    row.problem, row.problem_at = code, _now() if code else None
    await record_audit(session, "email.settings_tested", actor_user_id=actor_id, institution_id=institution_id,
                       detail={"ok": code is None, **({"problem": code} if code else {})})
    return {**await read(session, institution_id), "ok": code is None, "sent_to": to if code is None else None}


async def remove(session: AsyncSession, institution_id: int, actor_id: int) -> None:
    row = await session.get(InstitutionEmail, institution_id, with_for_update=True)
    if row is None:
        return
    await session.delete(row)
    await record_audit(session, "email.settings_removed", actor_user_id=actor_id, institution_id=institution_id)
