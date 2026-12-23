"""Gap #8: absent students in the exam report and the mark sheet data."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import AttemptScore, Course, Exam, ExamAttempt, RoleName

NOW = datetime.now(timezone.utc)


async def _headers(client, email):
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _env(factory, sessionmaker, status="closed", hours=-3):
    """A college-wide exam (all students are aimed at): Bala has two scored
    attempts (4 then 7), Chitra submitted but is not scored, Asha never started."""
    inst = await factory.institution("AB", name="Demo College")
    await factory.user(email="abadmin@example.com", role=RoleName.institution_admin, institution=inst)
    asha = await factory.user(email="asha@example.com", full_name="Asha", role=RoleName.student,
                              institution=inst, register_number="23CS001")
    bala = await factory.user(email="bala@example.com", full_name="Bala", role=RoleName.student,
                              institution=inst, register_number="23CS002")
    chitra = await factory.user(email="chitra@example.com", full_name="Chitra", role=RoleName.student,
                                institution=inst, register_number="23CS003")
    async with sessionmaker() as s:
        course = Course(institution_id=inst.id, name="Operating Systems", code="CS301")
        s.add(course)
        await s.flush()
        exam = Exam(institution_id=inst.id, title="CIA-1", status=status, course_id=course.id, exam_type="CIA-1",
                    num_questions=1, frozen=True, frozen_snapshot={"total_marks": 10},
                    start_at=NOW + timedelta(hours=hours), end_at=NOW + timedelta(hours=hours + 2))
        s.add(exam)
        await s.flush()
        for stu, no, marks in ((bala, 1, 4), (bala, 2, 7), (chitra, 1, None)):
            a = ExamAttempt(exam_id=exam.id, institution_id=inst.id, student_user_id=stu.id, attempt_no=no,
                            status="submitted", snapshot={"questions": []}, deadline_at=NOW, submitted_at=NOW)
            s.add(a)
            await s.flush()
            if marks is not None:
                s.add(AttemptScore(attempt_id=a.id, exam_id=exam.id, institution_id=inst.id, student_user_id=stu.id,
                                   awarded_marks=marks, total_marks=10, breakdown=[]))
        await s.commit()
        return inst, exam, asha


async def test_report_lists_absentees_and_marksheet(client, factory, sessionmaker):
    inst, exam, asha = await _env(factory, sessionmaker)
    h = await _headers(client, "abadmin@example.com")
    r = await client.get(f"/institutions/{inst.id}/exams/{exam.id}/report", headers=h)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["held"] is True
    assert rep["participants"] == 3 and rep["expected"] == 3
    assert rep["absentees"] == [{"student_user_id": asha.id, "student_name": "Asha", "register_number": "23CS001"}]
    ms = rep["marksheet"]
    assert ms["college_name"] == "Demo College" and ms["course_code"] == "CS301"
    assert ms["exam_type"] == "CIA-1" and ms["total_marks"] == 10
    assert [(x["register_number"], x["status"], x["awarded_marks"]) for x in ms["rows"]] == [
        ("23CS001", "absent", None), ("23CS002", "present", 7), ("23CS003", "not_scored", None)]

    csv_text = (await client.get(f"/institutions/{inst.id}/exams/{exam.id}/report.csv", headers=h)).text
    assert "Asha,23CS001,,absent" in csv_text


async def test_before_the_exam_students_are_not_started(client, factory, sessionmaker):
    inst, exam, _ = await _env(factory, sessionmaker, status="scheduled", hours=2)
    h = await _headers(client, "abadmin@example.com")
    rep = (await client.get(f"/institutions/{inst.id}/exams/{exam.id}/report", headers=h)).json()
    assert rep["held"] is False and len(rep["absentees"]) == 1
    csv_text = (await client.get(f"/institutions/{inst.id}/exams/{exam.id}/report.csv", headers=h)).text
    assert "Asha,23CS001,,not_started" in csv_text
