"""US-58: the Super Admin resets the passwords of a whole college.

Everything happens in one transaction: the old passwords, sessions and open
links end, and one email per person is queued. The link itself is made when the
email is sent (``notification_service``), because the outbox holds ids only.
People who cannot be emailed are on a list that can be downloaded once, and
their links are made at that moment.
"""
from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.email.templates import app_link
from app.models import (
    AttemptStatus,
    Exam,
    ExamAttempt,
    ExamStatus,
    Institution,
    InstitutionMembership,
    InstitutionStatus,
    Notification,
    PasswordReset,
    PasswordResetToken,
    PushDevice,
    RefreshToken,
    Role,
    RoleName,
    User,
    UserRole,
    UserStatus,
)
from app.security import generate_opaque_token, hash_password_async, hash_token
from app.services import college_email_service as college_email
from app.services import auth_service, notification_service
from app.services.audit_service import _cell
from app.services.auth_service import AuthError, record_audit

LINK_TTL = notification_service.RESET_LINK_TTL
EXAM_WINDOW = timedelta(hours=24)
CHUNK = 1000  # ids per statement
LISTED = 20

COLLEGE_MSG = "College not found"
INACTIVE_MSG = "This college is not active, so nobody can sign in to it. Enable it first."
CODE_MSG = "The college code does not match. Nothing was changed."
NOBODY_MSG = "There is no account to reset"
NOT_FOUND_MSG = "Reset not found"
NO_LINKS_MSG = "Everyone in this reset gets an email, so there is no list of links"
DOWNLOADED_MSG = (
    "The list was already downloaded. Reset the password of a single person on the Users page instead."
)

STAFF = {RoleName.institution_admin.value, RoleName.teacher.value}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _chunks(ids: list[int]):
    for i in range(0, len(ids), CHUNK):
        yield ids[i:i + CHUNK]


@dataclass
class Plan:
    """Whom a reset would touch."""

    college: Institution
    reset: list[User] = field(default_factory=list)
    skipped: Counter = field(default_factory=Counter)
    exams: list[dict] = field(default_factory=list)
    reachable: set[int] = field(default_factory=set)  # a mail server would send to them

    def by_email(self) -> tuple[list[int], list[int]]:
        """Who gets an email, and who needs a link from the list."""
        emailed = [u.id for u in self.reset if u.email and u.id in self.reachable]
        gets = set(emailed)
        return emailed, [u.id for u in self.reset if u.id not in gets]

    def counts(self) -> dict:
        emailed, links = self.by_email()
        return {
            "accounts": len(self.reset),
            "emailed": len(emailed),
            "links": len(links),
            "without_email": sum(1 for u in self.reset if not u.email),
            "skipped": dict(self.skipped),
        }


async def _blocking_exams(session: AsyncSession, institution_id: int, now: datetime) -> list[dict]:
    """Exams that are open, start soon, or are still being written (extra time)."""
    writing = select(ExamAttempt.exam_id).where(
        ExamAttempt.status == AttemptStatus.in_progress.value, ExamAttempt.deadline_at > now
    )
    rows = (await session.scalars(
        select(Exam).where(
            Exam.institution_id == institution_id,
            (
                Exam.status.in_([ExamStatus.scheduled.value, ExamStatus.live.value])
                & (Exam.start_at <= now + EXAM_WINDOW)
                & (Exam.end_at.is_(None) | (Exam.end_at > now))
            ) | Exam.id.in_(writing),
        ).order_by(Exam.start_at, Exam.id)
    )).all()
    return [
        {"id": e.id, "title": e.title,
         "start_at": s.isoformat() if (s := notification_service._aware(e.start_at)) else None}
        for e in rows
    ]


async def _plan(
    session: AsyncSession, institution_id: int, actor_id: int, scope: str, *, lock: bool = False
) -> Plan:
    now = _now()
    query = select(Institution).where(Institution.id == institution_id)
    if lock:  # two confirmations of one college wait for each other
        query = query.with_for_update(key_share=True)
    college = await session.scalar(query)
    if college is None:
        raise AuthError(COLLEGE_MSG, 404)
    plan = Plan(college)

    roles: dict[int, set[str]] = defaultdict(set)
    for uid, name in (await session.execute(
        select(UserRole.user_id, Role.name)
        .join(Role, Role.id == UserRole.role_id)
        .join(InstitutionMembership, InstitutionMembership.user_id == UserRole.user_id)
        .where(
            InstitutionMembership.institution_id == institution_id,
            (UserRole.institution_id == institution_id) | UserRole.institution_id.is_(None),
        )
    )).all():
        roles[uid].add(name)
    writing = set((await session.scalars(
        select(ExamAttempt.student_user_id)
        .join(InstitutionMembership, InstitutionMembership.user_id == ExamAttempt.student_user_id)
        .where(
            InstitutionMembership.institution_id == institution_id,
            ExamAttempt.status == AttemptStatus.in_progress.value, ExamAttempt.deadline_at > now,
        )
    )).all())

    members = (
        select(User, InstitutionMembership.status)
        .join(InstitutionMembership, InstitutionMembership.user_id == User.id)
        .where(InstitutionMembership.institution_id == institution_id)
        .order_by(User.id)
    )
    if lock:
        members = members.with_for_update(of=User, key_share=True)
    for user, membership in (await session.execute(members)).all():
        mine = roles[user.id]
        if (scope == "students" and RoleName.student.value not in mine) or (scope == "staff" and not mine & STAFF):
            continue
        states = {user.status, membership}
        if user.id == actor_id:
            plan.skipped["self"] += 1
        elif user.is_super_admin:
            plan.skipped["super_admin"] += 1
        elif UserStatus.disabled.value in states:
            plan.skipped["disabled"] += 1
        elif states != {UserStatus.active.value}:
            plan.skipped["pending"] += 1
        elif user.id in writing:  # here or in another college
            plan.skipped["writing_exam"] += 1
        else:
            plan.reset.append(user)
    plan.reachable = await college_email.reachable(session, institution_id, [u.id for u in plan.reset])
    if scope != "staff":
        plan.exams = await _blocking_exams(session, institution_id, now)
    return plan


async def preview(session: AsyncSession, institution_id: int, actor_id: int, scope: str) -> dict:
    plan = await _plan(session, institution_id, actor_id, scope)
    return {
        "scope": scope, **plan.counts(), "email_ready": await college_email.ready(session, institution_id),
        "blocking_exams": plan.exams,
        "active": plan.college.status == InstitutionStatus.active.value,
    }


async def reset_college(
    session: AsyncSession, institution_id: int, actor_id: int, *, scope: str, reason: str,
    college_code: str, totp_code: str, key: str,
) -> PasswordReset:
    plan = await _plan(session, institution_id, actor_id, scope, lock=True)
    # Before the code check: a repeated request carries a code that was used.
    first = await session.scalar(select(PasswordReset).where(
        PasswordReset.institution_id == institution_id, PasswordReset.idempotency_key == key
    ))
    if first is not None:
        return first
    if plan.college.status != InstitutionStatus.active.value:
        raise AuthError(INACTIVE_MSG, 409)
    if college_code.strip().upper() != plan.college.code.strip().upper():
        raise AuthError(CODE_MSG, 400)
    if plan.exams:
        names = ", ".join(e["title"] for e in plan.exams[:3])
        more = f" and {len(plan.exams) - 3} more" if len(plan.exams) > 3 else ""
        raise AuthError(
            f"Students cannot be reset now: {names}{more} is open or starts within 24 hours. "
            "Try again after it, or reset only staff.", 409,
        )
    if not plan.reset:
        raise AuthError(NOBODY_MSG, 409)
    await auth_service.confirm_authenticator(await session.get(User, actor_id), totp_code)

    now = _now()
    ids = [u.id for u in plan.reset]
    emailed, links = plan.by_email()
    # One hash of a discarded secret for all: hashing thousands takes minutes.
    unusable = await hash_password_async(generate_opaque_token())
    quiet = {"synchronize_session": False}
    for part in _chunks(ids):
        await session.execute(
            update(User).where(User.id.in_(part))
            .values(hashed_password=unusable, must_change_password=True).execution_options(**quiet)
        )
        await session.execute(
            update(RefreshToken).where(RefreshToken.user_id.in_(part), RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now).execution_options(**quiet)
        )
        await session.execute(
            update(PasswordResetToken)
            .where(PasswordResetToken.user_id.in_(part), PasswordResetToken.used_at.is_(None))
            .values(used_at=now).execution_options(**quiet)
        )
        await session.execute(
            PushDevice.__table__.delete().where(PushDevice.user_id.in_(part))
        )

    run = PasswordReset(
        institution_id=institution_id, actor_user_id=actor_id, scope=scope, reason=reason,
        idempotency_key=key, counts=plan.counts(), link_user_ids=links,
    )
    session.add(run)
    await session.flush()
    await notification_service.password_reset_bulk(
        session, institution_id=institution_id, reset_id=run.id, user_ids=emailed
    )
    await record_audit(
        session, "users.password_reset_bulk", actor_user_id=actor_id, institution_id=institution_id,
        target=str(run.id),
        detail={"scope": scope, "reason": reason, "by_platform": True, **run.counts},
    )
    # The password is the same in every college, so the others see it too; not
    # the reason, which is about this college.
    for part in _chunks(ids):
        for uid, other in (await session.execute(
            select(InstitutionMembership.user_id, InstitutionMembership.institution_id).where(
                InstitutionMembership.user_id.in_(part),
                InstitutionMembership.institution_id != institution_id,
            )
        )).all():
            await record_audit(
                session, "user.password_reset", actor_user_id=actor_id, institution_id=other,
                target=str(uid), detail={"method": "link", "by_platform": True},
            )
    return run


async def _get(session: AsyncSession, institution_id: int, reset_id: int, *, lock: bool = False) -> PasswordReset:
    query = select(PasswordReset).where(
        PasswordReset.id == reset_id, PasswordReset.institution_id == institution_id
    )
    run = await session.scalar(query.with_for_update() if lock else query)
    if run is None:
        raise AuthError(NOT_FOUND_MSG, 404)
    return run


async def describe(session: AsyncSession, run: PasswordReset) -> dict:
    created = notification_service._aware(run.created_at)
    delivery = None
    # Finished emails are deleted after a while; then nothing can be counted.
    if _now() - created < notification_service.KEEP_FOR:
        by_status = dict((await session.execute(
            select(Notification.status, func.count()).where(
                Notification.institution_id == run.institution_id,
                Notification.kind == notification_service.PASSWORD_RESET_BULK,
                Notification.dedupe_key.startswith(
                    f"{notification_service.PASSWORD_RESET_BULK}:{run.id}:", autoescape=True),
            ).group_by(Notification.status)
        )).all())
        delivery = {
            "sent": by_status.get("sent", 0),
            "waiting": by_status.get("pending", 0) + by_status.get("sending", 0),
            "failed": by_status.get("failed", 0),
            "not_sent": by_status.get("skipped", 0),
        }
    actor = await session.get(User, run.actor_user_id) if run.actor_user_id else None
    return {
        "id": run.id, "scope": run.scope, "reason": run.reason, "created_at": created.isoformat(),
        "by_name": actor.full_name if actor else None, **run.counts, "delivery": delivery,
        "links_ready": bool(run.link_user_ids) and run.links_downloaded_at is None,
    }


async def get_reset(session: AsyncSession, institution_id: int, reset_id: int) -> dict:
    return await describe(session, await _get(session, institution_id, reset_id))


async def list_resets(session: AsyncSession, institution_id: int) -> list[dict]:
    runs = (await session.scalars(
        select(PasswordReset).where(PasswordReset.institution_id == institution_id)
        .order_by(PasswordReset.id.desc()).limit(LISTED)
    )).all()
    return [await describe(session, r) for r in runs]


async def take_links(session: AsyncSession, institution_id: int, actor_id: int, reset_id: int) -> str:
    """The list of links as CSV, once. People who have a new password by now
    are left out; the links are stored only as hashes."""
    run = await _get(session, institution_id, reset_id, lock=True)
    if run.links_downloaded_at is not None:
        raise AuthError(DOWNLOADED_MSG, 409)
    if not run.link_user_ids:
        raise AuthError(NO_LINKS_MSG, 409)
    now = _now()
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["roll_number", "full_name", "email", "link", "expires_at"])
    made = 0
    for part in _chunks(run.link_user_ids):
        for user, roll in (await session.execute(
            select(User, InstitutionMembership.register_number)
            .join(InstitutionMembership, InstitutionMembership.user_id == User.id)
            .where(
                User.id.in_(part), InstitutionMembership.institution_id == institution_id,
                InstitutionMembership.status == UserStatus.active.value,
                User.status == UserStatus.active.value, User.must_change_password.is_(True),
                User.is_super_admin.is_(False),
            ).order_by(InstitutionMembership.register_number, User.id)
        )).all():
            raw = generate_opaque_token()
            session.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(raw), expires_at=now + LINK_TTL))
            out.writerow([_cell(roll), _cell(user.full_name), _cell(user.email),
                          app_link("/reset-password", raw), (now + LINK_TTL).isoformat()])
            made += 1
    run.links_downloaded_at = now
    run.link_user_ids = []
    await record_audit(
        session, "users.password_reset_links_downloaded", actor_user_id=actor_id,
        institution_id=institution_id, target=str(run.id), detail={"links": made, "by_platform": True},
    )
    return buf.getvalue()
