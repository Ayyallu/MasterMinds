"""US-40: generate for a catalogue course or a typed subject, with instructions."""
from __future__ import annotations

import json
from decimal import Decimal

from sqlalchemy import select

from app.services import generation_queue
from app.ai import nvidia
from app.models import (
    AiModelPrice, Course, CourseOffering, GenerationJob, OfferingFaculty, QuestionVersion, RoleName,
)
from tests.test_ai_nvidia import _reply, nim  # noqa: F401  (fixture)

INSTRUCTION = "application-based, with short scenarios"


async def _login(client, email: str) -> dict:
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _setup(factory, sessionmaker, code="GEN"):
    inst = await factory.institution(code)
    fac = await factory.user(email=f"{code.lower()}_fac@example.com", role=RoleName.teacher, institution=inst)
    await factory.user(email=f"{code.lower()}_other@example.com", role=RoleName.teacher, institution=inst)
    await factory.user(email=f"{code.lower()}_admin@example.com", role=RoleName.institution_admin, institution=inst)
    async with sessionmaker() as s:
        os_course = Course(institution_id=inst.id, code="CS301", name="Operating Systems")
        s.add(os_course)
        await s.flush()
        off = CourseOffering(institution_id=inst.id, course_id=os_course.id, name="CS301 2026 odd")
        s.add(off)
        await s.flush()
        s.add(OfferingFaculty(institution_id=inst.id, offering_id=off.id, user_id=fac.id))
        await s.commit()
        return inst, fac, os_course.id


async def _versions(sessionmaker, job_id: int) -> list[QuestionVersion]:
    async with sessionmaker() as s:
        return list((await s.scalars(select(QuestionVersion).where(QuestionVersion.generation_job_id == job_id))).all())


async def test_generate_for_a_catalogue_course_with_instructions(client, factory, sessionmaker):
    inst, _, course_id = await _setup(factory, sessionmaker)
    h = await _login(client, "gen_fac@example.com")
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "single_mcq", "count": 10, "course_id": course_id, "topics": ["Deadlocks"],
        "instructions": f"  {INSTRUCTION}  "})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["stored_count"] == 10
    versions = await _versions(sessionmaker, job["id"])
    assert len(versions) == 10
    assert {v.status for v in versions} == {"in_review"}
    assert {v.course_id for v in versions} == {course_id}
    assert {v.subject for v in versions} == {"operating systems"}
    assert all("deadlocks" in (v.topics_key or "") for v in versions)
    async with sessionmaker() as s:
        row = await s.get(GenerationJob, job["id"])
    assert row.params["instructions"] == INSTRUCTION and row.params["course"] == "CS301 Operating Systems"


async def test_generate_for_a_free_text_subject(client, factory, sessionmaker):
    inst, _, _ = await _setup(factory, sessionmaker)
    h = await _login(client, "gen_other@example.com")
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "true_false", "count": 5, "subject": "Indian Contract Act", "topics": ["Consideration"]})
    assert r.status_code == 202, r.text
    versions = await _versions(sessionmaker, r.json()["id"])
    assert len(versions) == 5
    assert {v.subject for v in versions} == {"indian contract act"}
    assert {v.course_id for v in versions} == {None}
    assert all("consideration" in (v.topics_key or "") for v in versions)


async def test_instructions_are_limited_to_500_characters(client, factory, sessionmaker):
    inst, _, _ = await _setup(factory, sessionmaker)
    h = await _login(client, "gen_fac@example.com")
    url = f"/institutions/{inst.id}/ai/generate"
    r = await client.post(url, headers=h, json={"question_type": "single_mcq", "count": 1, "instructions": "x" * 501})
    assert r.status_code == 422 and "Instructions can be up to 500 characters" in r.text
    async with sessionmaker() as s:
        assert (await s.scalars(select(GenerationJob))).all() == []
    r = await client.post(url, headers=h, json={"question_type": "single_mcq", "count": 1, "instructions": "y" * 500})
    assert r.status_code == 202


async def test_faculty_may_only_pick_a_course_they_teach(client, factory, sessionmaker):
    inst, _, course_id = await _setup(factory, sessionmaker)
    other_inst, _, other_course = await _setup(factory, sessionmaker, "OTG")
    url = f"/institutions/{inst.id}/ai/generate"
    body = {"question_type": "single_mcq", "count": 1, "course_id": course_id}
    r = await client.post(url, headers=await _login(client, "gen_other@example.com"), json=body)
    assert r.status_code == 422 and r.json()["detail"] == "Choose a course you teach"
    r = await client.post(url, headers=await _login(client, "gen_admin@example.com"), json=body)
    assert r.status_code == 202  # College Admins may pick any course of the college
    r = await client.post(url, headers=await _login(client, "gen_fac@example.com"),
                          json={**body, "course_id": other_course})
    assert r.status_code == 422 and r.json()["detail"] == "Choose a course of this college"


async def test_prompt_carries_course_and_instructions_but_no_student_data(
        client, factory, sessionmaker, monkeypatch, nim):  # noqa: F811
    state, calls = nim
    inst, _, course_id = await _setup(factory, sessionmaker)
    await factory.user(email="zed.student@example.com", role=RoleName.student, institution=inst,
                       register_number="21CS999", full_name="Zed Studentname")
    async with sessionmaker() as s:
        s.add(AiModelPrice(provider="nvidia", model="test/model", input_inr_per_million=Decimal("1"),
                           output_inr_per_million=Decimal("1")))
        await s.commit()
    question = {"questions": [{"text": "Which condition is necessary for deadlock?",
                               "options": [{"text": "Mutual exclusion", "is_correct": True},
                                           {"text": "Paging", "is_correct": False}]}]}
    state["handler"] = lambda req, body: _reply(json.dumps(question))
    monkeypatch.setattr(generation_queue, "get_provider", lambda: nvidia.NvidiaNimProvider())
    h = await _login(client, "gen_fac@example.com")
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "single_mcq", "count": 1, "course_id": course_id, "topics": ["Deadlocks"],
        "instructions": INSTRUCTION})
    assert r.status_code == 202, r.text
    sent = json.dumps(calls)
    assert "Course: CS301 Operating Systems." in sent
    assert f"<<<{INSTRUCTION}>>>" in sent
    for private in ("Zed", "Studentname", "21CS999", "zed.student", "gen_fac@example.com"):
        assert private not in sent
