"""US-52: one summary per dashboard (student, faculty, College Admin, Super Admin).

Every query reuses the existing scope rules: faculty see what `exam_service.list_exams`
shows them, money comes from the AI budget/usage services, and the platform feed
shows event types, colleges and actors only (never event detail).
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AuditEvent,
    Batch,
    Course,
    CourseOffering,
    CourseRegistration,
    ExamStatus,
    GenerationJob,
    GenerationStatus,
    Institution,
    InstitutionMembership,
    InstitutionRegistrationRequest,
    OfferingFaculty,
    Programme,
    Question,
    QuestionStatus,
    QuestionVersion,
    RequestStatus,
    RoleName,
    Section,
    StudentProfile,
    Term,
    User,
    UserStatus,
)
from app.schemas import CurrentUser
from app.services import (
    ai_budget_service, ai_usage_service, deletion_service, exam_service, generation_queue, suggestion_service,
)
from app.services.auth_service import AuthError

LIST_LIMIT = 10
FEED_LIMIT = 10


def _exam_brief(exam, offering_name: str | None) -> dict:
    return {
        "id": exam.id,
        "title": exam.title,
        "status": exam.status,
        "offering_name": offering_name,
        "exam_type": exam.exam_type,
        "start_at": exam.start_at,
        "end_at": exam.end_at,
    }


def _when(exam) -> float:
    return exam.start_at.timestamp() if exam.start_at else float("inf")


async def _my_offerings(session: AsyncSession, institution_id: int, user_id: int) -> list[dict]:
    students = (
        select(CourseRegistration.offering_id, func.count(CourseRegistration.id).label("n"))
        .where(CourseRegistration.institution_id == institution_id, CourseRegistration.status == "active")
        .group_by(CourseRegistration.offering_id)
        .subquery()
    )
    rows = await session.execute(
        select(CourseOffering, Course.id, Course.code, Course.name, Term.name, students.c.n)
        .join(OfferingFaculty, OfferingFaculty.offering_id == CourseOffering.id)
        .outerjoin(Course, Course.id == CourseOffering.course_id)
        .outerjoin(Term, Term.id == CourseOffering.term_id)
        .outerjoin(students, students.c.offering_id == CourseOffering.id)
        .where(CourseOffering.institution_id == institution_id, OfferingFaculty.user_id == user_id)
        .order_by(Course.code, CourseOffering.name)
    )
    return [
        {
            "id": off.id,
            "name": off.name,
            "course_id": course_id,
            "course_code": code,
            "course_name": name,
            "term_name": term,
            "students": int(n or 0),
        }
        for off, course_id, code, name, term, n in rows.all()
    ]


async def _ai_for_courses(session: AsyncSession, institution: Institution, course_ids: list[int]) -> dict:
    """This month's completed AI jobs (college time zone month) for the given courses."""
    month = ai_budget_service.month_start(institution.time_zone)
    out = {"month": month.isoformat(), "jobs": 0, "questions": 0, "spent_inr": "0.00", "unpriced_jobs": 0, "by_course": []}
    if not course_ids:
        return out
    rows = await session.execute(
        select(
            GenerationJob.course_id,
            func.count(GenerationJob.id),
            func.coalesce(func.sum(GenerationJob.stored_count), 0),
            func.coalesce(func.sum(GenerationJob.cost_inr), 0),
            ai_budget_service.unpriced_jobs(),
        )
        .where(
            GenerationJob.institution_id == institution.id,
            GenerationJob.course_id.in_(course_ids),
            GenerationJob.spend_month == month,
            GenerationJob.status == GenerationStatus.completed.value,
        )
        .group_by(GenerationJob.course_id)
    )
    total = Decimal("0")
    for course_id, jobs, stored, spent, unpriced in rows.all():
        spent = Decimal(spent)
        total += spent
        out["jobs"] += int(jobs)
        out["questions"] += int(stored)
        out["unpriced_jobs"] += int(unpriced)
        out["by_course"].append({"course_id": course_id, "jobs": int(jobs), "spent_inr": f"{spent.quantize(Decimal('0.01'))}"})
    out["spent_inr"] = f"{total.quantize(Decimal('0.01'))}"
    return out


async def college_dashboard(session: AsyncSession, institution_id: int, current: CurrentUser) -> dict:
    institution = await session.get(Institution, institution_id)
    if institution is None:
        raise AuthError("Institution not found", 404)
    is_admin = current.is_super_admin or RoleName.institution_admin.value in current.roles
    rows = await exam_service.list_exams(session, institution_id, current)
    by_status = Counter(exam.status for exam, _, _ in rows)

    def brief(chosen) -> list[dict]:
        return [_exam_brief(exam, off) for exam, _, off in sorted(chosen, key=lambda r: _when(r[0]))[:LIST_LIMIT]]

    def pick(status: str) -> list[dict]:
        return brief(r for r in rows if r[0].status == status)

    # US-82: awaiting exams this person may approve or send back.
    to_decide = [
        r for r in rows
        if r[0].status == ExamStatus.awaiting_approval.value
        and (is_admin or await exam_service.exam_department_id(session, r[0]) in current.hod_department_ids)
    ]
    review = select(func.count(QuestionVersion.id)).join(Question, Question.id == QuestionVersion.question_id).where(
        Question.institution_id == institution_id,
        Question.withdrawn.is_(False),  # as in the question bank's list
        QuestionVersion.status == QuestionStatus.in_review.value,
    )
    # Versions this person may approve or send back (`hod_may_review` is the same rule).
    to_review = review
    if not is_admin:
        to_review = review.join(Course, Course.id == QuestionVersion.course_id).where(
            Course.institution_id == institution_id, Course.department_id.in_(current.hod_department_ids)
        ) if current.hod_department_ids else None
        review = review.where(QuestionVersion.created_by_user_id == current.id)
    offerings = await _my_offerings(session, institution_id, current.id)
    out = {
        "role": "admin" if is_admin else "faculty",
        "is_hod": bool(current.hod_department_ids),
        "exams_by_status": {s.value: by_status.get(s.value, 0) for s in ExamStatus},
        "live_exams": pick(ExamStatus.live.value),
        "upcoming_exams": pick(ExamStatus.scheduled.value),
        "awaiting_approval": pick(ExamStatus.awaiting_approval.value),
        "to_decide": brief(to_decide),
        "draft_exams": pick(ExamStatus.draft.value),
        "questions_in_review": int(await session.scalar(review) or 0),
        "questions_to_review": int(await session.scalar(to_review) or 0) if to_review is not None else 0,
        # US-119: this person's AI requests that finished since they last looked.
        "ai_finished": int(await session.scalar(generation_queue.unseen(current.id, institution_id)) or 0),
        "offerings": offerings,
        "ai_usage": await _ai_for_courses(
            session, institution, sorted({o["course_id"] for o in offerings if o["course_id"]})
        ),
    }
    if is_admin:
        out["deletion_requests"] = await deletion_service.count_open(session, institution_id)
        out["pending_registrations"] = int(
            await session.scalar(
                select(func.count(InstitutionMembership.id)).where(
                    InstitutionMembership.institution_id == institution_id,
                    InstitutionMembership.status == UserStatus.pending.value,
                )
            )
            or 0
        )
        out["ai_budget"] = await ai_budget_service.college_status(session, institution)
    return out


async def platform_dashboard(session: AsyncSession) -> dict:
    by_status = dict(
        (await session.execute(select(Institution.status, func.count(Institution.id)).group_by(Institution.status))).all()
    )
    pending = await session.execute(
        select(InstitutionRegistrationRequest)
        .where(InstitutionRegistrationRequest.status == RequestStatus.pending.value)
        .order_by(InstitutionRegistrationRequest.created_at.desc(), InstitutionRegistrationRequest.id.desc())
    )
    pending = list(pending.scalars().all())
    usage = await ai_usage_service.platform_usage(session)
    super_admins = select(User.id).where(User.is_super_admin.is_(True))
    feed = await session.execute(
        select(AuditEvent, Institution.code, User.full_name)
        .outerjoin(Institution, Institution.id == AuditEvent.institution_id)
        .outerjoin(User, User.id == AuditEvent.actor_user_id)
        .where(or_(AuditEvent.institution_id.is_(None), AuditEvent.actor_user_id.in_(super_admins)))
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(FEED_LIMIT)
    )
    return {
        "colleges_by_status": {s: int(by_status.get(s, 0)) for s in ("active", "pending", "disabled")},
        "pending_registrations": len(pending),
        "new_suggestions": await suggestion_service.count_new(session),
        "pending_requests": [
            {"id": r.id, "institution_name": r.institution_name, "requested_code": r.requested_code, "created_at": r.created_at}
            for r in pending[:5]
        ],
        "above_80": [
            {"institution_id": c["institution_id"], "name": c["name"], "code": c["code"], "percent_used": c["percent_used"]}
            for c in usage["colleges"]
            if c["above_80"]
        ],
        # Type, college and actor only: details stay in the audited log viewer.
        "recent_events": [
            {"id": e.id, "event_type": e.event_type, "institution_code": code, "actor_name": actor, "created_at": e.created_at}
            for e, code, actor in feed.all()
        ],
    }


async def student_profile(session: AsyncSession, current: CurrentUser, institution_id: int) -> dict:
    """The student's own record in one college (needs the student role there)."""
    if "student" not in current.roles_by_institution.get(institution_id, []):
        raise AuthError("Student access required", 403)
    membership = await session.scalar(
        select(InstitutionMembership).where(
            InstitutionMembership.user_id == current.id,
            InstitutionMembership.institution_id == institution_id,
        )
    )
    institution = await session.get(Institution, institution_id)
    row = (
        await session.execute(
            select(StudentProfile, Programme.code, Programme.name, Batch.name, Section.name)
            .outerjoin(Programme, Programme.id == StudentProfile.programme_id)
            .outerjoin(Batch, Batch.id == StudentProfile.batch_id)
            .outerjoin(Section, Section.id == StudentProfile.section_id)
            .where(StudentProfile.user_id == current.id, StudentProfile.institution_id == institution_id)
        )
    ).first()
    profile, p_code, p_name, batch, section = row if row else (None, None, None, None, None)
    return {
        "full_name": current.full_name,
        "email": current.email,
        "roll_number": membership.register_number if membership else None,
        "college_name": institution.name if institution else None,
        "college_code": institution.code if institution else None,
        "programme_code": None if p_code and p_code.startswith("_") else p_code,
        "programme_name": None if p_code and p_code.startswith("_") else p_name,
        "batch": batch,
        "section": section,
        "current_semester": profile.current_semester if profile else None,
    }
