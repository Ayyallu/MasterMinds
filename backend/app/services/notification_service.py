"""Exam, result, review and registration emails (gap #1, 2026-12-22), and the
same events as messages on the phone (US-104, ``push_service``).

Events write one ``Notification`` row per person in the same transaction as the
change, so a rolled-back change sends nothing and the scheduler's automatic
result release is covered too. ``deliver_pending`` (run by the scheduler tick)
claims due rows, builds each email from the current data and sends it outside
any transaction. Rows hold ids only; names and addresses are read at send time
and never logged.

Question reviews wait a few minutes and are combined into one email per author,
so reviewing a batch of questions does not send a batch of emails.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.email import templates as email_templates
from app.email.providers import EmailError, EmailMessage, EmailProvider
from app.email.service import get_email_provider
from app.models import (
    AttemptScore,
    Certificate,
    Course,
    CourseOffering,
    CourseRegistration,
    Enrollment,
    EnrollmentStatus,
    Exam,
    ExamAttempt,
    ExamStatus,
    Institution,
    InstitutionMembership,
    InstitutionStatus,
    Notification,
    PasswordResetToken,
    QuestionVersion,
    Role,
    RoleName,
    Suggestion,
    User,
    UserRole,
    UserStatus,
)
from app.schemas_exams import PRACTICE
from app.security import generate_opaque_token, hash_token
from app.services import college_email_service as college_email, push_service
from app.services.exam_audience import DONE, needs_marking

log = logging.getLogger("masterminds.notifications")
PUSH_KINDS = {kind for kinds in push_service.KINDS.values() for kind in kinds}

EXAM_SCHEDULED = "exam_scheduled"
RESULTS_PUBLISHED = "results_published"
EXAM_DECISION = "exam_decision"
EXAM_WAITING = "exam_waiting"  # phones only
QUESTION_REVIEWED = "question_reviewed"
REGISTRATION_DECISION = "registration_decision"
PASSWORD_RESET_BULK = "password_reset_bulk"
SUGGESTION_ANSWERED = "suggestion_answered"
CERTIFICATE_WITHDRAWN = "certificate_withdrawn"

CLAIM_LIMIT = 200          # rows per tick; the next tick takes the rest
MAX_ATTEMPTS = 5           # then the row is marked failed
STALE_CLAIM = timedelta(minutes=15)
QUESTION_DELAY = timedelta(minutes=5)
KEEP_FOR = timedelta(days=30)
RESET_LINK_TTL = timedelta(days=7)
SEND_SECONDS = 60          # per tick; what is left waits for the next one
COLLEGE_AT_ONCE = 3        # emails of one college at the same time
ACCOUNT_KINDS = {PASSWORD_RESET_BULK}  # open an account, see college_email_service
PUSH_LIMIT = 500           # phones only; PUSH_AT_ONCE at the same time
PUSH_AT_ONCE = 10
QUEUE_ROWS = 1000          # per statement; PostgreSQL allows 32,767 values
HOLD = timedelta(minutes=1)

_last_purge: datetime | None = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


# --- Queueing -----------------------------------------------------------------

async def _queue(
    session: AsyncSession,
    *,
    kind: str,
    user_ids: list[int] | set[int],
    institution_id: int | None,
    payload: dict,
    dedupe: str,
    delay: timedelta | None = None,
    email: bool = True,
) -> int:
    """Insert one row per person, and one more for people with a phone that gets
    messages. A row whose dedupe key exists is left alone."""
    ids = sorted(set(user_ids))
    if not ids:
        return 0
    when = _utcnow() + (delay or timedelta(0))
    targets = [("email", "", uid) for uid in ids] if email else []
    if kind in PUSH_KINDS:
        targets += [("push", "push:", uid) for uid in await push_service.with_devices(session, ids)]
    if not targets:
        return 0
    rows = [
        {
            "institution_id": institution_id, "user_id": uid, "kind": kind, "payload": payload,
            "channel": channel, "dedupe_key": f"{prefix}{dedupe}:{uid}"[:200], "status": "pending", "attempts": 0,
            "not_before": when, "created_at": _utcnow(),
        }
        for channel, prefix, uid in targets
    ]
    if session.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    for i in range(0, len(rows), QUEUE_ROWS):
        await session.execute(
            insert(Notification).values(rows[i:i + QUEUE_ROWS])
            .on_conflict_do_nothing(index_elements=["dedupe_key"])
        )
    return len(ids)


async def _college_students(session: AsyncSession, institution_id: int) -> set[int]:
    """Active members of the college holding the student role there."""
    res = await session.execute(
        select(User.id)
        .join(InstitutionMembership, InstitutionMembership.user_id == User.id)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            InstitutionMembership.institution_id == institution_id,
            InstitutionMembership.status == UserStatus.active.value,
            User.status == UserStatus.active.value,
            Role.name == RoleName.student.value,
            or_(UserRole.institution_id == institution_id, UserRole.institution_id.is_(None)),
        )
    )
    return set(res.scalars().all())


async def exam_student_ids(session: AsyncSession, exam: Exam) -> set[int]:
    """The students an exam is aimed at (same rule as exam_audience.student_can_take)."""
    if exam.original_exam_id is not None:
        return await _second_chance_ids(session, exam)
    college = await _college_students(session, exam.institution_id)
    if exam.course_offering_id is None and exam.class_group_id is None:
        return college
    aimed: set[int] = set()
    if exam.course_offering_id is not None:
        res = await session.execute(
            select(CourseRegistration.student_user_id).where(
                CourseRegistration.offering_id == exam.course_offering_id,
                CourseRegistration.status == "active",
            )
        )
        aimed |= set(res.scalars().all())
    if exam.class_group_id is not None:
        res = await session.execute(
            select(Enrollment.student_user_id).where(
                Enrollment.institution_id == exam.institution_id,
                Enrollment.class_group_id == exam.class_group_id,
                Enrollment.status == EnrollmentStatus.active.value,
            )
        )
        aimed |= set(res.scalars().all())
    return aimed & college


async def _second_chance_ids(session: AsyncSession, exam: Exam) -> set[int]:
    """US-108: the original exam's students who were absent from it or whose
    best scored attempt is below the pass mark (an attempt still being marked
    is not scored yet)."""
    original = await session.get(Exam, exam.original_exam_id)
    if original is None or original.original_exam_id is not None:
        return set()
    aimed = await exam_student_ids(session, original)
    res = await session.execute(
        select(ExamAttempt.student_user_id, AttemptScore.awarded_marks,
               needs_marking(ExamAttempt.id).label("provisional"))
        .outerjoin(AttemptScore, AttemptScore.attempt_id == ExamAttempt.id)
        .where(ExamAttempt.exam_id == original.id, ExamAttempt.status.in_(DONE))
    )
    finished: set[int] = set()
    best: dict[int, int] = {}
    for uid, marks, provisional in res.all():
        finished.add(uid)
        if marks is not None and not provisional:  # US-11: marking first
            best[uid] = max(marks, best.get(uid, marks))
    below = {uid for uid, marks in best.items() if exam.pass_mark is not None and marks < exam.pass_mark}
    return (aimed - finished) | (aimed & below)


async def exam_scheduled(session: AsyncSession, exam: Exam) -> int:
    """Tell the exam's students when it opens. Rescheduling (after reopen) tells them again."""
    start = _aware(exam.start_at)
    stamp = start.isoformat() if start else "unscheduled"
    return await _queue(
        session, kind=EXAM_SCHEDULED, user_ids=await exam_student_ids(session, exam),
        institution_id=exam.institution_id,
        payload={"exam_id": exam.id, "start_at": stamp},
        dedupe=f"{EXAM_SCHEDULED}:{exam.id}:{stamp}",
    )


async def results_published(session: AsyncSession, exam: Exam) -> int:
    """Tell every student who sat the exam that the result is out (once per exam)."""
    if exam.exam_type == PRACTICE:
        return 0  # US-106: students see each practice result as they submit
    res = await session.execute(
        select(ExamAttempt.student_user_id).where(ExamAttempt.exam_id == exam.id).distinct()
    )
    return await _queue(
        session, kind=RESULTS_PUBLISHED, user_ids=set(res.scalars().all()),
        institution_id=exam.institution_id, payload={"exam_id": exam.id},
        dedupe=f"{RESULTS_PUBLISHED}:{exam.id}",
    )


async def exam_waiting(session: AsyncSession, exam: Exam, *, department_id: int | None, actor_id: int) -> int:
    """Tell the phones of those who may approve the exam (not whoever sent it)."""
    return await _queue(
        session, kind=EXAM_WAITING,
        user_ids=await push_service.approver_ids(session, exam, department_id) - {actor_id},
        institution_id=exam.institution_id, payload={"exam_id": exam.id},
        dedupe=f"{EXAM_WAITING}:{exam.id}:{_utcnow().isoformat()}", email=False,
    )


async def exam_decided(session: AsyncSession, exam: Exam, *, approved: bool, actor_id: int) -> int:
    """Tell the author an exam was approved or sent back (not when they decided it themselves)."""
    author = exam.created_by_user_id
    if author is None or author == actor_id:
        return 0
    return await _queue(
        session, kind=EXAM_DECISION, user_ids=[author], institution_id=exam.institution_id,
        payload={"exam_id": exam.id, "approved": approved},
        dedupe=f"{EXAM_DECISION}:{exam.id}:{_utcnow().isoformat()}",
    )


async def question_reviewed(
    session: AsyncSession, *, institution_id: int, version_id: int, author_id: int | None,
    approved: bool, reviewer_id: int,
) -> int:
    """Queue a review outcome for the author; sent combined after QUESTION_DELAY."""
    if author_id is None or author_id == reviewer_id:
        return 0
    return await _queue(
        session, kind=QUESTION_REVIEWED, user_ids=[author_id], institution_id=institution_id,
        payload={"version_id": version_id, "approved": approved},
        dedupe=f"{QUESTION_REVIEWED}:{version_id}", delay=QUESTION_DELAY,
    )


async def registration_decided(
    session: AsyncSession, *, institution_id: int, user_id: int, approved: bool,
) -> int:
    return await _queue(
        session, kind=REGISTRATION_DECISION, user_ids=[user_id], institution_id=institution_id,
        payload={"approved": approved},
        dedupe=f"{REGISTRATION_DECISION}:{institution_id}:{_utcnow().isoformat()}",
    )


async def password_reset_bulk(
    session: AsyncSession, *, institution_id: int, reset_id: int, user_ids: list[int],
) -> int:
    """US-58: one email per person. The link is made when it is sent."""
    return await _queue(
        session, kind=PASSWORD_RESET_BULK, user_ids=user_ids, institution_id=institution_id,
        payload={"reset_id": reset_id}, dedupe=f"{PASSWORD_RESET_BULK}:{reset_id}",
    )


async def suggestion_answered(session: AsyncSession, suggestion: Suggestion) -> int:
    """US-118: tell the author what became of a suggestion, once per decision."""
    return await _queue(
        session, kind=SUGGESTION_ANSWERED, user_ids=[suggestion.author_id],
        institution_id=suggestion.institution_id,
        payload={"suggestion_id": suggestion.id, "status": suggestion.status},
        dedupe=f"{SUGGESTION_ANSWERED}:{suggestion.id}:{suggestion.status}",
    )


async def certificate_withdrawn(session: AsyncSession, certificate: Certificate) -> int:
    """US-131: tell the student, once."""
    return await _queue(
        session, kind=CERTIFICATE_WITHDRAWN, user_ids=[certificate.user_id],
        institution_id=certificate.institution_id,
        payload={"exam_id": certificate.exam_id, "certificate_id": certificate.id},
        dedupe=f"{CERTIFICATE_WITHDRAWN}:{certificate.id}",
    )


async def _is_staff(session: AsyncSession, user_id: int, institution_id: int) -> bool:
    return await session.scalar(
        select(InstitutionMembership.id)
        .join(UserRole, UserRole.user_id == InstitutionMembership.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            InstitutionMembership.user_id == user_id, InstitutionMembership.institution_id == institution_id,
            InstitutionMembership.status == UserStatus.active.value,
            Role.name.in_([RoleName.institution_admin.value, RoleName.teacher.value]),
            or_(UserRole.institution_id == institution_id, UserRole.institution_id.is_(None)),
        ).limit(1)
    ) is not None


# --- Delivery -----------------------------------------------------------------

def exam_changed(exam: Exam, start_at: str | None) -> bool:
    """Whether a "scheduled" notice queued for start_at is out of date."""
    start = _aware(exam.start_at)
    return exam.status not in (ExamStatus.scheduled.value, ExamStatus.live.value) or (
        (start.isoformat() if start else "unscheduled") != start_at
    )


def _when(dt: datetime | None, zone: str | None) -> str:
    return local_time(dt, zone, "%a %d %b %Y, %H:%M") if dt else "when it is scheduled"


def local_time(dt: datetime | None, zone: str | None, pattern: str) -> str:
    dt = _aware(dt)
    if dt is None:
        return ""
    try:
        tz = ZoneInfo(zone or "UTC")
    except Exception:  # noqa: BLE001 - an unknown zone falls back to UTC
        tz, zone = ZoneInfo("UTC"), "UTC"
    return dt.astimezone(tz).strftime(pattern) + f" ({zone or 'UTC'})"


async def _course_label(session: AsyncSession, exam: Exam) -> str | None:
    course_id = exam.course_id
    if exam.course_offering_id is not None:
        offering = await session.get(CourseOffering, exam.course_offering_id)
        if offering is not None and offering.course_id is not None:
            course_id = offering.course_id
        elif offering is not None:
            return offering.name
    if course_id is not None:
        course = await session.get(Course, course_id)
        if course is not None:
            return f"{course.code} {course.name}"
    return None


async def _build(session: AsyncSession, rows: list[Notification]) -> list[tuple[list[int], EmailMessage | None, str]]:
    """Group rows into emails. A None message means the row is skipped (with the reason)."""
    out: list[tuple[list[int], EmailMessage | None, str]] = []
    users: dict[int, User | None] = {}
    colleges: dict[int, Institution | None] = {}

    async def user_of(uid: int) -> User | None:
        if uid not in users:
            users[uid] = await session.get(User, uid)
        return users[uid]

    async def college_of(iid: int | None) -> Institution | None:
        if iid is None:
            return None
        if iid not in colleges:
            colleges[iid] = await session.get(Institution, iid)
        return colleges[iid]

    reviews: dict[tuple[int, int | None], list[Notification]] = defaultdict(list)
    for row in rows:
        user = await user_of(row.user_id)
        college = await college_of(row.institution_id)
        if user is None or not user.email:
            out.append(([row.id], None, "no email address"))
            continue
        if college is None or college.status != InstitutionStatus.active.value:
            out.append(([row.id], None, "college not active"))
            continue
        if row.kind == REGISTRATION_DECISION:
            approved = bool(row.payload.get("approved"))
            out.append(([row.id], email_templates.registration_decision(
                user.email, institution_name=college.name, college_code=college.code, approved=approved), ""))
            continue
        if user.status != UserStatus.active.value:
            out.append(([row.id], None, "account not active"))
            continue
        if row.kind == PASSWORD_RESET_BULK:
            if not user.must_change_password or user.is_super_admin:
                out.append(([row.id], None, "already has a new password"))
                continue
            raw = generate_opaque_token()
            session.add(PasswordResetToken(
                user_id=user.id, token_hash=hash_token(raw), expires_at=_utcnow() + RESET_LINK_TTL
            ))
            out.append(([row.id], email_templates.password_reset_bulk(user.email, raw, college.name), ""))
            continue
        if row.kind == QUESTION_REVIEWED:
            reviews[(row.user_id, row.institution_id)].append(row)
            continue
        if row.kind == SUGGESTION_ANSWERED:
            suggestion = await session.get(Suggestion, row.payload.get("suggestion_id"))
            if suggestion is None or suggestion.status != row.payload.get("status"):
                out.append(([row.id], None, "suggestion no longer applies"))
            elif not await _is_staff(session, user.id, college.id):
                out.append(([row.id], None, "no longer staff of the college"))
            else:
                out.append(([row.id], email_templates.suggestion_answered(
                    user.email, institution_name=college.name, title=suggestion.title,
                    status=suggestion.status, answer=suggestion.answer), ""))
            continue
        exam = await session.get(Exam, row.payload.get("exam_id"))
        if exam is None or exam.status == ExamStatus.cancelled.value:
            out.append(([row.id], None, "exam no longer applies"))
            continue
        course = await _course_label(session, exam)
        if row.kind == EXAM_SCHEDULED:
            if exam_changed(exam, row.payload.get("start_at")):
                out.append(([row.id], None, "exam was rescheduled or reopened"))
                continue
            msg = email_templates.exam_scheduled(
                user.email, institution_name=college.name, college_code=college.code,
                exam_title=exam.title, course=course,
                opens=_when(exam.start_at, exam.timezone), closes=_when(exam.end_at, exam.timezone),
                duration_minutes=exam.duration_minutes, late_entry_minutes=exam.late_entry_minutes or 0,
            )
        elif row.kind == RESULTS_PUBLISHED:
            if not exam.results_published:
                out.append(([row.id], None, "results not published"))
                continue
            msg = email_templates.results_published(
                user.email, institution_name=college.name, college_code=college.code,
                exam_title=exam.title, course=course,
            )
        elif row.kind == CERTIFICATE_WITHDRAWN:
            certificate = await session.get(Certificate, row.payload.get("certificate_id"))
            if certificate is None or certificate.ended_reason != "withdrawn":
                out.append(([row.id], None, "certificate no longer applies"))
                continue
            msg = email_templates.certificate_withdrawn(
                user.email, institution_name=college.name, college_code=college.code,
                skill=exam.skill_name or exam.title, reason=certificate.ended_note or "",
            )
        elif row.kind == EXAM_DECISION:
            msg = email_templates.exam_decision(
                user.email, institution_name=college.name, exam_title=exam.title,
                exam_id=exam.id, approved=bool(row.payload.get("approved")),
                reason=exam.rejection_reason if not row.payload.get("approved") else None,
            )
        else:
            out.append(([row.id], None, f"unknown kind {row.kind}"))
            continue
        out.append(([row.id], msg, ""))

    for (uid, iid), group in reviews.items():
        user, college = await user_of(uid), await college_of(iid)
        approved = sum(1 for r in group if r.payload.get("approved"))
        reasons = []
        for r in group:
            if r.payload.get("approved"):
                continue
            version = await session.get(QuestionVersion, r.payload.get("version_id"))
            if version is not None and version.review_note:
                text = " ".join(version.text.split())
                reasons.append((text[:80] + ("..." if len(text) > 80 else ""), version.review_note))
        msg = email_templates.questions_reviewed(
            user.email, institution_name=college.name, approved=approved, rejected=len(group) - approved,
            reasons=reasons,
        )
        out.append(([r.id for r in group], msg, ""))
    return out


async def _claim(maker: async_sessionmaker[AsyncSession], now: datetime, channel: str, limit: int) -> list[int]:
    """Due rows, taken by this instance only."""
    async with maker() as s:
        await s.execute(
            update(Notification)
            .where(Notification.channel == channel, Notification.status == "sending",
                   Notification.claimed_at < now - STALE_CLAIM)
            .values(status="pending")
        )
        res = await s.execute(
            select(Notification)
            .where(Notification.channel == channel, Notification.status == "pending",
                   Notification.not_before <= now)
            .order_by(Notification.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        claimed = list(res.scalars().all())
        for row in claimed:
            row.status = "sending"
            row.claimed_at = now
        await s.commit()
        return [r.id for r in claimed]


async def _finish(
    maker: async_sessionmaker[AsyncSession], now: datetime, ids: list[int],
    outcome: dict[int, tuple[str, str | None]],
) -> dict[str, int]:
    """Writes down what happened to claimed rows; returns the counts."""
    async with maker() as s:
        rows = list((await s.execute(select(Notification).where(Notification.id.in_(ids)))).scalars())
        for row in rows:
            status, err = outcome.get(row.id, ("retry", "Not processed"))
            row.last_error = err
            if status == "retry":
                row.attempts += 1
                if row.attempts >= MAX_ATTEMPTS:
                    row.status = "failed"
                else:
                    row.status = "pending"
                    row.not_before = now + timedelta(minutes=2 ** row.attempts)
            elif status == "hold":
                row.status = "pending"
                row.not_before = now + HOLD
            else:
                row.status = status
                if status == "sent":
                    row.sent_at = now
        await s.commit()
    counts: dict[str, int] = defaultdict(int)
    for status, _ in outcome.values():
        counts[status] += 1
    return dict(counts)


async def deliver_push(maker: async_sessionmaker[AsyncSession], now: datetime | None = None) -> int:
    """Send due messages to phones. Returns how many were sent."""
    now = now or _utcnow()
    ids = await _claim(maker, now, "push", PUSH_LIMIT)
    if not ids:
        return 0
    places = asyncio.Semaphore(PUSH_AT_ONCE)
    outcome: dict[int, tuple[str, str | None]] = {}

    async def one(row_id: int) -> None:
        async with places, maker() as s:
            row = await s.get(Notification, row_id)
            if row is None:  # the account was deleted meanwhile
                return
            try:
                outcome[row_id] = await push_service.deliver(s, row, now)
            except Exception as exc:  # noqa: BLE001 - one bad row must not stop the others
                log.warning("push row %s: %s", row_id, type(exc).__name__)

    await asyncio.gather(*(one(i) for i in ids))
    counts = await _finish(maker, now, ids, outcome)
    log.info("phone messages: rows %s", counts)
    return counts.get("sent", 0)


async def _routes(
    session: AsyncSession, rows: list[Notification]
) -> dict[int, tuple[int | None, EmailProvider]]:
    """The mail server of each row: a college's own (with its id) or the
    server's (None)."""
    platform = (None, get_email_provider())
    out: dict[int, tuple[int | None, EmailProvider]] = {}
    for college in {r.institution_id for r in rows}:
        mine = [r for r in rows if r.institution_id == college]
        own = await college_email.for_college(session, college)
        way = platform if own is platform[1] else (college, own)
        safe: set[int] = set()
        if way[0] is not None:
            safe = await college_email.only_here(
                session, college, [r.user_id for r in mine if r.kind in ACCOUNT_KINDS])
        for r in mine:
            out[r.id] = platform if r.kind in ACCOUNT_KINDS and r.user_id not in safe else way
    return out


async def _send_way(
    maker: async_sessionmaker[AsyncSession], college: int | None, provider: EmailProvider,
    mails: list[tuple[list[int], EmailMessage]], until: float, outcome: dict[int, tuple[str, str | None]],
) -> int:
    """Sends the emails of one mail server; stops when it keeps failing."""
    places = asyncio.Semaphore(1 if college is None else COLLEGE_AT_ONCE)
    sent = failed = 0
    problem: str | None = None

    async def one(row_ids: list[int], msg: EmailMessage) -> None:
        nonlocal sent, failed, problem
        async with places:
            if time.monotonic() > until:
                outcome.update({i: ("hold", None) for i in row_ids})
                return
            if college is not None and failed >= college_email.GIVE_UP_AFTER:
                outcome.update({i: ("retry", "The college's mail server does not work") for i in row_ids})
                return
            try:
                await provider.send(msg)
            except Exception as exc:  # noqa: BLE001 - one bad email must not stop the others
                code = getattr(exc, "code", "other")
                log.warning("email not delivered via %s: %s", provider.name,
                            exc if isinstance(exc, EmailError) else type(exc).__name__)
                outcome.update({i: ("retry", "Email could not be delivered") for i in row_ids})
                if code != "recipient":  # one wrong address says nothing about the server
                    failed, problem = failed + 1, code
                return
            sent, failed, problem = sent + 1, 0, None
            outcome.update({i: ("sent", None) for i in row_ids})

    await asyncio.gather(*(one(*mail) for mail in mails))
    if college is not None and (sent or problem):
        await college_email.note_problem(maker, college, problem)
    return sent


async def deliver_pending(maker: async_sessionmaker[AsyncSession], now: datetime | None = None) -> int:
    """Send due emails. Safe to run on several instances at once. Returns emails sent."""
    now = now or _utcnow()
    ids = await _claim(maker, now, "email", CLAIM_LIMIT)
    sent = 0
    if ids:
        outcome: dict[int, tuple[str, str | None]] = {}
        async with maker() as s:
            rows = list((await s.execute(select(Notification).where(Notification.id.in_(ids)))).scalars())
            route = await _routes(s, rows)
            outcome.update({
                r.id: ("skipped", "Email is not set up") for r in rows if not route[r.id][1].delivers
            })
            groups = await _build(s, [r for r in rows if r.id not in outcome])
            await s.commit()  # new links must work before their email arrives
        ways: dict[int | None, list[tuple[list[int], EmailMessage]]] = defaultdict(list)
        providers: dict[int | None, EmailProvider] = {}
        for row_ids, msg, reason in groups:
            if msg is None:
                outcome.update({i: ("skipped", reason) for i in row_ids})
                continue
            way, providers[way] = route[row_ids[0]]
            ways[way].append((row_ids, msg))
        until = time.monotonic() + SEND_SECONDS
        # Each mail server on its own, so a slow college holds up no other one.
        sent = sum(await asyncio.gather(*(
            _send_way(maker, way, providers[way], mails, until, outcome) for way, mails in ways.items()
        )))
        counts = await _finish(maker, now, ids, outcome)
        log.info("notifications: %d email(s) sent; rows %s", sent, counts)
    await _purge(maker, now)
    return sent


async def _purge(maker: async_sessionmaker[AsyncSession], now: datetime) -> None:
    """Once a day per instance: drop finished rows older than KEEP_FOR."""
    global _last_purge
    if _last_purge is not None and now - _last_purge < timedelta(days=1):
        return
    _last_purge = now
    async with maker() as s:
        await s.execute(
            delete(Notification).where(
                Notification.status.in_(["sent", "skipped", "failed"]),
                Notification.created_at < now - KEEP_FOR,
            )
        )
        await s.commit()
