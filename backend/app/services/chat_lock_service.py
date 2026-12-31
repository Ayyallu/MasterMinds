"""US-62: the chatbot is locked while the student has an exam (ADR-0006).

Worked out from the clock on every request, across all the student's colleges:

* an attempt in progress locks every course until it is submitted or reaches
  its own deadline (extra time included);
* an exam aimed at the student locks its course for the exam's whole window,
  started or not. An exam without a course, or for the whole college, locks
  every course.

Locked means no new questions and no reading of old chats. An error here must
reach the caller: never catch it and go on, or the chat would open.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AttemptStatus, CourseOffering, Exam, ExamAttempt, ExamStatus, RoleName
from app.schemas import CurrentUser
from app.services.auth_service import AuthError
from app.services.exam_audience import student_exam_filter

LOCKED_MSG = "The chatbot is locked while you have an exam"
# An exam with no end time: locked, with no time to show.
_OPEN_ENDED = datetime.max.replace(tzinfo=timezone.utc)


class ChatLocked(AuthError):
    """409; ``locked_until`` is UTC, or None when the exam has no end time."""

    def __init__(self, locked_until: datetime | None, message: str = LOCKED_MSG) -> None:
        super().__init__(message, 409)
        self.locked_until = locked_until


def _aware(dt: datetime | None) -> datetime:
    if dt is None:
        return _OPEN_ENDED
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@dataclass
class ChatLock:
    everything: datetime | None = None
    courses: dict[int, datetime] = field(default_factory=dict)

    def add(self, course_id: int | None, until: datetime) -> None:
        if course_id is None:
            self.everything = max(self.everything or until, until)
        else:
            self.courses[course_id] = max(self.courses.get(course_id, until), until)

    def of(self, course_id: int | None) -> tuple[bool, datetime | None]:
        """(locked, until) for one course, or with None for college information
        (US-65), which only a lock on everything closes."""
        ends = [t for t in (self.everything, self.courses.get(course_id)) if t is not None]
        if not ends:
            return False, None
        until = max(ends)
        return True, None if until == _OPEN_ENDED else until


async def current_lock(session: AsyncSession, current: CurrentUser) -> ChatLock:
    now = datetime.now(timezone.utc)
    lock = ChatLock()

    # Same boundary as the attempt engine: still open at the deadline itself.
    deadlines = await session.scalars(
        select(ExamAttempt.deadline_at).where(
            ExamAttempt.student_user_id == current.id,
            ExamAttempt.status == AttemptStatus.in_progress.value,
            ExamAttempt.deadline_at >= now,
        )
    )
    for deadline in deadlines:
        lock.add(None, _aware(deadline))

    colleges = [i for i, roles in current.roles_by_institution.items() if RoleName.student.value in roles]
    if not colleges:
        return lock
    # The clock decides, not the saved status, which can be a few seconds
    # late. An exam closed early is no longer scheduled or live.
    windows = await session.execute(
        select(Exam.course_offering_id, Exam.class_group_id, CourseOffering.course_id, Exam.course_id, Exam.end_at)
        .outerjoin(CourseOffering, CourseOffering.id == Exam.course_offering_id)
        .where(
            Exam.institution_id.in_(colleges),
            Exam.status.in_((ExamStatus.scheduled.value, ExamStatus.live.value)),
            or_(Exam.start_at.is_(None), Exam.start_at <= now),
            or_(Exam.end_at.is_(None), Exam.end_at >= now),
            student_exam_filter(current.id),
        )
    )
    for offering_id, group_id, offering_course, exam_course, end_at in windows:
        college_wide = offering_id is None and group_id is None
        ids = set() if college_wide else {offering_course, exam_course} - {None}
        for course_id in ids or {None}:
            lock.add(course_id, _aware(end_at))
    return lock


async def require_open(
    session: AsyncSession, current: CurrentUser, course_id: int | None, message: str = LOCKED_MSG
) -> None:
    """Raise ChatLocked unless this student may use the chatbot, or practise by
    themselves (US-124), for the course now. Needed before a question, before showing its answer, and before
    returning an old chat."""
    locked, until = (await current_lock(session, current)).of(course_id)
    if locked:
        raise ChatLocked(until, message)
