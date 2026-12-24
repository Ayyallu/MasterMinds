"""US-61: turning the chatbot on and choosing what it may read."""
from __future__ import annotations

import os

import pytest
from sqlalchemy import select, text

from app.config import get_settings
from app.models import AuditEvent, Course, CourseOffering, CourseRegistration, Department, Document, RoleName
from app.services import chat_service
from tests.test_ai_generic_generation import _login
from tests.test_syllabus import _upload, _uploaded, storage_root  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def _available(monkeypatch):
    monkeypatch.setattr(get_settings(), "chat_enabled", True)


async def _student(factory, sessionmaker, inst, course_id, code, status="active"):
    stu = await factory.user(email=f"{code}_stu@example.com", role=RoleName.student, institution=inst)
    async with sessionmaker() as s:
        off = await s.scalar(select(CourseOffering).where(CourseOffering.course_id == course_id))
        s.add(CourseRegistration(institution_id=inst.id, offering_id=off.id, student_user_id=stu.id, status=status))
        await s.commit()
    return stu


async def _world(client, factory, sessionmaker, code="CHA"):
    inst, course_id, fac, doc = await _uploaded(client, factory, sessionmaker, code)
    await _student(factory, sessionmaker, inst, course_id, code.lower())
    admin = await _login(client, f"{code.lower()}_admin@example.com")
    stu = await _login(client, f"{code.lower()}_stu@example.com")
    share = f"/institutions/{inst.id}/courses/{course_id}/syllabus/{doc['id']}/sharing"
    return inst, course_id, doc, {"fac": fac, "admin": admin, "stu": stu}, share


async def _seen(client, inst, h):
    r = await client.get(f"/student/chat?institution_id={inst.id}", headers=h)
    assert r.status_code == 200, r.text
    return {k: v for k, v in r.json().items() if k in ("enabled", "courses")}  # limits: test_chat_limits


async def _turn(client, inst, h, on=True):
    return await client.put(f"/institutions/{inst.id}/chat/settings", json={"enabled": on}, headers=h)


YES = {"shared": True, "no_exam_questions": True}
OFF = {"enabled": False, "courses": []}


async def test_off_by_default_then_on_for_courses_with_shared_material(client, factory, sessionmaker, storage_root):  # noqa: F811
    inst, course_id, doc, h, share = await _world(client, factory, sessionmaker)
    assert await _seen(client, inst, h["stu"]) == OFF
    r = await client.put(share, json=YES, headers=h["fac"])
    assert r.status_code == 200 and r.json()["shared_with_students"] is True
    assert await _seen(client, inst, h["stu"]) == OFF  # shared, but the college has not turned it on
    r = await _turn(client, inst, h["admin"])
    course = {"id": course_id, "code": "CS301", "name": "Operating Systems"}
    out = r.json()
    assert (out["available"], out["enabled"], out["courses"]) == (True, True, [{**course, "documents": 1}])
    seen = {**course, "locked": False, "locked_until": None}
    assert await _seen(client, inst, h["stu"]) == {"enabled": True, "courses": [seen]}

    r = await client.put(share, json={"shared": False}, headers=h["fac"])
    assert r.json()["shared_with_students"] is False
    assert await _seen(client, inst, h["stu"]) == {"enabled": True, "courses": []}
    async with sessionmaker() as s:
        assert await chat_service.shared_document_ids(s, inst.id, course_id) == []
        row = await s.get(Document, doc["id"])
        assert row.shared_at is None and row.shared_by_user_id is None
    assert (await _turn(client, inst, h["admin"], False)).json()["enabled"] is False
    assert await _seen(client, inst, h["stu"]) == OFF


async def test_deleting_a_shared_document_stops_its_use(client, factory, sessionmaker, storage_root):  # noqa: F811
    inst, course_id, doc, h, share = await _world(client, factory, sessionmaker)
    await _turn(client, inst, h["admin"])
    await client.put(share, json=YES, headers=h["admin"])
    async with sessionmaker() as s:
        assert await chat_service.shared_document_ids(s, inst.id, course_id) == [doc["id"]]
    assert (await client.delete(share.removesuffix("/sharing"), headers=h["fac"])).status_code == 204
    assert (await _seen(client, inst, h["stu"]))["courses"] == []


async def test_sharing_needs_the_confirmation_and_readable_text(client, factory, sessionmaker, storage_root):  # noqa: F811
    inst, course_id, doc, h, share = await _world(client, factory, sessionmaker)
    r = await client.put(share, json={"shared": True}, headers=h["fac"])
    assert r.status_code == 422 and "no exam questions" in r.json()["detail"]
    async with sessionmaker() as s:
        (await s.get(Document, doc["id"])).text_status = "no_text"
        await s.commit()
    r = await client.put(share, json=YES, headers=h["fac"])
    assert r.status_code == 409 and "no readable text" in r.json()["detail"]
    listed = await client.get(share.rsplit("/", 2)[0], headers=h["fac"])
    assert listed.json()["documents"][0]["shared_with_students"] is False


async def test_only_people_of_the_course_may_share(client, factory, sessionmaker, storage_root):  # noqa: F811
    inst, course_id, doc, h, share = await _world(client, factory, sessionmaker)
    other = await _login(client, "cha_other@example.com")
    for who in (other, h["stu"]):
        assert (await client.put(share, json=YES, headers=who)).status_code == 403
    inst2, course2, h2, doc2 = await _uploaded(client, factory, sessionmaker, "CHB")
    assert (await client.put(share, json=YES, headers=h2)).status_code == 403
    crossed = f"/institutions/{inst2.id}/courses/{course2}/syllabus/{doc['id']}/sharing"
    assert (await client.put(crossed, json=YES, headers=h2)).status_code == 404
    async with sessionmaker() as s:
        assert (await s.get(Document, doc["id"])).shared_with_students is False
        # The Head of the course's department may.
        hod = await factory.user(email="cha_hod@example.com", role=RoleName.teacher, institution=inst)
        dept = Department(institution_id=inst.id, name="CSE", hod_user_id=hod.id)
        s.add(dept)
        await s.flush()
        (await s.get(Course, course_id)).department_id = dept.id
        await s.commit()
    assert (await client.put(share, json=YES, headers=await _login(client, "cha_hod@example.com"))).status_code == 200


async def test_only_the_college_admin_turns_it_on(client, factory, sessionmaker, storage_root):  # noqa: F811
    inst, _, _, h, _ = await _world(client, factory, sessionmaker)
    await _uploaded(client, factory, sessionmaker, "CHB")
    for who in (h["fac"], h["stu"], await _login(client, "chb_admin@example.com")):
        assert (await _turn(client, inst, who)).status_code == 403
        assert (await client.get(f"/institutions/{inst.id}/chat/settings", headers=who)).status_code == 403
    assert (await client.get(f"/student/chat?institution_id={inst.id}", headers=h["fac"])).status_code == 403


async def test_colleges_and_registrations_stay_separate(client, factory, sessionmaker, storage_root):  # noqa: F811
    inst, course_id, _, h, share = await _world(client, factory, sessionmaker)
    inst2, course2, _, h2, _ = await _world(client, factory, sessionmaker, "CHB")
    await client.put(share, json=YES, headers=h["fac"])
    await _turn(client, inst, h["admin"])
    assert (await client.get(f"/student/chat?institution_id={inst.id}", headers=h2["stu"])).status_code == 403
    assert await _seen(client, inst2, h2["stu"]) == OFF  # turning on one college does nothing in another
    await _turn(client, inst2, h2["admin"])
    assert (await _seen(client, inst2, h2["stu"]))["courses"] == []
    await _student(factory, sessionmaker, inst, course_id, "left", status="inactive")
    assert (await _seen(client, inst, await _login(client, "left_stu@example.com")))["courses"] == []
    await factory.user(email="none_stu@example.com", role=RoleName.student, institution=inst)
    assert (await _seen(client, inst, await _login(client, "none_stu@example.com")))["courses"] == []


async def test_changes_are_audited_once(client, factory, sessionmaker, storage_root):  # noqa: F811
    inst, _, _, h, share = await _world(client, factory, sessionmaker)
    for _ in range(2):
        await _turn(client, inst, h["admin"])
        await client.put(share, json=YES, headers=h["fac"])
    await client.put(share, json={"shared": False}, headers=h["fac"])
    await _turn(client, inst, h["admin"], False)
    async with sessionmaker() as s:
        kinds = [e.event_type for e in (await s.scalars(select(AuditEvent).order_by(AuditEvent.id)))
                 if e.event_type.startswith(("chat.", "syllabus.shared", "syllabus.unshared"))]
    assert kinds == ["chat.turned_on", "syllabus.shared", "syllabus.unshared", "chat.turned_off"]


async def test_the_server_switch_hides_everything(client, factory, sessionmaker, storage_root, monkeypatch):  # noqa: F811
    inst, _, _, h, share = await _world(client, factory, sessionmaker)
    await _turn(client, inst, h["admin"])
    await client.put(share, json=YES, headers=h["fac"])
    assert (await client.get("/auth/me", headers=h["fac"])).json()["chat_available"] is True
    monkeypatch.setattr(get_settings(), "chat_enabled", False)
    assert (await client.get("/auth/me", headers=h["fac"])).json()["chat_available"] is False
    assert await _seen(client, inst, h["stu"]) == OFF
    assert (await client.put(share, json=YES, headers=h["fac"])).status_code == 404
    assert (await _turn(client, inst, h["admin"])).status_code == 404


@pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")
async def test_migrated_search_column_matches_the_code():
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.services.chat_search import SEARCH_COLUMN

    engine = create_async_engine(os.environ["PG_TEST_DATABASE_URL"])
    definition = text(
        "SELECT pg_get_expr(d.adbin, d.adrelid) FROM pg_attribute a "
        "JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
        "WHERE a.attrelid = to_regclass(:t) AND a.attname = 'search'"
    )
    async with engine.connect() as conn:
        migrated = await conn.scalar(definition, {"t": "public.document_sections"})
        await conn.execute(text(f"CREATE TEMPORARY TABLE probe (label varchar(120), text text, {SEARCH_COLUMN})"))
        wanted = await conn.scalar(definition, {"t": "pg_temp.probe"})
        await conn.rollback()
    await engine.dispose()
    assert migrated and migrated == wanted
