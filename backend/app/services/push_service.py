"""Messages on the phone (US-104): the second way to deliver what
``notification_service`` queues.

A phone is told only while its user is signed in, only about the kinds they
chose, and never during an exam. Texts never hold marks.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AttemptStatus, Department, Exam, ExamAttempt, ExamStatus, Institution, InstitutionMembership,
    InstitutionStatus, Notification, PushDevice, RefreshToken, Role, RoleName, User, UserRole, UserStatus,
)
from app.push import Outcome, get_push_sender

MAX_DEVICES = 10  # per person; the oldest goes

# What people choose, and the events behind it.
KINDS = {
    "exams": ("exam_scheduled",),
    "results": ("results_published", "certificate_withdrawn"),
    "approvals": ("exam_waiting", "exam_decision"),
}

TEXTS = {
    "en": {
        "exam_scheduled": "Exam on {when}", "results_published": "Your result is ready.",
        "exam_waiting": "Waits for your approval.", "approved": "Your exam was approved.",
        "sent_back": "Your exam was sent back.",
        "certificate_withdrawn": "Your certificate was withdrawn.",
    },
    "hi": {
        "exam_scheduled": "परीक्षा: {when}", "results_published": "आपका परिणाम तैयार है।",
        "exam_waiting": "आपकी स्वीकृति की प्रतीक्षा में है।", "approved": "आपकी परीक्षा स्वीकृत हो गई।",
        "sent_back": "आपकी परीक्षा वापस भेजी गई।",
        "certificate_withdrawn": "आपका प्रमाणपत्र वापस ले लिया गया।",
    },
    "ur": {
        "exam_scheduled": "امتحان: {when}", "results_published": "آپ کا نتیجہ تیار ہے۔",
        "exam_waiting": "آپ کی منظوری کا منتظر ہے۔", "approved": "آپ کا امتحان منظور ہو گیا۔",
        "sent_back": "آپ کا امتحان واپس بھیج دیا گیا۔",
        "certificate_withdrawn": "آپ کا سرٹیفکیٹ واپس لے لیا گیا۔",
    },
    "es": {
        "exam_scheduled": "Examen el {when}", "results_published": "Tu resultado está listo.",
        "exam_waiting": "Espera tu aprobación.", "approved": "Tu examen fue aprobado.",
        "sent_back": "Tu examen fue devuelto.",
        "certificate_withdrawn": "Tu certificado fue retirado.",
    },
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def save_device(
    session: AsyncSession, user_id: int, device_id: str, kinds: list[str], language: str
) -> None:
    """This phone belongs to this person now; no kinds means no messages."""
    # Also takes the phone from whoever was signed in on it before.
    await session.execute(delete(PushDevice).where(PushDevice.device_id == device_id))
    if not kinds:
        return
    session.add(PushDevice(
        user_id=user_id, device_id=device_id, kinds=sorted(set(kinds)),
        language=language if language in TEXTS else "en", updated_at=_now(),
    ))
    await session.flush()
    extra = (await session.scalars(
        select(PushDevice.id).where(PushDevice.user_id == user_id)
        .order_by(PushDevice.updated_at.desc(), PushDevice.id.desc()).offset(MAX_DEVICES)
    )).all()
    if extra:
        await session.execute(delete(PushDevice).where(PushDevice.id.in_(extra)))


async def forget_devices(session: AsyncSession, user_id: int, device_id: str | None = None) -> None:
    where = [PushDevice.user_id == user_id]
    if device_id is not None:
        where.append(PushDevice.device_id == device_id)
    await session.execute(delete(PushDevice).where(*where))


async def with_devices(session: AsyncSession, user_ids: list[int]) -> list[int]:
    if get_push_sender() is None:
        return []
    return list((await session.scalars(
        select(PushDevice.user_id).where(PushDevice.user_id.in_(user_ids)).distinct()
    )).all())


async def approver_ids(session: AsyncSession, exam: Exam, department_id: int | None) -> set[int]:
    """College Admins, and the head of the exam's department."""
    def members(role: str):
        return (
            select(User.id)
            .join(InstitutionMembership, InstitutionMembership.user_id == User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                InstitutionMembership.institution_id == exam.institution_id,
                InstitutionMembership.status == UserStatus.active.value,
                User.status == UserStatus.active.value,
                Role.name == role,
                or_(UserRole.institution_id == exam.institution_id, UserRole.institution_id.is_(None)),
            )
        )

    found = set((await session.scalars(members(RoleName.institution_admin.value))).all())
    if department_id is not None:
        found |= set((await session.scalars(
            members(RoleName.teacher.value)
            .join(Department, Department.hod_user_id == User.id)
            .where(Department.id == department_id, Department.institution_id == exam.institution_id)
        )).all())
    return found


async def _check(session: AsyncSession, row: Notification, now: datetime) -> tuple[str, str | None]:
    """'' to send now, or 'hold' / 'skipped' with the reason."""
    from app.services.exam_service import exam_department_id
    from app.services.notification_service import exam_changed

    member = await session.scalar(
        select(InstitutionMembership.id)
        .join(User, User.id == InstitutionMembership.user_id)
        .join(Institution, Institution.id == InstitutionMembership.institution_id)
        .where(
            User.id == row.user_id, User.status == UserStatus.active.value,
            Institution.id == row.institution_id, Institution.status == InstitutionStatus.active.value,
            InstitutionMembership.status == UserStatus.active.value,
        ).limit(1)
    )
    if member is None:
        return "skipped", "account or college not active"
    signed_in = await session.scalar(
        select(RefreshToken.id).where(
            RefreshToken.user_id == row.user_id, RefreshToken.revoked_at.is_(None),
            RefreshToken.used_at.is_(None), RefreshToken.expires_at > now,
        ).limit(1)
    )
    if signed_in is None:
        return "skipped", "signed out"
    exam = await session.get(Exam, row.payload.get("exam_id"))
    if exam is None or exam.status == ExamStatus.cancelled.value:
        return "skipped", "exam no longer applies"
    if row.kind == "exam_scheduled" and exam_changed(exam, row.payload.get("start_at")):
        return "skipped", "exam was rescheduled or reopened"
    if row.kind == "results_published" and not exam.results_published:
        return "skipped", "results not published"
    if row.kind == "exam_waiting" and (
        exam.status != ExamStatus.awaiting_approval.value
        or row.user_id not in await approver_ids(session, exam, await exam_department_id(session, exam))
    ):
        return "skipped", "no longer waits for this person"
    writing = await session.scalar(
        select(ExamAttempt.id).where(
            ExamAttempt.student_user_id == row.user_id,
            ExamAttempt.status == AttemptStatus.in_progress.value, ExamAttempt.deadline_at > now,
        ).limit(1)
    )
    return ("hold", "writing an exam") if writing is not None else ("", None)


def _text(row: Notification, exam: Exam, language: str) -> str:
    from app.services.notification_service import local_time

    texts = TEXTS.get(language, TEXTS["en"])
    if row.kind == "exam_decision":
        return texts["approved" if row.payload.get("approved") else "sent_back"]
    return texts[row.kind].format(when=local_time(exam.start_at, exam.timezone, "%d/%m/%Y, %H:%M"))


async def deliver(session: AsyncSession, row: Notification, now: datetime) -> tuple[str, str | None]:
    """Sends one queued message to the person's phones; returns its new status.
    The connection is given back while Firebase answers."""
    sender = get_push_sender()
    if sender is None:
        return "skipped", "Phone messages are not set up on this server"
    status, reason = await _check(session, row, now)
    if status:
        return status, reason
    group = next((g for g, kinds in KINDS.items() if row.kind in kinds), None)
    phones = [
        (d.device_id, d.language)
        for d in (await session.scalars(select(PushDevice).where(PushDevice.user_id == row.user_id))).all()
        if group in d.kinds
    ]
    if not phones:
        return "skipped", "no phone wants this"
    exam = await session.get(Exam, row.payload["exam_id"])
    data = {
        "user": str(row.user_id), "college": str(row.institution_id),
        "kind": row.kind, "exam": str(exam.id),
    }
    if row.kind == "results_published":
        attempt = await session.scalar(
            select(func.max(ExamAttempt.id)).where(
                ExamAttempt.exam_id == exam.id, ExamAttempt.student_user_id == row.user_id)
        )
        if attempt is not None:
            data["attempt"] = str(attempt)
    title, texts = exam.title, {lang: _text(row, exam, lang) for _, lang in phones}
    await session.commit()
    outcomes = {phone: await sender.send(phone, title, texts[lang], data) for phone, lang in phones}
    gone = [phone for phone, outcome in outcomes.items() if outcome is Outcome.gone]
    if gone:
        await session.execute(delete(PushDevice).where(PushDevice.device_id.in_(gone)))
        await session.commit()
    if Outcome.sent in outcomes.values():
        return "sent", None  # never twice on the phone that has it
    if Outcome.retry in outcomes.values():
        return "retry", "Message could not be delivered"
    return "skipped", "the app is no longer on the phone"
