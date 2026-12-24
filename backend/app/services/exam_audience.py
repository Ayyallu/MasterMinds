"""Who an exam reaches (students) and who may work on it (faculty). US-32.

An exam targets a course offering. Students see it when they hold an active
registration in that offering; faculty work on it when they teach the
offering. Exams created before US-32 were aimed at a class group; the US-34
backfill points them at that group's offering, and as a fallback the old
class-group enrolment / teacher assignment still counts so they keep reaching
the same people even if the sync has not been re-run.
"""
from __future__ import annotations

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CourseRegistration,
    Enrollment,
    EnrollmentStatus,
    Exam,
    OfferingFaculty,
    TeacherAssignment,
)

ACTIVE = "active"


async def student_can_take(session: AsyncSession, exam: Exam, student_user_id: int) -> bool:
    """True when the exam is aimed at this student (membership is checked elsewhere)."""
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
    registered = select(CourseRegistration.id).where(
        CourseRegistration.offering_id == Exam.course_offering_id,
        CourseRegistration.student_user_id == student_user_id,
        CourseRegistration.status == ACTIVE,
    ).exists()
    enrolled = select(Enrollment.id).where(
        Enrollment.student_user_id == student_user_id,
        Enrollment.institution_id == Exam.institution_id,
        Enrollment.class_group_id == Exam.class_group_id,
        Enrollment.status == EnrollmentStatus.active.value,
    ).exists()
    college_wide = and_(Exam.course_offering_id.is_(None), Exam.class_group_id.is_(None))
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
