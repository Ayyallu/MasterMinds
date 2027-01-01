"""Security scan of 2027-01-01: small files and requests that would fill the
server's memory, or cost more than the AI budget that was held for them."""
from __future__ import annotations

import io
import time
import zipfile

import pytest

from app.models import AttemptAnswer
from app.parsing import MAX_XML
from app.schemas_ai import GenerationRequest
from app.services import paper_text, question_import_service as qi
from app.services.auth_service import AuthError
from tests.test_attempts import _headers, delivery_env  # noqa: F401  (fixture)
from tests.test_paper_import import _p, docx

LIST = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'


def _numbering(fmt: str, pattern: str, start) -> str:
    return (
        f'<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="{start}"/><w:numFmt w:val="{fmt}"/>'
        f'<w:lvlText w:val="{pattern}"/></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num>'
    )


@pytest.mark.parametrize("fmt, start, first", [
    ("lowerRoman", 10**11, "i."), ("decimal", "9" * 5000, "1."), ("decimal", "-3", "1."), ("decimal", 21, "21."),
])
def test_list_numbers_stay_small(fmt, start, first):
    text = paper_text.read_paper(docx(_p("What is an operating system? Explain it.", LIST) * 2, _numbering(fmt, "%1.", start)))
    assert text.startswith(first + " What")


def test_long_list_pattern_is_cut():
    body = _p("What is an operating system? Explain it.", LIST) * 50
    text = paper_text.read_paper(docx(body, _numbering("decimal", "x" * 100_000, 1)))
    assert len(text) < 50 * 100


def test_tables_inside_tables_do_not_multiply():
    body = _p("a" * 20_000)
    for _ in range(40):
        body = f"<w:tbl><w:tr><w:tc>{body}</w:tc></w:tr></w:tbl>"
    with pytest.raises(AuthError) as e:
        paper_text.read_paper(docx(body))
    assert e.value.message == paper_text.TOO_LONG_MSG


def test_word_file_that_unpacks_to_very_much():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b" " * (MAX_XML + 1))
    with pytest.raises(AuthError) as e:
        paper_text.read_paper(out.getvalue())
    assert e.value.message == paper_text.TOO_LONG_MSG


def test_one_huge_cell_is_cut():
    started = time.monotonic()
    row = ["x" * 5_000_000] * 2
    assert len(qi._cell_text(row[0])) == qi._MAX_CELL
    for _ in range(500):
        assert not qi._blank(row)
    assert time.monotonic() - started < 20


async def test_an_answer_is_stored_once_however_often_it_is_sent(client, delivery_env, sessionmaker):  # noqa: F811
    _, eid = delivery_env
    h = await _headers(client, "student@example.com")
    attempt = (await client.post(f"/exams/{eid}/attempts/start", headers=h)).json()
    q = attempt["questions"][0]
    url, option = f"/attempts/{attempt['id']}/answers/{q['question_version_id']}", q["options"][0]["id"]
    assert (await client.put(url, json={"selected_option_ids": [option] * 101}, headers=h)).status_code == 422
    assert (await client.put(url, json={"selected_option_ids": [option] * 90}, headers=h)).status_code == 200
    async with sessionmaker() as s:
        row = (await s.scalars(AttemptAnswer.__table__.select().with_only_columns(AttemptAnswer.answer))).one()
    assert row == {"selected_option_ids": [option]}


@pytest.mark.parametrize("extra", [
    {"subject": "x" * 129}, {"grade": "x" * 65}, {"topics": ["x" * 121]}, {"topics": ["x"] * 21},
])
def test_what_goes_to_the_ai_is_limited(extra):
    GenerationRequest(question_type="single_mcq", count=1, subject="Physics", topics=["Motion"] * 20)
    with pytest.raises(ValueError):
        GenerationRequest(question_type="single_mcq", count=1, **extra)
