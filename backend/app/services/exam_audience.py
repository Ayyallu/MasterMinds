"""Who an exam reaches (students) and who may work on it (faculty). US-32.

An exam targets a course offering. Students see it when they hold an active
registration in that offering; faculty work on it when they teach the
offering. Exams created before US-32 were aimed at a class group; the US-34
backfill points them at that group's offering, and as a fallback the old
class-group enrolment / teacher assignment still counts so they keep reaching
the same people even if the sync has not been re-run.

US-108: a supplementary exam (``original_exam_id`` set) reaches the students
its original exam was aimed at who were absent from it (no submitted attempt)
or whose best scored attempt is below the pass mark. A submitted attempt not
scored yet does not count as below: that student is invited once it is scored.
An attempt whose written answers still need marking (US-11) has only a
provisional score, so it counts as not scored yet until marking is complete.
The rule is worked out live, so a score correction moves a student in or out.
"""
from __future__ import annotations

from sqlalchemy import String, and_, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import aliased
from sqlalchemy.sql.functions import FunctionElement

from app.models import (
    DESCRIPTIVE_TYPES,
    AttemptAnswer,
    AttemptScore,
    AttemptStatus,
    CourseRegistration,
    Enrollment,
    EnrollmentStatus,
    Exam,
    ExamAttempt,
    OfferingFaculty,
    QuestionVersion,
    TeacherAssignment,
)

ACTIVE = "active"
# An attempt the student finished (as in internal marks); anything else is absent.
DONE = (AttemptStatus.submitted.value, AttemptStatus.expired.value)
# Python's str.strip() whitespace, so a blank answer reads the same here as in
# scoring_service.answer_text (US-11).
_SPACES = "".join(chr(c) for c in range(0x3001) if chr(c).isspace())


class _strip(FunctionElement):
    """``_strip(text, chars)``: text without the given characters at either end."""
    type = String()
    name = "strip"
    inherit_cache = True


@compiles(_strip)
def _strip_sqlite(element, compiler, **kw):
    return f"trim({compiler.process(element.clauses, **kw)})"


@compiles(_strip, "postgresql")
def _strip_postgresql(element, compiler, **kw):
    return f"btrim({compiler.process(element.clauses, **kw)})"


def needs_marking(attempt_id):
    """US-11: the attempt has a written short-answer or essay answer without a
    staff mark (as scoring_service.unmarked_by_attempt), so its score is
    provisional."""
    written = AttemptAnswer.answer["text"].as_string()
    return select(AttemptAnswer.id).join(
        QuestionVersion, QuestionVersion.id == AttemptAnswer.question_version_id
    ).where(
        AttemptAnswer.attempt_id == attempt_id,
        QuestionVersion.type.in_(DESCRIPTIVE_TYPES),
        AttemptAnswer.marks_awarded.is_(None),
        _strip(written, literal(_SPACES)) != "",
    ).exists()


async def student_can_take(session: AsyncSession, exam: Exam, student_user_id: int) -> bool:
    """True when the exam is aimed at this student (membership is checked elsewhere)."""
    if exam.original_exam_id is not None:
        original = await session.get(Exam, exam.original_exam_id)
        if original is None or original.original_exam_id is not None:
            return False
        if not await _aimed_at(session, original, student_user_id):
            return False
        best = await session.scalar(
            select(func.max(AttemptScore.awarded_marks))
            .join(ExamAttempt, ExamAttempt.id == AttemptScore.attempt_id)
            .where(ExamAttempt.exam_id == original.id,
                   ExamAttempt.student_user_id == student_user_id,
                   ExamAttempt.status.in_(DONE),
                   ~needs_marking(ExamAttempt.id))
        )
        if best is not None:
            return exam.pass_mark is not None and best < exam.pass_mark
        finished = await session.scalar(
            select(ExamAttempt.id).where(
                ExamAttempt.exam_id == original.id,
                ExamAttempt.student_user_id == student_user_id,
                ExamAttempt.status.in_(DONE),
            ).limit(1)
        )
        return finished is None
    return await _aimed_at(session, exam, student_user_id)


async def _aimed_at(session: AsyncSession, exam: Exam, student_user_id: int) -> bool:
    """The offering / class-group / college-wide rule of a regular exam."""
    if exam.course_offering_id is None and exam.class_group_id is None:
        return True  # institution-wide exam (unchanged behaviour)
    if exam.course_offering_id is not None:
        reg = await session.scalar(
            select(CourseRegistration.id).where(
                CourseRegistration.offering_id == exam.course_offering_id,
                CourseRegistration.student_user_id == student_user_id,
                CourseRegistration.status == ACTIVE,
            ).limit(1)
        )
        if reg is not None:
            return True
    if exam.class_group_id is not None:
        enr = await session.scalar(
            select(Enrollment.id).where(
                Enrollment.student_user_id == student_user_id,
                Enrollment.institution_id == exam.institution_id,
                Enrollment.class_group_id == exam.class_group_id,
                Enrollment.status == EnrollmentStatus.active.value,
            ).limit(1)
        )
        if enr is not None:
            return True
    return False


def student_exam_filter(student_user_id: int):
    """``student_can_take`` as a WHERE clause on Exam; keep the two the same."""
    original = aliased(Exam)
    done = select(ExamAttempt.id).where(
        ExamAttempt.exam_id == Exam.original_exam_id,
        ExamAttempt.student_user_id == student_user_id,
        ExamAttempt.status.in_(DONE),
    )
    scored = (
        select(AttemptScore.id)
        .join(ExamAttempt, ExamAttempt.id == AttemptScore.attempt_id)
        .where(
            ExamAttempt.exam_id == Exam.original_exam_id,
            ExamAttempt.student_user_id == student_user_id,
            ExamAttempt.status.in_(DONE),
            ~needs_marking(ExamAttempt.id),
        )
    )
    passed = scored.where(or_(Exam.pass_mark.is_(None), AttemptScore.awarded_marks >= Exam.pass_mark))
    aimed_original = select(original.id).where(
        original.id == Exam.original_exam_id,
        original.original_exam_id.is_(None),
        _aimed_clause(original, student_user_id),
    ).exists()
    second_chance = or_(~done.exists(), and_(scored.exists(), ~passed.exists()))
    return or_(
        and_(Exam.original_exam_id.is_(None), _aimed_clause(Exam, student_user_id)),
        and_(Exam.original_exam_id.is_not(None), aimed_original, second_chance),
    )


def _aimed_clause(exam, student_user_id: int):
    """``_aimed_at`` as a WHERE clause on ``exam`` (Exam or an alias of it)."""
    registered = select(CourseRegistration.id).where(
        CourseRegistration.offering_id == exam.course_offering_id,
        CourseRegistration.student_user_id == student_user_id,
        CourseRegistration.status == ACTIVE,
    ).exists()
    enrolled = select(Enrollment.id).where(
        Enrollment.student_user_id == student_user_id,
        Enrollment.institution_id == exam.institution_id,
        Enrollment.class_group_id == exam.class_group_id,
        Enrollment.status == EnrollmentStatus.active.value,
    ).exists()
    college_wide = and_(exam.course_offering_id.is_(None), exam.class_group_id.is_(None))
    return or_(college_wide, registered, enrolled)


async def faculty_teaches(
    session: AsyncSession,
    institution_id: int,
    user_id: int,
    offering_id: int | None,
    class_group_id: int | None,
) -> bool:
    """True when the faculty member teaches the offering (or the legacy class group)."""
    if offering_id is not None:
        hit = await session.scalar(
            select(OfferingFaculty.id).where(
                OfferingFaculty.institution_id == institution_id,
                OfferingFaculty.offering_id == offering_id,
                OfferingFaculty.user_id == user_id,
            ).limit(1)
        )
        if hit is not None:
            return True
    if class_group_id is not None:
        hit = await session.scalar(
            select(TeacherAssignment.id).where(
                TeacherAssignment.institution_id == institution_id,
                TeacherAssignment.teacher_user_id == user_id,
                TeacherAssignment.class_group_id == class_group_id,
            ).limit(1)
        )
        if hit is not None:
            return True
    return False


def faculty_exam_filter(institution_id: int, user_id: int):
    """WHERE clause for the exams a faculty member may list."""
    offerings = select(OfferingFaculty.offering_id).where(
        OfferingFaculty.institution_id == institution_id,
        OfferingFaculty.user_id == user_id,
    )
    groups = select(TeacherAssignment.class_group_id).where(
        TeacherAssignment.institution_id == institution_id,
        TeacherAssignment.teacher_user_id == user_id,
    )
    return or_(
        Exam.created_by_user_id == user_id,
        Exam.course_offering_id.in_(offerings),
        Exam.class_group_id.in_(groups),
    )
