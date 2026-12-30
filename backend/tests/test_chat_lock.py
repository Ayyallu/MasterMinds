"""US-62: the chatbot is locked while the student has an exam (ADR-0006)."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import (
    ClassGroup, Course, CourseOffering, CourseRegistration, Enrollment, Exam, ExamAttempt, Institution, User,
)
from app.services import chat_lock_service, chat_service
from app.services.auth_service import AuthError
from app.services.chat_lock_service import ChatLocked, current_lock, require_open
from app.services.exam_audience import student_can_take, student_exam_filter
from tests.test_chat_sharing import YES, _seen, _turn, _world, storage_root  # noqa: F401  (fixture)
from tests.test_scoring import _approved_mcq

NOW = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)


def at(minutes: int) -> datetime:
    return NOW + timedelta(minutes=minutes)


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    """Freeze the lock's clock at NOW; tests move it with clock.now."""
    clock = SimpleNamespace(now=NOW)

    class Fake(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.now

    monkeypatch.setattr(chat_lock_service, "datetime", Fake)
    return clock


class World:
    """Ann studies OS and DB in college A, and Law in college B. Bob studies only DB in A."""

    def __init__(self, s):
        self.s = s

    async def add(self, row):
        self.s.add(row)
        await self.s.flush()
        return row

    async def build(self):
        self.a = await self.add(Institution(name="Lock A", code="LOCKA", status="active"))
        self.b = await self.add(Institution(name="Lock B", code="LOCKB", status="active"))
        self.ann = await self._student("ann", self.a, self.b)
        self.bob = await self._student("bob", self.a)
        self.os, self.os_off = await self._course(self.a, "OS", self.ann)
        self.db, self.db_off = await self._course(self.a, "DB", self.ann, self.bob)
        self.law, self.law_off = await self._course(self.b, "LAW", self.ann)
        return self

    async def _student(self, name, *colleges):
        u = await self.add(User(full_name=name, email=f"{name}.lock@example.com", hashed_password="x", status="active"))
        return SimpleNamespace(id=u.id, roles_by_institution={c.id: ["student"] for c in colleges})

    async def _course(self, inst, code, *students):
        course = await self.add(Course(institution_id=inst.id, code=code, name=code))
        off = await self.add(CourseOffering(institution_id=inst.id, course_id=course.id, name=code))
        for stu in students:
            await self.add(CourseRegistration(institution_id=inst.id, offering_id=off.id,
                                              student_user_id=stu.id, status="active"))
        return course.id, off.id

    async def exam(self, inst, offering=None, *, start=-10, end=50, status="live", **more):
        return await self.add(Exam(
            institution_id=inst.id, title="E", status=status, course_offering_id=offering,
            start_at=None if start is None else at(start), end_at=None if end is None else at(end), **more))

    async def attempt(self, exam, stu, *, deadline=30, status="in_progress"):
        return await self.add(ExamAttempt(
            exam_id=exam.id, institution_id=exam.institution_id, student_user_id=stu.id, attempt_no=1,
            status=status, snapshot={}, started_at=at(-10), deadline_at=at(deadline)))

    async def locked(self, stu):
        lock = await current_lock(self.s, stu)
        return {n for n, c in (("os", self.os), ("db", self.db), ("law", self.law)) if lock.of(c)[0]}


ALL = {"os", "db", "law"}


@pytest.fixture
async def w(sessionmaker):
    async with sessionmaker() as s:
        yield await World(s).build()


async def test_the_exams_course_is_locked_for_its_window(w, _clock):
    assert await w.locked(w.ann) == set()
    exam = await w.exam(w.a, w.os_off)
    assert await w.locked(w.ann) == {"os"}  # not started yet
    assert await w.locked(w.bob) == set()  # not registered for that exam
    await w.attempt(exam, w.ann, status="submitted")
    assert await w.locked(w.ann) == {"os"}  # already submitted
    with pytest.raises(ChatLocked) as err:
        await require_open(w.s, w.ann, w.os)
    assert err.value.status_code == 409 and err.value.locked_until == at(50)
    await require_open(w.s, w.ann, w.db)
    _clock.now = at(50)
    assert await w.locked(w.ann) == {"os"}
    _clock.now = at(51)
    assert await w.locked(w.ann) == set()


async def test_the_clock_decides_before_the_saved_status_changes(w, _clock):
    await w.exam(w.a, w.os_off, status="scheduled")  # started, but not yet marked live
    assert await w.locked(w.ann) == {"os"}
    _clock.now = at(-11)
    assert await w.locked(w.ann) == set()


async def test_an_attempt_locks_every_course_in_every_college(w):
    exam = await w.exam(w.a, w.os_off)
    await w.attempt(exam, w.ann)
    assert await w.locked(w.ann) == ALL
    lock = await current_lock(w.s, w.ann)
    assert lock.of(w.law) == (True, at(30))  # when the attempt ends
    assert lock.of(w.os) == (True, at(50))  # the exam's own course stays locked for the window
    assert await w.locked(w.bob) == set()


async def test_extra_time_after_the_exam_has_closed(w, _clock):
    exam = await w.exam(w.a, w.os_off, status="closed", end=-5)
    await w.attempt(exam, w.ann, deadline=15)
    assert await w.locked(w.ann) == ALL
    _clock.now = at(16)  # past the deadline, even if not marked submitted yet
    assert await w.locked(w.ann) == set()


@pytest.mark.parametrize("status", ["draft", "awaiting_approval", "approved", "closed", "results_pending",
                                    "published", "archived", "cancelled"])
async def test_exams_that_are_not_open_do_not_lock(w, status):
    await w.exam(w.a, w.os_off, status=status)
    assert await w.locked(w.ann) == set()


async def test_exam_without_a_course_or_for_the_whole_college_locks_everything(w):
    group = await w.add(ClassGroup(institution_id=w.a.id, name="G", kind="class"))
    await w.add(Enrollment(institution_id=w.a.id, student_user_id=w.ann.id, class_group_id=group.id, status="active"))
    exam = await w.exam(w.a, class_group_id=group.id)
    assert await w.locked(w.ann) == ALL and await w.locked(w.bob) == set()
    exam.class_group_id = None
    exam.course_id = w.os  # still aimed at the whole college
    await w.s.flush()
    assert await w.locked(w.ann) == ALL and await w.locked(w.bob) == ALL
    exam.institution_id = w.b.id
    await w.s.flush()
    assert await w.locked(w.ann) == ALL and await w.locked(w.bob) == set()


async def test_old_class_group_exam_locks_its_course(w):
    group = await w.add(ClassGroup(institution_id=w.a.id, name="G", kind="class"))
    await w.add(Enrollment(institution_id=w.a.id, student_user_id=w.ann.id, class_group_id=group.id, status="active"))
    await w.exam(w.a, class_group_id=group.id, course_id=w.os)
    assert await w.locked(w.ann) == {"os"}


async def test_overlapping_exams_use_the_later_end_and_open_ended_has_none(w):
    await w.exam(w.a, w.os_off, end=20)
    await w.exam(w.a, w.os_off, end=90)
    assert (await current_lock(w.s, w.ann)).of(w.os) == (True, at(90))
    await w.exam(w.a, w.os_off, start=None, end=None)
    assert (await current_lock(w.s, w.ann)).of(w.os) == (True, None)


async def test_dropped_registration_and_staff_roles_do_not_lock(w):
    await w.exam(w.a, w.os_off)
    await w.exam(w.b)
    teacher_in_b = SimpleNamespace(id=w.bob.id, roles_by_institution={w.a.id: ["student"], w.b.id: ["teacher"]})
    assert await w.locked(teacher_in_b) == set()
    reg = await w.s.scalar(select(CourseRegistration).where(CourseRegistration.offering_id == w.os_off))
    reg.status = "inactive"
    await w.s.flush()
    ann = SimpleNamespace(id=w.ann.id, roles_by_institution={w.a.id: ["student"]})
    assert await w.locked(ann) == set()


async def _audience_matches(w):
    """The SQL filter must agree with student_can_take, which decides who may sit the exam."""
    group = await w.add(ClassGroup(institution_id=w.a.id, name="G", kind="class"))
    await w.add(Enrollment(institution_id=w.a.id, student_user_id=w.bob.id, class_group_id=group.id, status="active"))
    exams = [await w.exam(w.a), await w.exam(w.a, w.os_off), await w.exam(w.a, w.db_off),
             await w.exam(w.a, class_group_id=group.id), await w.exam(w.a, w.os_off, class_group_id=group.id)]
    for stu in (w.ann, w.bob):
        hits = set(await w.s.scalars(select(Exam.id).where(
            Exam.id.in_([e.id for e in exams]), student_exam_filter(stu.id))))
        assert hits == {e.id for e in exams if await student_can_take(w.s, e, stu.id)}


async def test_filter_matches_who_may_sit_the_exam(w):
    await _audience_matches(w)


async def test_the_real_exam_flow(client, factory, sessionmaker, storage_root, monkeypatch, _clock):  # noqa: F811
    """Through the API: open, start, submit, close."""
    monkeypatch.setattr(get_settings(), "chat_enabled", True)
    _clock.now = now = datetime.now(timezone.utc)
    inst, course_id, doc, h, share = await _world(client, factory, sessionmaker)
    await _turn(client, inst, h["admin"])
    await client.put(share, json=YES, headers=h["fac"])
    me = SimpleNamespace(roles_by_institution={inst.id: ["student"]})
    async with sessionmaker() as s:
        me.id = await s.scalar(select(User.id).where(User.email == "cha_stu@example.com"))
        offering = await s.scalar(select(CourseOffering.id).where(CourseOffering.course_id == course_id))

    async def ask():
        async with sessionmaker() as s:
            return await chat_service.open_documents(s, me, inst.id, course_id)

    async def course():
        return (await _seen(client, inst, h["stu"]))["courses"][0]

    assert await ask() == [doc["id"]] and (await course())["locked"] is False
    with pytest.raises(AuthError) as missing:
        async with sessionmaker() as s:
            await chat_service.open_documents(s, me, inst.id, course_id + 999)
    assert missing.value.status_code == 404

    await _approved_mcq(sessionmaker, inst.id, 2, course_id)
    base = f"/institutions/{inst.id}/exams"
    r = await client.post(base, headers=h["admin"], json={
        "title": "CIA-1", "course_offering_id": offering, "exam_type": "CIA-1", "weightage": 20,
        "duration_minutes": 30, "distribution": [{"type": "single_mcq", "count": 2}]})
    assert r.status_code in (200, 201), r.text
    eid = r.json()["id"]
    await client.post(f"{base}/{eid}/submit", headers=h["admin"])
    await client.post(f"{base}/{eid}/approve", headers=h["admin"])
    assert (await course())["locked"] is False
    window = {"start_at": (now - timedelta(minutes=1)).isoformat(), "end_at": (now + timedelta(hours=2)).isoformat()}
    r = await client.post(f"{base}/{eid}/schedule", headers=h["admin"], json=window)
    assert r.status_code == 200, r.text
    seen = await course()
    assert seen["locked"] is True and seen["locked_until"]
    with pytest.raises(ChatLocked):
        await ask()

    attempt = (await client.post(f"/exams/{eid}/attempts/start", headers=h["stu"])).json()
    _clock.now = datetime.now(timezone.utc)
    async with sessionmaker() as s:
        assert (await current_lock(s, me)).everything is not None
    r = await client.post(f"/attempts/{attempt['id']}/submit", headers=h["stu"])
    assert r.status_code == 200, r.text
    async with sessionmaker() as s:
        assert (await current_lock(s, me)).everything is None
    assert (await course())["locked"] is True
    assert (await client.post(f"{base}/{eid}/close", headers=h["admin"])).status_code == 200
    assert (await course())["locked"] is False and await ask() == [doc["id"]]


async def test_a_failing_check_refuses(client, factory, sessionmaker, storage_root, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "chat_enabled", True)
    inst, course_id, _, h, share = await _world(client, factory, sessionmaker)
    await _turn(client, inst, h["admin"])
    await client.put(share, json=YES, headers=h["fac"])

    async def broken(*_):
        raise RuntimeError("database gone")

    monkeypatch.setattr(chat_lock_service, "current_lock", broken)
    async with sessionmaker() as s:
        uid = await s.scalar(select(User.id).where(User.email == "cha_stu@example.com"))
        me = SimpleNamespace(id=uid, roles_by_institution={inst.id: ["student"]})
        with pytest.raises(RuntimeError):
            await chat_service.open_documents(s, me, inst.id, course_id)


@pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")
async def test_on_postgres():
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    engine = create_async_engine(os.environ["PG_TEST_DATABASE_URL"])
    async with AsyncSession(engine) as s:
        w = await World(s).build()
        exam = await w.exam(w.a, w.os_off)
        assert await w.locked(w.ann) == {"os"} and await w.locked(w.bob) == set()
        await w.attempt(exam, w.ann)
        assert await w.locked(w.ann) == ALL
        assert (await current_lock(s, w.ann)).of(w.law) == (True, at(30))
        await _audience_matches(w)
        await s.rollback()
    await engine.dispose()
