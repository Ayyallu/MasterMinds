"""Gap #4: item analysis and CO / Bloom's attainment report."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import (
    AttemptAnswer, AttemptScore, Course, CourseOutcome, Exam, ExamAttempt, ExamQuestion,
    Question, QuestionOption, QuestionStatus, QuestionVersion, RoleName,
)

NOW = datetime.now(timezone.utc)


async def _headers(client, email):
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _env(factory, sessionmaker, status="closed", hours=-3, count=12):
    """12 students, 3 single-answer questions with options a (key), b, c.

    Q1 (CO1, apply, 10 marks): students 0-5 right, 6-11 pick b.
    Q2 (CO2, remember, 1 mark): everyone right.
    Q3 (no tags, 1 mark): only students 6-11 right (the weaker half).
    Student 0 also has a worse second attempt, which must be ignored.
    """
    inst = await factory.institution("IA")
    await factory.user(email="iaadmin@example.com", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="iafac@example.com", role=RoleName.teacher, institution=inst)
    await factory.user(email="iastu@example.com", role=RoleName.student, institution=inst)
    students = [
        await factory.user(email=f"ias{i}@example.com", role=RoleName.student, institution=inst)
        for i in range(count)
    ]
    async with sessionmaker() as s:
        course = Course(institution_id=inst.id, name="Operating Systems", code="CS301")
        s.add(course)
        await s.flush()
        cos = [CourseOutcome(institution_id=inst.id, course_id=course.id, code=c, description=f"Outcome {c}")
               for c in ("CO1", "CO2", "CO3")]
        s.add_all(cos)
        await s.flush()
        specs = [(10, cos[0].id, "apply"), (1, cos[1].id, "remember"), (1, None, None)]
        versions, keys, wrong = [], [], []
        for i, (marks, co_id, bloom) in enumerate(specs):
            q = Question(institution_id=inst.id, is_global=False)
            s.add(q)
            await s.flush()
            v = QuestionVersion(question_id=q.id, version_no=1, type="single_mcq", text=f"Question {i + 1}",
                                difficulty="easy", marks=marks, status=QuestionStatus.approved.value,
                                co_id=co_id, bloom_level=bloom, course_id=course.id,
                                topics_key=(",deadlock,", ",deadlock,paging,", None)[i])
            s.add(v)
            await s.flush()
            opts = [QuestionOption(question_version_id=v.id, text=t, is_correct=(t == "a"), order_index=n)
                    for n, t in enumerate("abc")]
            s.add_all(opts)
            await s.flush()
            versions.append(v)
            keys.append(opts[0].id)
            wrong.append(opts[1].id)
        exam = Exam(institution_id=inst.id, title="CIA-1", status=status, course_id=course.id,
                    num_questions=3, frozen=True, start_at=NOW + timedelta(hours=hours),
                    end_at=NOW + timedelta(hours=hours + 2))
        s.add(exam)
        await s.flush()
        for n, v in enumerate(versions):
            s.add(ExamQuestion(exam_id=exam.id, question_version_id=v.id, order_index=n))

        def right(i, q):
            return {0: i < count // 2, 1: True, 2: i >= count // 2}[q]

        async def attempt(stu, no, rights):
            snap = {"questions": [{"version_id": v.id, "marks": v.marks, "type": "single_mcq"} for v in versions],
                    "marking": {"negative_marking": False}}
            a = ExamAttempt(exam_id=exam.id, institution_id=inst.id, student_user_id=stu.id, attempt_no=no,
                            status="submitted", snapshot=snap, deadline_at=NOW, submitted_at=NOW)
            s.add(a)
            await s.flush()
            lines = []
            for q, v in enumerate(versions):
                ok = rights[q]
                s.add(AttemptAnswer(attempt_id=a.id, question_version_id=v.id,
                                    answer={"selected_option_ids": [keys[q] if ok else wrong[q]]}))
                lines.append({"version_id": v.id, "marks": v.marks, "awarded": v.marks if ok else 0,
                              "correct": ok, "answered": True})
            s.add(AttemptScore(attempt_id=a.id, exam_id=exam.id, institution_id=inst.id, student_user_id=stu.id,
                               total_marks=12, awarded_marks=sum(x["awarded"] for x in lines), breakdown=lines))

        for i, stu in enumerate(students):
            await attempt(stu, 1, [right(i, q) for q in range(3)])
        await attempt(students[0], 2, [False, False, False])
        await s.commit()
        return inst, exam.id


async def test_item_analysis_and_co_attainment(client, factory, sessionmaker):
    inst, eid = await _env(factory, sessionmaker)
    admin = await _headers(client, "iaadmin@example.com")
    r = await client.get(f"/institutions/{inst.id}/exams/{eid}/analysis", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["students"] == 12 and body["discrimination_available"] is True
    q1, q2, q3 = body["items"]
    assert (q1["facility"], q1["discrimination"]) == (0.5, 1.0)
    assert q1["co_code"] == "CO1" and q1["bloom_level"] == "apply"
    assert "unused_distractor" in q1["flags"]  # option c never chosen
    assert [o["chosen"] for o in q1["options"]] == [6, 6, 0]
    assert q1["options"][0]["is_correct"] is True
    assert q2["facility"] == 1.0 and "too_easy" in q2["flags"]
    assert q3["discrimination"] == -1.0 and "negative_discrimination" in q3["flags"]

    by_co = {r["code"]: r for r in body["by_co"]}
    assert by_co["CO1"]["attainment_percent"] == 50.0 and by_co["CO1"]["students_at_target"] == 6
    assert by_co["CO2"]["attainment_percent"] == 100.0
    assert by_co["CO3"]["questions"] == 0 and by_co["CO3"]["attainment_percent"] is None
    assert by_co[None]["questions"] == 1 and by_co[None]["attainment_percent"] == 50.0
    assert [b["level"] for b in body["by_bloom"]] == ["remember", "apply", None]

    # A higher target lowers attainment only where students sit between the two.
    strict = await client.get(f"/institutions/{inst.id}/exams/{eid}/analysis?target=100", headers=admin)
    assert {r["code"]: r["attainment_percent"] for r in strict.json()["by_co"]}["CO1"] == 50.0

    csv = await client.get(f"/institutions/{inst.id}/exams/{eid}/analysis.csv", headers=admin)
    assert csv.status_code == 200
    assert csv.text.startswith("no,question,type,co,bloom_level")
    assert "CO1,Outcome CO1,1,10,12,50.0,6,50.0" in csv.text


async def test_topics_weakest_first(client, factory, sessionmaker):
    """US-10: a question with two topics counts in both."""
    inst, eid = await _env(factory, sessionmaker)
    admin = await _headers(client, "iaadmin@example.com")
    base = f"/institutions/{inst.id}/exams/{eid}/analysis"
    rows = (await client.get(base, headers=admin)).json()["by_topic"]
    assert [(r["topic"], r["questions"], r["average_percent"]) for r in rows] == [
        ("deadlock", 2, 54.5), ("paging", 1, 100.0), (None, 1, 50.0)]  # (6 x 100 + 6 x 1/11) / 12
    csv = (await client.get(f"{base}.csv", headers=admin)).text
    assert "topic,questions,marks" in csv and "deadlock,2,11,12,54.5,6,50.0" in csv


async def test_a_class_of_six_is_compared_in_thirds(client, factory, sessionmaker):
    inst, eid = await _env(factory, sessionmaker, count=6)
    admin = await _headers(client, "iaadmin@example.com")
    body = (await client.get(f"/institutions/{inst.id}/exams/{eid}/analysis", headers=admin)).json()
    assert body["discrimination_available"] and body["min_students_for_discrimination"] == 5
    q1, q2, q3 = body["items"]
    assert (q1["discrimination"], q3["discrimination"]) == (1.0, -1.0)
    assert "negative_discrimination" in q3["flags"]
    # Everyone right: no difference, which says nothing in so small a class.
    assert q2["discrimination"] == 0.0 and q2["flags"] == ["too_easy"]


async def test_four_students_are_too_few(client, factory, sessionmaker):
    inst, eid = await _env(factory, sessionmaker, count=4)
    admin = await _headers(client, "iaadmin@example.com")
    body = (await client.get(f"/institutions/{inst.id}/exams/{eid}/analysis", headers=admin)).json()
    assert body["discrimination_available"] is False
    assert all(i["discrimination"] is None for i in body["items"])


async def test_item_analysis_access_and_timing(client, factory, sessionmaker):
    inst, eid = await _env(factory, sessionmaker, status="scheduled", hours=1)
    admin = await _headers(client, "iaadmin@example.com")
    r = await client.get(f"/institutions/{inst.id}/exams/{eid}/analysis", headers=admin)
    assert r.status_code == 409
    assert r.json()["detail"] == "Item analysis is available once the exam has closed"

    fac = await _headers(client, "iafac@example.com")
    r = await client.get(f"/institutions/{inst.id}/exams/{eid}/analysis", headers=fac)
    assert r.status_code == 403  # does not teach the exam's offering
    stu = await _headers(client, "iastu@example.com")
    r = await client.get(f"/institutions/{inst.id}/exams/{eid}/analysis", headers=stu)
    assert r.status_code == 403  # students never see option keys
    other = await factory.institution("IB")
    r = await client.get(f"/institutions/{other.id}/exams/{eid}/analysis", headers=admin)
    assert r.status_code in (403, 404)
