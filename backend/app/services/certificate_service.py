"""US-130 and US-131: certificates for passed skill tests, and checking them.

A student has at most one certificate per skill test, for their best attempt.
It exists only once the results are published, follows later corrections of the
score, and keeps its number for good. Nothing about the student is stored with
it: the name is read when somebody looks.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import (
    AttemptScore, Certificate, Exam, Institution, InstitutionMembership, User, UserStatus,
)
from app.schemas import CurrentUser
from app.schemas_exams import SKILL_TEST
from app.services import notification_service
from app.services.auth_service import AuthError, record_audit

# Why a certificate is not valid. Only "score" can end again.
SCORE, WITHDRAWN, ACCOUNT = "score", "withdrawn", "account"

# No I, L, O or U, so a number read from paper is hard to get wrong.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
LENGTH = 16  # 80 random bits
_LOOKS_LIKE = str.maketrans({"O": "0", "I": "1", "L": "1", "-": None, " ": None})
NOT_FOUND = "No certificate has this number"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_skill_test(exam: Exam) -> bool:
    return exam.exam_type == SKILL_TEST


def new_number() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def printed(number: str) -> str:
    return "-".join(number[i:i + 4] for i in range(0, LENGTH, 4))


def passed(exam: Exam, score: AttemptScore) -> bool:
    return score.total_marks > 0 and score.awarded_marks * 100 >= (exam.pass_percent or 100) * score.total_marks


async def sync(
    session: AsyncSession, exam: Exam, *, actor_id: int | None, student_id: int | None = None
) -> None:
    """Make the certificates match the published scores. Call it with the exam
    locked, after scores were published or corrected."""
    if not is_skill_test(exam) or not exam.results_published:
        return
    await session.flush()
    scores = select(AttemptScore).where(AttemptScore.exam_id == exam.id)
    held = select(Certificate).where(Certificate.exam_id == exam.id)
    if student_id is not None:
        scores = scores.where(AttemptScore.student_user_id == student_id)
        held = held.where(Certificate.user_id == student_id)
    winners = {s.student_user_id for s in await session.scalars(scores) if passed(exam, s)}
    # Locked: withdrawing one at the same moment must win.
    held = held.order_by(Certificate.id).with_for_update().execution_options(populate_existing=True)
    certificates = {c.user_id: c for c in await session.scalars(held)}
    now = _now()

    members = set(await session.scalars(select(InstitutionMembership.user_id).where(
        InstitutionMembership.institution_id == exam.institution_id,
        InstitutionMembership.status == UserStatus.active.value,
        InstitutionMembership.user_id.in_(winners - certificates.keys()),
    )))
    new = [Certificate(number=new_number(), institution_id=exam.institution_id, user_id=uid,
                       exam_id=exam.id, issued_at=now) for uid in sorted(members)]
    session.add_all(new)
    issued = len(new)
    ended = 0
    for uid, c in certificates.items():
        if uid in winners and c.ended_reason == SCORE:
            c.ended_reason = c.ended_at = None
            issued += 1
        elif uid not in winners and c.ended_reason is None:
            c.ended_reason, c.ended_at = SCORE, now
            ended += 1
    await session.flush()
    for action, count in (("certificate.issued", issued), ("certificate.ended", ended)):
        if count:
            await record_audit(
                session, action, actor_user_id=actor_id, institution_id=exam.institution_id,
                target=str(exam.id), detail={"count": count},
            )


def _day(moment: datetime, college: Institution) -> str:
    """The date in the college's time zone."""
    moment = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    try:
        zone = ZoneInfo(college.time_zone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    return moment.astimezone(zone).date().isoformat()


def _own(c: Certificate, exam: Exam, college: Institution, name: str) -> dict:
    """A certificate for the student it belongs to. Without its number when it
    is not valid, so that it cannot be printed any more."""
    out = {
        "id": c.id, "status": c.ended_reason or "valid", "skill": exam.skill_name, "exam_title": exam.title,
        "college": college.name, "issued_on": _day(c.issued_at, college),
        "reason": c.ended_note if c.ended_reason == WITHDRAWN else None,
    }
    if c.ended_reason is None:
        out |= {
            "name": name, "number": printed(c.number), "has_logo": college.logo_data is not None,
            "institution_id": college.id,
            "check_url": f"{get_settings().app_public_url}/certificate?number={quote(printed(c.number))}",
        }
    return out


async def mine(session: AsyncSession, current: CurrentUser, institution_id: int) -> list[dict]:
    from app.services.practice_service import check_student

    check_student(current, institution_id)
    rows = await session.execute(
        select(Certificate, Exam, Institution, User.full_name)
        .join(Exam, Exam.id == Certificate.exam_id)
        .join(Institution, Institution.id == Certificate.institution_id)
        .join(User, User.id == Certificate.user_id)
        .where(Certificate.user_id == current.id, Certificate.institution_id == institution_id)
        .order_by(Certificate.issued_at.desc(), Certificate.id.desc())
    )
    return [_own(*row) for row in rows]


async def for_result(session: AsyncSession, exam: Exam, score: AttemptScore) -> dict | None:
    """What the result page of a skill test says besides the marks."""
    if not is_skill_test(exam):
        return None
    certificate = await session.scalar(select(Certificate).where(
        Certificate.exam_id == exam.id, Certificate.user_id == score.student_user_id))
    out = {"skill": exam.skill_name, "pass_percent": exam.pass_percent, "passed": passed(exam, score),
           "certificate": None}
    if certificate is not None:
        college = await session.get(Institution, exam.institution_id)
        user = await session.get(User, score.student_user_id)
        out["certificate"] = _own(certificate, exam, college, user.full_name)
    return out


async def of_exam(session: AsyncSession, institution_id: int, exam_id: int) -> list[dict]:
    """For staff who may see the exam's report."""
    college = await session.get(Institution, institution_id)
    rows = await session.execute(
        select(Certificate, User.full_name, InstitutionMembership.register_number)
        .join(User, User.id == Certificate.user_id)
        .outerjoin(InstitutionMembership, (InstitutionMembership.user_id == Certificate.user_id)
                   & (InstitutionMembership.institution_id == institution_id))
        .where(Certificate.exam_id == exam_id, Certificate.institution_id == institution_id)
        .order_by(InstitutionMembership.register_number, Certificate.id)
    )
    return [{
        "id": c.id, "number": printed(c.number), "full_name": name, "register_number": roll,
        "issued_on": _day(c.issued_at, college), "status": c.ended_reason or "valid", "reason": c.ended_note,
    } for c, name, roll in rows]


async def withdraw(
    session: AsyncSession, institution_id: int, certificate_id: int, *, actor_id: int, reason: str
) -> None:
    c = await session.get(Certificate, certificate_id, with_for_update=True, populate_existing=True)
    if c is None or c.institution_id != institution_id:
        raise AuthError("Certificate not found", 404)
    if c.ended_reason not in (None, SCORE):
        raise AuthError("This certificate is not valid any more", 409)
    c.ended_reason, c.ended_at, c.ended_note = WITHDRAWN, _now(), reason
    await record_audit(
        session, "certificate.withdrawn", actor_user_id=actor_id, institution_id=institution_id,
        target=str(c.id), detail={"exam_id": c.exam_id, "reason": reason},
    )
    await notification_service.certificate_withdrawn(session, c)


async def check(session: AsyncSession, number: str) -> dict:
    """US-131: what anybody who has the number may know."""
    number = number.upper().translate(_LOOKS_LIKE)
    row = None
    if len(number) == LENGTH and set(number) <= set(ALPHABET):
        row = (await session.execute(
            select(Certificate, Exam.skill_name, Institution, User.full_name)
            .join(Exam, Exam.id == Certificate.exam_id)
            .join(Institution, Institution.id == Certificate.institution_id)
            .join(User, User.id == Certificate.user_id)
            .where(Certificate.number == number)
        )).first()
    if row is None:
        raise AuthError(NOT_FOUND, 404)
    c, skill, college, name = row
    if c.ended_reason is not None:
        return {"valid": False}
    return {"valid": True, "name": name, "skill": skill, "college": college.name,
            "issued_on": _day(c.issued_at, college)}
