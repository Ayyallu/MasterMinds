"""US-105 (B1): a person asks for their account to be deleted.

The request goes to each college of the account, because each college keeps its
own exam records. A College Admin completes or declines it. Completing ends the
person's place in that college; once no other college uses the account, the
account itself is emptied. Exam answers, marks and results stay with the roll
number: they are the college's records. The audit log is removed by its own
rule (6 months).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AttemptIntegrityEvent,
    AttemptStatus,
    Certificate, ChatCharge,
    ChatReport,
    ChatThread,
    ChatTurn,
    CourseRegistration,
    DeletionRequest,
    DeletionStatus,
    Department,
    Enrollment,
    EnrollmentStatus,
    ExamAttempt,
    Institution,
    InstitutionMembership,
    Invitation,
    MfaRecoveryCode,
    Notification,
    PushDevice,
    OfferingFaculty,
    PaperImport,
    PasswordResetToken,
    PracticeItem,
    PracticeMistake,
    PracticeSession, QuestionReport,
    ExternalIdentity,
    RefreshToken,
    Role,
    RoleName,
    StudentAccommodation,
    SuggestionVote,
    TeacherAssignment,
    User,
    UserRole,
    UserStatus,
)
from app.security import generate_opaque_token, hash_password_async
from app.services import auth_service
from app.services.auth_service import AuthError, record_audit

ERASED_NAME = "Deleted user"
PLATFORM_MSG = "This account also works for the platform. Ask the Super Admin to end that first."
NO_COLLEGE_MSG = "This account belongs to no college. Ask the Super Admin."
WRITING_MSG = "An exam is in progress. Finish it first."
LAST_ADMIN_MSG = "This is the college's only active College Admin; make someone else College Admin first"
NOT_FOUND_MSG = "Request not found"
DECIDED_MSG = "This request has already been decided"


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _is_writing(session: AsyncSession, user_id: int) -> bool:
    return await session.scalar(
        select(ExamAttempt.id).where(
            ExamAttempt.student_user_id == user_id,
            ExamAttempt.status == AttemptStatus.in_progress.value,
            ExamAttempt.deadline_at > _now(),
        ).limit(1)
    ) is not None


async def _is_platform(session: AsyncSession, user: User) -> bool:
    return user.is_super_admin or await session.scalar(
        select(UserRole.id).join(Role, Role.id == UserRole.role_id).where(
            UserRole.user_id == user.id, Role.name == RoleName.central_academic_reviewer.value
        ).limit(1)
    ) is not None


def _in_use():
    """Memberships that still need the account."""
    return InstitutionMembership.status.in_((UserStatus.active.value, UserStatus.pending.value))


async def mine(session: AsyncSession, user_id: int) -> list[dict]:
    """The person's colleges, each with the latest request."""
    rows = (await session.execute(
        select(Institution)
        .join(InstitutionMembership, InstitutionMembership.institution_id == Institution.id)
        .where(InstitutionMembership.user_id == user_id, _in_use())
        .order_by(Institution.name)
    )).scalars().all()
    latest = {
        r.institution_id: r for r in (await session.scalars(
            select(DeletionRequest).where(DeletionRequest.user_id == user_id).order_by(DeletionRequest.id)
        )).all()
    }
    out = []
    for college in rows:
        request = latest.get(college.id)
        out.append({
            "institution_id": college.id,
            "college": college.name,
            "records_kept_years": college.records_kept_years,
            "status": request.status if request else None,
            "requested_at": request.created_at if request else None,
            "decided_at": request.decided_at if request else None,
            "reason": request.reason if request else None,
        })
    return out


async def ask(session: AsyncSession, user_id: int, password: str) -> None:
    # The row lock makes two requests at once one after the other.
    user = await session.get(User, user_id, with_for_update=True)
    await auth_service.confirm_own_password(user, password)
    if await _is_platform(session, user):
        raise AuthError(PLATFORM_MSG, 409)
    if await _is_writing(session, user_id):
        raise AuthError(WRITING_MSG, 409)
    colleges = list((await session.scalars(
        select(InstitutionMembership.institution_id).where(InstitutionMembership.user_id == user_id, _in_use())
    )).all())
    if not colleges:
        raise AuthError(NO_COLLEGE_MSG, 409)
    asked = set((await session.scalars(select(DeletionRequest.institution_id).where(
        DeletionRequest.user_id == user_id, DeletionRequest.status == DeletionStatus.open.value
    ))).all())
    for institution_id in colleges:
        if institution_id in asked:
            continue
        session.add(DeletionRequest(user_id=user_id, institution_id=institution_id))
        await record_audit(
            session, "account.deletion_requested", actor_user_id=user_id, institution_id=institution_id,
            target=str(user_id),
        )


async def withdraw(session: AsyncSession, user_id: int) -> None:
    rows = (await session.scalars(select(DeletionRequest).where(
        DeletionRequest.user_id == user_id, DeletionRequest.status == DeletionStatus.open.value
    ).with_for_update())).all()
    for request in rows:
        request.status, request.decided_at = DeletionStatus.withdrawn.value, _now()
        await record_audit(
            session, "account.deletion_withdrawn", actor_user_id=user_id,
            institution_id=request.institution_id, target=str(user_id),
        )


async def count_open(session: AsyncSession, institution_id: int) -> int:
    return int(await session.scalar(select(func.count(DeletionRequest.id)).where(
        DeletionRequest.institution_id == institution_id, DeletionRequest.status == DeletionStatus.open.value
    )) or 0)


async def list_requests(session: AsyncSession, institution_id: int, status: str) -> dict:
    college = await session.get(Institution, institution_id)
    rows = (await session.execute(
        select(DeletionRequest, User, InstitutionMembership.register_number)
        .join(User, User.id == DeletionRequest.user_id)
        .outerjoin(InstitutionMembership, (InstitutionMembership.user_id == User.id)
                   & (InstitutionMembership.institution_id == institution_id))
        .where(DeletionRequest.institution_id == institution_id, DeletionRequest.status == status)
        .order_by(DeletionRequest.created_at.desc()).limit(200)
    )).all()
    return {
        "records_kept_years": college.records_kept_years,
        "items": [
            {
                "id": r.id, "user_id": u.id, "full_name": u.full_name, "email": u.email,
                "roll_number": number, "status": r.status, "requested_at": r.created_at,
                "decided_at": r.decided_at, "reason": r.reason,
            }
            for r, u, number in rows
        ],
    }


async def set_kept_years(session: AsyncSession, institution_id: int, actor_id: int, years: int | None) -> None:
    college = await session.get(Institution, institution_id)
    previous, college.records_kept_years = college.records_kept_years, years
    await record_audit(
        session, "college.records_kept_changed", actor_user_id=actor_id, institution_id=institution_id,
        detail={"previous": previous, "years": years},
    )


async def _open(session: AsyncSession, institution_id: int, request_id: int) -> DeletionRequest:
    request = await session.scalar(select(DeletionRequest).where(
        DeletionRequest.id == request_id, DeletionRequest.institution_id == institution_id
    ).with_for_update())
    if request is None:
        raise AuthError(NOT_FOUND_MSG, 404)
    if request.status != DeletionStatus.open.value:
        raise AuthError(DECIDED_MSG, 409)
    return request


async def decline(
    session: AsyncSession, institution_id: int, actor_id: int, request_id: int, reason: str
) -> tuple[str | None, str]:
    """Returns the person's email and the college's name, for the notice."""
    request = await _open(session, institution_id, request_id)
    request.status, request.reason = DeletionStatus.declined.value, reason
    request.decided_at, request.decided_by_user_id = _now(), actor_id
    await record_audit(
        session, "account.deletion_declined", actor_user_id=actor_id, institution_id=institution_id,
        target=str(request.user_id), detail={"reason": reason},
    )
    user = await session.get(User, request.user_id)
    return user.email, (await session.get(Institution, institution_id)).name


async def complete(
    session: AsyncSession, institution_id: int, actor_id: int, request_id: int
) -> tuple[bool, str | None, str]:
    """Whether the account itself was emptied, the email it had, the college."""
    request = await _open(session, institution_id, request_id)
    user = await session.get(User, request.user_id, with_for_update=True)
    if await _is_writing(session, user.id):
        raise AuthError(WRITING_MSG, 409)
    await _check_not_last_admin(session, institution_id, user.id)
    email = user.email

    await _leave_college(session, institution_id, user.id)
    elsewhere = await session.scalar(select(InstitutionMembership.id).where(
        InstitutionMembership.user_id == user.id, _in_use()
    ).limit(1))
    erased = elsewhere is None and not await _is_platform(session, user)
    if erased:
        await _empty_account(session, user)

    request.status = DeletionStatus.done.value
    request.decided_at, request.decided_by_user_id = _now(), actor_id
    await record_audit(
        session, "account.deletion_completed", actor_user_id=actor_id, institution_id=institution_id,
        target=str(user.id), detail={"account_emptied": erased},
    )
    return erased, email, (await session.get(Institution, institution_id)).name


async def _check_not_last_admin(session: AsyncSession, institution_id: int, user_id: int) -> None:
    admins = set((await session.scalars(
        select(UserRole.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .join(User, User.id == UserRole.user_id)
        .join(InstitutionMembership, (InstitutionMembership.user_id == User.id)
              & (InstitutionMembership.institution_id == institution_id))
        .where(
            Role.name == RoleName.institution_admin.value,
            or_(UserRole.institution_id == institution_id, UserRole.institution_id.is_(None)),
            User.status == UserStatus.active.value, InstitutionMembership.status == UserStatus.active.value,
        )
    )).all())
    if admins == {user_id}:
        raise AuthError(LAST_ADMIN_MSG, 409)


async def _leave_college(session: AsyncSession, institution_id: int, user_id: int) -> None:
    """Ends every right in the college and deletes what is not a record of it."""
    now = _now()

    def here(model, column):
        return column == user_id, model.institution_id == institution_id

    await session.execute(update(InstitutionMembership).where(
        *here(InstitutionMembership, InstitutionMembership.user_id)
    ).values(status=UserStatus.disabled.value, department_id=None))
    await session.execute(update(CourseRegistration).where(
        *here(CourseRegistration, CourseRegistration.student_user_id), CourseRegistration.status == "active"
    ).values(status="inactive", ended_at=now))
    await session.execute(update(Enrollment).where(
        *here(Enrollment, Enrollment.student_user_id), Enrollment.status == EnrollmentStatus.active.value
    ).values(status=EnrollmentStatus.inactive.value, ended_at=now))
    await session.execute(update(Department).where(
        *here(Department, Department.hod_user_id)
    ).values(hod_user_id=None))
    threads = select(ChatThread.id).where(*here(ChatThread, ChatThread.user_id))
    attempts = select(ExamAttempt.id).where(ExamAttempt.student_user_id == user_id)
    practices = select(PracticeSession.id).where(*here(PracticeSession, PracticeSession.user_id))
    for statement in (
        delete(UserRole).where(*here(UserRole, UserRole.user_id)),
        delete(OfferingFaculty).where(*here(OfferingFaculty, OfferingFaculty.user_id)),
        delete(TeacherAssignment).where(*here(TeacherAssignment, TeacherAssignment.teacher_user_id)),
        delete(StudentAccommodation).where(*here(StudentAccommodation, StudentAccommodation.student_user_id)),
        delete(ChatReport).where(*here(ChatReport, ChatReport.user_id)),
        delete(ChatTurn).where(ChatTurn.thread_id.in_(threads)),
        delete(ChatThread).where(*here(ChatThread, ChatThread.user_id)),
        delete(AttemptIntegrityEvent).where(
            AttemptIntegrityEvent.institution_id == institution_id,
            AttemptIntegrityEvent.attempt_id.in_(attempts),
        ),
        delete(Notification).where(*here(Notification, Notification.user_id)),
        delete(PracticeItem).where(PracticeItem.session_id.in_(practices)),
        delete(PracticeSession).where(*here(PracticeSession, PracticeSession.user_id)),
        delete(PracticeMistake).where(*here(PracticeMistake, PracticeMistake.user_id)),
        delete(QuestionReport).where(*here(QuestionReport, QuestionReport.user_id)),
        delete(PaperImport).where(*here(PaperImport, PaperImport.user_id)),
        # US-131: a check says "Not valid", without a name.
        update(Certificate).where(*here(Certificate, Certificate.user_id)).values(
            ended_reason="account", ended_at=now),
        update(Invitation).where(*here(Invitation, Invitation.accepted_user_id)).values(email=None),
    ):
        await session.execute(statement.execution_options(synchronize_session=False))


async def _empty_account(session: AsyncSession, user: User) -> None:
    user.full_name, user.email = ERASED_NAME, None
    user.hashed_password = await hash_password_async(generate_opaque_token())
    user.status = UserStatus.disabled.value
    user.mfa_enabled, user.totp_secret, user.language, user.last_institution_id = False, None, None, None
    for model in (RefreshToken, PasswordResetToken, MfaRecoveryCode, UserRole, ChatCharge, Notification, PushDevice,
                  SuggestionVote, ExternalIdentity):
        await session.execute(
            delete(model).where(model.user_id == user.id).execution_options(synchronize_session=False)
        )
