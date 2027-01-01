"""US-109: import questions from a spreadsheet."""
from __future__ import annotations

import asyncio
import csv
import io
import os
import zipfile
from datetime import datetime

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select

from app.models import (
    AuditEvent, Course, CourseOffering, CourseOutcome, OfferingFaculty, Question, QuestionOption,
    QuestionVersion, RoleName,
)
from app.parsing import MAX_XML
from app.services import question_import_service as qi
from tests.test_ai_generic_generation import _login, _setup

HEAD = [h for _, h in qi.COLUMNS]


def _row(**values) -> list:
    return [values.get(k) for k in qi.KEYS]


def _single(text="What is a semaphore?", **over) -> list:
    return _row(**{"type": "Single choice", "question": text, "option_a": "A lock", "option_b": "A counter",
                   "correct_answer": "B", **over})


def _xlsx(*rows, head=HEAD) -> bytes:
    book = Workbook()
    for row in [head, *rows]:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _csv(*rows, delimiter=",", encoding="utf-8") -> bytes:
    out = io.StringIO()
    w = csv.writer(out, delimiter=delimiter)
    w.writerows([HEAD, *rows])
    return out.getvalue().encode(encoding)


@pytest.fixture
async def env(client, factory, sessionmaker):
    inst, _, course_id = await _setup(factory, sessionmaker, "IMP")
    async with sessionmaker() as s:
        s.add(CourseOutcome(institution_id=inst.id, course_id=course_id, code="CO1", description="Explain"))
        await s.commit()

    async def send(data, *, who="fac", commit=False, course=course_id, name="paper.xlsx", college=inst.id):
        h = await _login(client, f"imp_{who}@example.com")
        return await client.post(
            f"/institutions/{college}/questions/import", headers=h,
            files={"file": (name, data)}, data={"course_id": str(course), "commit": str(commit).lower()},
        )

    send.inst, send.course = inst.id, course_id
    return send


async def _count(sessionmaker, model=Question) -> int:
    async with sessionmaker() as s:
        return await s.scalar(select(func.count()).select_from(model))


async def test_check_saves_nothing_then_import_saves_the_good_rows(env, sessionmaker):
    data = _xlsx(
        _single(course_outcome="co 1", bloom_level="K3", difficulty="hard", marks=2, topics="Semaphores; Locks"),
        _row(type="Multi-select", question="Pick the states", option_a="Ready", option_c="Running", option_d="Fast",
             correct_answer="a and C"),
        _row(type="True / False", question="A thread shares memory", correct_answer=True),
        _row(type="Numerical", question="3 / 4 of 10?", correct_answer=7.5, tolerance=0.1),
        _row(type="Short answer", question="Define a process", model_answer="A running program", marks=3),
        _row(type="Essay", question="Discuss paging", marks=10),
        [None] * 4,
        _single("Two keys", correct_answer="A, B"),
    )
    r = await env(data)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["committed"], body["ready"]) == (False, 6)
    # The question form's own message, with the row number the person sees.
    assert [(x["row"], x["reason"]) for x in body["rejected"]] == [
        (9, "Single-answer MCQ must have exactly one correct option")]
    assert [q["answer"] for q in body["questions"]] == ["A counter", "Ready; Running", "True", "7.5 (± 0.1)", "", ""]
    assert await _count(sessionmaker) == 0

    r = await env(data, commit=True)
    assert r.json()["committed"] and r.json()["ready"] == 6
    async with sessionmaker() as s:
        versions = (await s.scalars(select(QuestionVersion).order_by(QuestionVersion.id))).all()
        first = versions[0]
        options = (await s.scalars(select(QuestionOption).where(QuestionOption.question_version_id == first.id)
                                   .order_by(QuestionOption.order_index))).all()
        audits = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type.like("question%")))).all()
    assert len(versions) == 6
    assert {v.status for v in versions} == {"draft"} and {v.course_id for v in versions} == {env.course}
    assert {v.source for v in versions} == {"paper.xlsx"} and all(v.generation_job_id is None for v in versions)
    assert (first.difficulty, first.marks, first.bloom_level, first.topics_key) == (
        "hard", 2, "apply", ",semaphores,locks,")
    assert first.co_id is not None
    assert [(o.text, o.is_correct) for o in options] == [("A lock", False), ("A counter", True)]
    assert versions[3].numerical_answer == "7.5" and versions[4].model_answer == "A running program"
    [event] = audits
    assert event.event_type == "questions.imported"
    assert event.detail["created"] == 6 and event.detail["refused"] == 1
    assert "semaphore" not in str(event.detail)

    # The same file again adds nothing.
    again = (await env(data, commit=True)).json()
    assert again["ready"] == 0
    assert sum(x["reason"] == qi.IN_BANK_MSG for x in again["rejected"]) == 6
    assert await _count(sessionmaker) == 6


@pytest.mark.parametrize("over, reason", [
    ({"type": "Riddle"}, "Unknown type"),
    ({"type": None}, "Type is empty"),
    ({"question": None}, "Question is empty"),
    ({"correct_answer": None}, "exactly one correct option"),
    ({"correct_answer": "D"}, "names option D, which is empty"),
    ({"correct_answer": "Neither"}, "must be the letter of an option"),
    ({"option_a": "B", "option_b": "C"}, "also the text of another option"),
    ({"option_b": "a lock"}, "Option texts must be unique"),
    ({"option_b": None, "correct_answer": "A"}, "at least two options"),
    ({"marks": "two"}, "Marks must be"),
    ({"marks": 0}, "Marks must be"),
    ({"marks": 99999999999}, "Marks must be"),
    ({"marks": 1.5}, "Marks must be"),
    ({"difficulty": "tricky"}, "Difficulty must be"),
    ({"bloom_level": "guess"}, "Bloom's level must be"),
    ({"course_outcome": "CO9"}, 'no outcome "CO9"'),
    ({"tolerance": 1}, "Only numerical questions use Tolerance"),
    ({"model_answer": "x"}, "have a model answer"),
    ({"question": "x" * 4001}, "Question: "),
    ({"option_a": datetime(2026, 2, 1)}, "Excel changed Option A into a date"),
    ({"option_a": "#N/A"}, "Excel error"),
    ({"type": "Essay"}, "not Correct answer"),
    ({"type": "Essay", "correct_answer": None}, "have no options"),
    ({"type": "True / False", "option_a": None, "option_b": None, "correct_answer": "yes"}, "True or False"),
    ({"type": "Numerical", "correct_answer": "5"}, "must not have options"),
    ({"type": "Numerical", "option_a": None, "option_b": None, "correct_answer": None}, "need a correct answer"),
    ({"type": "Numerical", "option_a": None, "option_b": None, "correct_answer": "five"}, "Correct answer must be a number"),
    ({"type": "Numerical", "option_a": None, "option_b": None, "correct_answer": "5", "tolerance": "-1"}, "negative"),
])
def test_refused_rows_say_why(over, reason):
    raw = dict(zip(qi.KEYS, _single(**over)))
    with pytest.raises(qi.RowError) as exc:
        qi.parse_row(raw, course_id=1, outcomes={"CO1": 1}, source="f")
    assert reason in str(exc.value)


@pytest.mark.parametrize("answer, correct", [("b", "A counter"), ("(B)", "A counter"), ("A Counter", "A counter")])
def test_the_answer_is_a_letter_or_the_option_text(answer, correct):
    q = qi.parse_row(dict(zip(qi.KEYS, _single(correct_answer=answer))), course_id=1, outcomes={}, source="f")
    assert [o.text for o in q.options if o.is_correct] == [correct]


async def test_duplicates_in_the_file(env):
    body = (await env(_xlsx(_single(), _single("  what is a SEMAPHORE? ")))).json()
    assert body["ready"] == 1 and body["rejected"][0]["reason"] == qi.TWICE_MSG


async def test_template_has_every_type_and_its_examples_are_never_imported(client, env):
    h = await _login(client, "imp_fac@example.com")
    r = await client.get(f"/institutions/{env.inst}/questions/import/template", headers=h)
    assert r.status_code == 200 and "masterminds-questions.xlsx" in r.headers["content-disposition"]
    sheet = load_workbook(io.BytesIO(r.content))["Questions"]
    assert [c.value for c in sheet[1]] == HEAD
    assert sheet["C20"].number_format == "@"
    kinds = {qi.parse_row(raw, course_id=1, outcomes={}, source="f").type.value for raw in qi.EXAMPLES}
    assert kinds == set(qi.TYPE_NAMES)
    empty = await env(r.content, commit=True)
    assert empty.status_code == 422 and empty.json()["detail"] == qi.EMPTY_MSG
    # Left in the file above real questions, the examples are skipped without a word.
    book = load_workbook(io.BytesIO(r.content))
    for c, value in enumerate(_single(), start=1):
        book["Questions"].cell(row=8, column=c, value=value)
    out = io.BytesIO()
    book.save(out)
    body = (await env(out.getvalue())).json()
    assert [q["row"] for q in body["questions"]] == [8] and body["rejected"] == []


async def test_csv_files(env):
    body = (await env(_csv(_single("Größe?"), delimiter=";", encoding="utf-8-sig"), name="q.csv")).json()
    assert body["ready"] == 1 and body["questions"][0]["text"] == "Größe?"
    # Cells of a downloaded list of refused rows start with ' when they look like a formula.
    body = (await env(_csv(_row(type="Numerical", question="'=x, x is?", correct_answer="'-5")), name="q.csv")).json()
    assert body["questions"][0]["answer"] == "-5" and body["questions"][0]["text"] == "=x, x is?"
    r = await env("Type,Question\nEssay,caf\xe9".encode("latin-1"), name="q.csv")
    assert r.status_code == 422 and r.json()["detail"] == qi.ENCODING_MSG


async def test_formulas_are_not_run(env):
    # openpyxl saves no result with a formula, so the cell reads as empty.
    body = (await env(_xlsx(_single('=HYPERLINK("http://x","y")')))).json()
    assert body["ready"] == 0 and body["rejected"][0]["reason"] == "Question is empty"


def _bomb() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", b"0" * (MAX_XML + 1))
    return out.getvalue()


def _entities() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(_xlsx(_single()))) as a, zipfile.ZipFile(out, "w") as b:
        for name in a.namelist():
            body = a.read(name)
            if name == "xl/workbook.xml":
                body = b'<!DOCTYPE x [<!ENTITY e "boom">]>' + body.split(b"?>", 1)[-1]
            b.writestr(name, body)
    return out.getvalue()


@pytest.mark.parametrize("make, message", [
    (lambda: b"", qi.EMPTY_MSG),
    (lambda: b"\n\n", qi.EMPTY_MSG),
    (lambda: _xlsx(), qi.EMPTY_MSG),
    (lambda: _xlsx(["x"], head=["Name"]), qi.HEADER_MSG),
    (lambda: b"%PDF-1.7 text", qi.TYPE_MSG),
    (lambda: b"\x89PNG\r\n\x1a\n\x00\x00", qi.TYPE_MSG),
    (lambda: b"\xd0\xcf\x11\xe0rest", qi.OLD_EXCEL_MSG),
    (lambda: b"PK\x03\x04broken", qi.UNREADABLE_MSG),
    (_bomb, qi.TOO_MANY_MSG),
    (_entities, qi.UNREADABLE_MSG),
    (lambda: _csv(*[_single(f"q{i}") for i in range(qi.MAX_QUESTIONS + 1)]), qi.TOO_MANY_MSG),
])
async def test_files_that_cannot_be_used(env, make, message):
    r = await env(make())
    assert r.status_code == 422 and r.json()["detail"] == message


async def test_a_full_file_and_an_unknown_column(env, sessionmaker):
    rows = [_single(f"Question number {i}") + ["note"] for i in range(qi.MAX_QUESTIONS)]
    body = (await env(_xlsx(*rows, head=[*HEAD, "Remarks"]), commit=True)).json()
    assert body["ready"] == qi.MAX_QUESTIONS and body["ignored_columns"] == ["Remarks"]
    assert await _count(sessionmaker, QuestionOption) == 2 * qi.MAX_QUESTIONS


async def test_only_courses_the_person_teaches(client, env, factory, sessionmaker):
    data = _xlsx(_single())
    r = await env(data, who="other", commit=True)
    assert r.status_code == 422 and r.json()["detail"] == "Choose a course you teach"
    assert (await env(data, who="admin")).status_code == 200
    # Another college: neither its course nor its question bank.
    b, _, b_course = await _setup(factory, sessionmaker, "OTH")
    r = await env(data, who="admin", course=b_course)
    assert r.status_code == 422 and r.json()["detail"] == "Choose a course of this college"
    assert (await env(data, who="admin", college=b.id, course=b_course)).status_code == 403
    await factory.user(email="imp_stu@example.com", role=RoleName.student,
                       institution=await _institution(sessionmaker, env.inst))
    assert (await env(data, who="stu")).status_code == 403
    assert await _count(sessionmaker) == 0


async def _institution(sessionmaker, inst_id):
    from app.models import Institution

    async with sessionmaker() as s:
        return await s.get(Institution, inst_id)


@pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="needs PostgreSQL")
async def test_two_imports_at_once_save_the_file_once():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.models import Institution, User
    from app.schemas import CurrentUser

    engine = create_async_engine(os.environ["PG_TEST_DATABASE_URL"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    code = f"QIMP{os.getpid()}"
    async with maker() as s:
        inst = Institution(name="Import race", code=code, status="active")
        user = User(full_name="Synthetic Faculty", email=f"{code.lower()}@example.com", hashed_password="x")
        s.add_all([inst, user])
        await s.flush()
        course = Course(institution_id=inst.id, code="CS1", name="Race")
        s.add(course)
        await s.flush()
        offering = CourseOffering(institution_id=inst.id, course_id=course.id, name="CS1")
        s.add(offering)
        await s.flush()
        s.add(OfferingFaculty(institution_id=inst.id, offering_id=offering.id, user_id=user.id))
        await s.commit()
    current = CurrentUser(id=user.id, email=user.email, full_name=user.full_name, is_super_admin=False,
                          roles=["teacher"],
                          institution_ids=[inst.id])
    data = _csv(*[_single(f"Race question {i}") for i in range(20)])

    async def once() -> int:
        async with maker() as s:
            report = await qi.import_questions(s, current, inst.id, course_id=course.id, filename="r.csv",
                                               content=data, commit=True)
            await asyncio.sleep(0.2)
            await s.commit()
            return report["ready"]

    try:
        assert sorted(await asyncio.gather(once(), once())) == [0, 20]
    finally:
        async with maker() as s:
            await s.delete(await s.get(Institution, inst.id))
            await s.delete(await s.get(User, user.id))
            await s.commit()
        await engine.dispose()
