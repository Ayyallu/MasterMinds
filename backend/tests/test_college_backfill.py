"""US-34: the old school-style structure is copied into the college model without loss."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, func, select

from app.college_backfill import LEGACY_PROGRAMME_CODE, UNASSIGNED_YEAR, sync, verify
from app.models import (
    AcademicYear,
    Batch,
    ClassGroup,
    Course,
    CourseOffering,
    CourseRegistration,
    Enrollment,
    EnrollmentStatus,
    Exam,
    GradeLevel,
    OfferingFaculty,
    OfferingSection,
    Programme,
    RoleName,
    Section,
    StudentProfile,
    TeacherAssignment,
    Term,
)


async def _sync(engine):
    async with engine.begin() as conn:
        return await conn.run_sync(sync)


async def _verify(engine):
    async with engine.begin() as conn:
        return await conn.run_sync(verify)


async def _count(sessionmaker, model, *where):
    async with sessionmaker() as s:
        return (await s.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


@pytest.fixture
async def legacy(factory, sessionmaker):
    """Two colleges with the kinds of old data that exist on staging."""
    a = await factory.institution("OLDA")
    b = await factory.institution("OLDB")
    teacher = await factory.user(email="t@a.example.com", role=RoleName.teacher, institution=a)
    s1 = await factory.user(email="s1@a.example.com", role=RoleName.student, institution=a)
    s2 = await factory.user(email="s2@a.example.com", role=RoleName.student, institution=a)
    s3 = await factory.user(email="s3@b.example.com", role=RoleName.student, institution=b)
    async with sessionmaker() as s:
        year = AcademicYear(institution_id=a.id, name="2026-27")
        s.add(year)
        await s.flush()
        term = Term(institution_id=a.id, academic_year_id=year.id, name="Odd")
        g2 = GradeLevel(institution_id=a.id, name="Year 2", kind="college_year", sequence=2)
        course = Course(institution_id=a.id, name="Operating Systems", code="CS301")
        s.add_all([term, g2, course])
        await s.flush()
        cse_a = ClassGroup(institution_id=a.id, name="CSE-A", grade_level_id=g2.id,
                           term_id=term.id, course_id=course.id)
        cse_b = ClassGroup(institution_id=a.id, name="CSE-B", grade_level_id=g2.id)
        misc = ClassGroup(institution_id=a.id, name="Bridge course")  # no year, course or term
        other = ClassGroup(institution_id=b.id, name="MBA-1")
        s.add_all([cse_a, cse_b, misc, other])
        await s.flush()
        s.add_all([
            Enrollment(institution_id=a.id, student_user_id=s1.id, class_group_id=cse_a.id),
            # s2 moved from CSE-A to CSE-B: the old row is kept as history.
            Enrollment(institution_id=a.id, student_user_id=s2.id, class_group_id=cse_a.id,
                       status=EnrollmentStatus.transferred.value,
                       ended_at=datetime(2026, 9, 1, tzinfo=timezone.utc)),
            Enrollment(institution_id=a.id, student_user_id=s2.id, class_group_id=cse_b.id),
            Enrollment(institution_id=b.id, student_user_id=s3.id, class_group_id=other.id),
            TeacherAssignment(institution_id=a.id, teacher_user_id=teacher.id, class_group_id=cse_a.id),
        ])
        exam = Exam(institution_id=a.id, title="CIA-1", class_group_id=cse_a.id)
        s.add(exam)
        await s.commit()
        return {"a": a, "b": b, "teacher": teacher, "s1": s1, "s2": s2, "s3": s3,
                "cse_a": cse_a.id, "cse_b": cse_b.id, "misc": misc.id, "other": other.id,
                "exam": exam.id, "course": course.id, "term": term.id}


async def test_backfill_maps_everything_without_loss(engine, sessionmaker, legacy):
    result = await _sync(engine)
    counts, problems = await _verify(engine)
    assert problems == []
    assert counts["sections"] == counts["course_offerings"] == counts["class_groups"] == 4
    assert counts["course_registrations"] == counts["enrollments"] == 4
    assert counts["offering_faculty"] == 1
    assert result.created["programmes"] == 2  # one legacy programme per college

    async with sessionmaker() as s:
        prog = (await s.execute(select(Programme).where(
            Programme.institution_id == legacy["a"].id))).scalar_one()
        assert prog.is_legacy and prog.code == LEGACY_PROGRAMME_CODE and prog.level == "legacy"
        batches = {b.name for b in (await s.execute(select(Batch).where(
            Batch.programme_id == prog.id))).scalars()}
        assert batches == {"Year 2", UNASSIGNED_YEAR}

        off = (await s.execute(select(CourseOffering).where(
            CourseOffering.legacy_class_group_id == legacy["cse_a"]))).scalar_one()
        assert (off.course_id, off.term_id, off.name) == (legacy["course"], legacy["term"], "CSE-A")
        assert (await s.get(Exam, legacy["exam"])).course_offering_id == off.id

        # The transferred enrolment keeps its status and end date.
        regs = (await s.execute(select(CourseRegistration).where(
            CourseRegistration.student_user_id == legacy["s2"].id))).scalars().all()
        assert sorted(r.status for r in regs) == ["active", "transferred"]

        # s2's profile follows the latest active enrolment (CSE-B).
        prof = (await s.execute(select(StudentProfile).where(
            StudentProfile.user_id == legacy["s2"].id))).scalar_one()
        sec = await s.get(Section, prof.section_id)
        assert sec.legacy_class_group_id == legacy["cse_b"] and prof.legacy_derived
        # Tenancy is kept: college B's section lives in college B.
        other_sec = (await s.execute(select(Section).where(
            Section.legacy_class_group_id == legacy["other"]))).scalar_one()
        assert other_sec.institution_id == legacy["b"].id


async def test_running_again_changes_nothing(engine, legacy):
    await _sync(engine)
    second = await _sync(engine)
    assert second.created == {} and second.updated == {} and second.removed == {}


async def test_resync_picks_up_changes_made_in_the_old_screens(engine, sessionmaker, legacy, factory):
    await _sync(engine)
    s4 = await factory.user(email="s4@a.example.com", role=RoleName.student, institution=legacy["a"])
    async with sessionmaker() as s:
        (await s.get(ClassGroup, legacy["cse_b"])).name = "CSE-B (renamed)"
        s.add(Enrollment(institution_id=legacy["a"].id, student_user_id=s4.id,
                         class_group_id=legacy["cse_b"]))
        enr = (await s.execute(select(Enrollment).where(
            Enrollment.student_user_id == legacy["s1"].id))).scalar_one()
        enr.status = EnrollmentStatus.inactive.value
        await s.execute(delete(TeacherAssignment))
        await s.execute(delete(ClassGroup).where(ClassGroup.id == legacy["misc"]))
        await s.commit()

    result = await _sync(engine)
    counts, problems = await _verify(engine)
    assert problems == []
    assert result.created["course_registrations"] == 1
    assert result.updated["course_registrations"] == 1
    assert result.removed["offering_faculty"] == 1
    assert result.removed["sections"] == result.removed["course_offerings"] == 1
    assert await _count(sessionmaker, Section, Section.name == "CSE-B (renamed)") == 1


async def test_admin_choices_in_the_new_model_are_kept(engine, sessionmaker, legacy):
    await _sync(engine)
    async with sessionmaker() as s:
        prof = (await s.execute(select(StudentProfile).where(
            StudentProfile.user_id == legacy["s2"].id))).scalar_one()
        prof.legacy_derived = False  # an admin re-filed this student
        prof.current_semester = 5
        new_off = CourseOffering(institution_id=legacy["a"].id, name="CS301 Odd 2026")
        s.add(new_off)
        await s.flush()
        (await s.get(Exam, legacy["exam"])).course_offering_id = new_off.id
        await s.commit()
        new_off_id = new_off.id
    async with sessionmaker() as s:
        # Move s2 back in the old screens: the backfill must not undo the admin's profile.
        for e in (await s.execute(select(Enrollment).where(
                Enrollment.student_user_id == legacy["s2"].id))).scalars():
            e.status = "active" if e.class_group_id == legacy["cse_a"] else "transferred"
        await s.commit()

    await _sync(engine)
    async with sessionmaker() as s:
        prof = (await s.execute(select(StudentProfile).where(
            StudentProfile.user_id == legacy["s2"].id))).scalar_one()
        assert prof.current_semester == 5 and not prof.legacy_derived
        assert (await s.get(Section, prof.section_id)).legacy_class_group_id == legacy["cse_b"]
        assert (await s.get(Exam, legacy["exam"])).course_offering_id == new_off_id


async def test_verify_reports_missing_data(engine, sessionmaker, legacy):
    await _sync(engine)
    async with sessionmaker() as s:
        await s.execute(delete(CourseRegistration).where(
            CourseRegistration.student_user_id == legacy["s1"].id))
        await s.execute(delete(OfferingSection))
        await s.commit()
    _, problems = await _verify(engine)
    assert any(p.startswith("enrolment") and "no registration" in p for p in problems)
    assert any("eligible students differ" in p for p in problems)
    assert any("does not teach its section" in p for p in problems)
    # Problems name ids only, never people.
    assert not any("@" in p for p in problems)


async def test_empty_database_is_fine(engine):
    result = await _sync(engine)
    counts, problems = await _verify(engine)
    assert problems == [] and result.created == {}
    assert counts["sections"] == 0


async def test_faculty_already_added_by_an_admin_is_not_duplicated(engine, sessionmaker, legacy):
    await _sync(engine)
    async with sessionmaker() as s:
        await s.execute(delete(OfferingFaculty))
        off = (await s.execute(select(CourseOffering).where(
            CourseOffering.legacy_class_group_id == legacy["cse_a"]))).scalar_one()
        s.add(OfferingFaculty(institution_id=legacy["a"].id, offering_id=off.id,
                              user_id=legacy["teacher"].id))
        await s.commit()
    await _sync(engine)
    assert await _count(sessionmaker, OfferingFaculty) == 1
    _, problems = await _verify(engine)
    assert problems == []
