"""US-109: import questions from a spreadsheet (.xlsx or UTF-8 .csv).

``read_table`` turns the file into rows, ``parse_row`` turns one row into the
same ``QuestionCreate`` the question form sends, so a row is refused for the
same reasons as the form. Nothing is saved unless ``commit`` is set, and then
only the good rows, as drafts of the person who imports them.

The file is untrusted: formulas are never run (only their saved values are
read), its unpacked size and number of rows are limited, and defusedxml
refuses XML entities.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import Counter
from datetime import date, datetime, time, timedelta

from pydantic import ValidationError
from sqlalchemy import select, text as sql
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import (
    DESCRIPTIVE_TYPES,
    BloomLevel,
    CourseOutcome,
    Difficulty,
    Question,
    QuestionStatus,
    QuestionType,
    QuestionVersion,
)
from app.numbers import parse_bounded
from app.parsing import MAX_XML, read_upload, xml_size
from app.schemas import CurrentUser
from app.schemas_exams import PRACTICE_LEVEL_MSG, PRACTICE_OBJECTIVE_MSG
from app.schemas_questions import QuestionCreate
from app.services import generation_service, outcome_service, question_service
from app.services.auth_service import AuthError, record_audit

MAX_QUESTIONS = 500
MAX_MARKS = 1000
_MAX_CELL = 32_767  # characters, as in Excel; a longer one is not from Excel
_MAX_COLUMNS = 40
_MAX_SHEET_ROWS = 20_000  # blank rows included
_LOCK = 1109  # first key of the advisory lock, the second is the college

TYPE_MSG = "Upload an Excel file (.xlsx) or a CSV file"
OLD_EXCEL_MSG = "This is an old Excel file (.xls) or it is password-protected. Save it as .xlsx without a password."
UNREADABLE_MSG = "This file can't be read (it may be damaged)"
ENCODING_MSG = 'This CSV is not saved as UTF-8. In Excel, choose "CSV UTF-8" or save it as .xlsx.'
EMPTY_MSG = "The file has no questions"
TOO_MANY_MSG = f"A file can have up to {MAX_QUESTIONS} questions. Split it into smaller files."
HEADER_MSG = 'The first row must name the columns, including "Type" and "Question". Start from the template.'
IN_BANK_MSG = "Already in the question bank"
TWICE_MSG = "Twice in this file"

LETTERS = "ABCDEF"
# (key, heading in the template)
COLUMNS = [
    ("type", "Type"),
    ("question", "Question"),
    *[(f"option_{x.lower()}", f"Option {x}") for x in LETTERS],
    ("correct_answer", "Correct answer"),
    ("tolerance", "Tolerance"),
    ("marks", "Marks"),
    ("difficulty", "Difficulty"),
    ("course_outcome", "Course outcome"),
    ("bloom_level", "Bloom's level"),
    ("topics", "Topics"),
    ("explanation", "Explanation"),
    ("model_answer", "Model answer"),
]
KEYS = [k for k, _ in COLUMNS]
_HEADINGS = dict(COLUMNS)
_HEADING_ALIASES = {
    "blooms_level": "bloom_level", "bloom": "bloom_level", "co": "course_outcome",
    "answer": "correct_answer", "question_text": "question", "question_type": "type",
}

_TYPES = {
    "singlechoice": "single_mcq", "singleanswer": "single_mcq", "singlemcq": "single_mcq",
    "mcq": "single_mcq", "multiplechoice": "single_mcq",
    "multiselect": "multi_mcq", "multimcq": "multi_mcq", "multipleanswers": "multi_mcq",
    "truefalse": "true_false", "trueorfalse": "true_false",
    "numerical": "numerical", "numeric": "numerical",
    "shortanswer": "short_answer", "essay": "essay", "longanswer": "essay",
}
TYPE_NAMES = {
    "single_mcq": "Single choice", "multi_mcq": "Multi-select", "true_false": "True / False",
    "numerical": "Numerical", "short_answer": "Short answer", "essay": "Essay",
}

EXAMPLES: list[dict[str, str]] = [
    {"type": "Single choice", "question": "Example: which data structure works first in, first out?",
     "option_a": "Stack", "option_b": "Queue", "option_c": "Tree", "option_d": "Graph",
     "correct_answer": "B", "marks": "1", "difficulty": "Easy", "bloom_level": "Remember",
     "topics": "queues", "explanation": "A queue removes the oldest item first."},
    {"type": "Multi-select", "question": "Example: which of these are prime numbers?",
     "option_a": "2", "option_b": "4", "option_c": "7", "option_d": "9",
     "correct_answer": "A, C", "marks": "2", "difficulty": "Medium"},
    {"type": "True / False", "question": "Example: water boils at 100 degrees Celsius at sea level.",
     "correct_answer": "True", "marks": "1", "difficulty": "Easy"},
    {"type": "Numerical", "question": "Example: what is 10 divided by 4?",
     "correct_answer": "2.5", "tolerance": "0.01", "marks": "2", "difficulty": "Easy"},
    {"type": "Short answer", "question": "Example: define an operating system in one sentence.",
     "marks": "3", "difficulty": "Medium",
     "model_answer": "Software that manages the hardware and runs other programs."},
    {"type": "Essay", "question": "Example: explain how a deadlock occurs and how to prevent it.",
     "marks": "10", "difficulty": "Hard", "bloom_level": "Analyze", "topics": "deadlocks, processes",
     "model_answer": "Names the four conditions and one way to break each."},
]
_EXAMPLE_TEXTS = {question_service.normalize_text(e["question"]) for e in EXAMPLES}

_HELP = [
    ("Type", "One of: " + ", ".join(TYPE_NAMES.values())),
    ("Question", "The question text. Required."),
    ("Option A to Option F", "The answers to choose from, for Single choice and Multi-select. Leave empty otherwise."),
    ("Correct answer", "Single choice: one letter, such as B. Multi-select: letters, such as A, C. "
                       "True / False: True or False. Numerical: the number. Leave empty for Short answer and Essay."),
    ("Tolerance", "Numerical only: how far an answer may be from the correct one. Optional."),
    ("Marks", f"A whole number from 1 to {MAX_MARKS}. Empty means 1."),
    ("Difficulty", "Easy, Medium or Hard. Empty means Medium."),
    ("Course outcome", "A code of the course, such as CO1. Optional."),
    ("Bloom's level", "Remember, Understand, Apply, Analyze, Evaluate or Create. Optional."),
    ("Topics", "Separate several topics with commas. Optional."),
    ("Explanation", "Shown to students only in practice tests. Optional."),
    ("Model answer", "Short answer and Essay only, for the person who marks. Optional."),
    ("Note", f"The example rows are never imported. A file can have up to {MAX_QUESTIONS} questions. "
             "Add pictures afterwards in the question bank."),
]


class RowError(ValueError):
    """Why one row cannot be imported, in words for the person who wrote it."""


# --- Reading the file ---

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_EXCEL_ERROR = re.compile(r"#(N/A|REF!|VALUE!|DIV/0!|NAME\?|NUM!|NULL!)")


def _clean(value: str) -> str:
    value = _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
    # The list of refused rows puts ' before a cell that would run as a formula.
    if len(value) > 1 and value[0] == "'" and value[1] in "=+-@":
        value = value[1:]
    return value


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float):
        # Excel stores numbers as floats: 3.0 was typed as 3.
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)
    return _clean(str(value)[:_MAX_CELL])


def _key(heading: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", re.sub("['\u2019]", "", heading.lower())).strip("_")
    return _HEADING_ALIASES.get(key, key)


def _xlsx_rows(data: bytes) -> list[list]:
    from openpyxl import load_workbook

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if xml_size(z) > MAX_XML:
                raise AuthError(TOO_MANY_MSG, 422)
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        sheet = book["Questions"] if "Questions" in book.sheetnames else book.worksheets[0]
        sheet.reset_dimensions()  # the size a sheet states about itself can be wrong
        rows = []
        for row in sheet.iter_rows(max_col=_MAX_COLUMNS, values_only=True):
            if len(rows) >= _MAX_SHEET_ROWS:
                raise AuthError(TOO_MANY_MSG, 422)
            rows.append(list(row))
        book.close()
        return rows
    except AuthError:
        raise
    except Exception as exc:  # a damaged file fails in many ways inside openpyxl
        raise AuthError(UNREADABLE_MSG, 422) from exc


def _csv_rows(data: bytes) -> list[list]:
    if b"\x00" in data or data.startswith(b"%PDF"):
        raise AuthError(TYPE_MSG, 422)
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AuthError(ENCODING_MSG, 422)
    first = content.lstrip("\r\n").split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count)
    rows = []
    try:
        for row in csv.reader(io.StringIO(content, newline=""), delimiter=delimiter):
            if len(rows) >= _MAX_SHEET_ROWS:
                raise AuthError(TOO_MANY_MSG, 422)
            rows.append(row[:_MAX_COLUMNS])
    except csv.Error as exc:
        raise AuthError(UNREADABLE_MSG, 422) from exc
    return rows


def _blank(values) -> bool:
    return not any(_cell_text(v) for v in values)


def read_table(data: bytes) -> tuple[list[tuple[int, dict]], list[str]]:
    """(row number in the sheet, column -> value) of every row, and the
    headings that are not used. Blank rows and the template's own examples
    are left out."""
    if data[:4] == b"PK\x03\x04":
        raw = _xlsx_rows(data)
    elif data[:4] == b"\xd0\xcf\x11\xe0":
        raise AuthError(OLD_EXCEL_MSG, 422)
    else:
        raw = _csv_rows(data)

    start = next((i for i, row in enumerate(raw) if not _blank(row)), None)
    if start is None:
        raise AuthError(EMPTY_MSG, 422)
    position: dict[str, int] = {}
    ignored: list[str] = []
    for i, heading in enumerate(_cell_text(v) for v in raw[start]):
        key = _key(heading)
        if key in _HEADINGS and key not in position:
            position[key] = i
        elif heading and key not in ("problem", "row"):  # added to the list of refused rows
            ignored.append(heading[:60])
    if "type" not in position or "question" not in position:
        raise AuthError(HEADER_MSG, 422)
    table = []
    for number, row in enumerate(raw[start + 1:], start=start + 2):
        values = {k: row[i] for k, i in position.items() if i < len(row)}
        text = question_service.normalize_text(_cell_text(values.get("question")))
        if text in _EXAMPLE_TEXTS or _blank(values.values()):
            continue
        if len(table) >= MAX_QUESTIONS:
            raise AuthError(TOO_MANY_MSG, 422)
        table.append((number, values))
    if not table:
        raise AuthError(EMPTY_MSG, 422)
    return table, ignored


# --- One row ---

def _choice_options(answer: str, columns: dict[str, str]) -> list[dict]:
    """The options with the correct ones marked. The answer names them by
    letter or repeats the text of one option."""
    used = {x: v for x in LETTERS if (v := columns[f"option_{x.lower()}"])}
    correct: set[str] = set()
    if answer:
        by_text = {x for x, v in used.items() if v.casefold() == answer.casefold()}
        parts = re.split(r"[\s,;/&]+|\bAND\b", answer.upper())
        by_letter = {p.strip("().") for p in parts} - {""}
        if by_letter and by_letter <= set(LETTERS):
            if by_text and by_text != by_letter:
                raise RowError(f'Correct answer "{answer}" is a letter and also the text of another option')
            if missing := sorted(by_letter - set(used)):
                raise RowError(f"The correct answer names option {missing[0]}, which is empty")
            correct = by_letter
        elif by_text:
            correct = by_text
        else:
            raise RowError("The correct answer must be the letter of an option, such as B or A, C")
    return [{"text": v, "is_correct": x in correct} for x, v in used.items()]


_FORM_WORDS = {
    "Numerical questions require numerical_answer": "Numerical questions need a correct answer",
    "numerical_answer must be a number": "Correct answer must be a number",
    "numerical_tolerance must be a number": "Tolerance must be a number",
}
_FORM_FIELDS = {"text": "Question", "options": "Option", "explanation": "Explanation",
                "topics": "Topics", "model_answer": "Model answer"}


def _reason(exc: ValidationError) -> str:
    """The question form's message for the first problem, with column names."""
    error = exc.errors(include_url=False, include_input=False)[0]
    msg = error["msg"].removeprefix("Value error, ")
    if error["loc"]:
        field = str(error["loc"][0])
        return f"{_FORM_FIELDS.get(field, field)}: {msg}"
    return _FORM_WORDS.get(msg, msg)


def _check_cells(raw: dict) -> None:
    for key, value in raw.items():
        if isinstance(value, (datetime, date, time, timedelta)):
            raise RowError(
                f"Excel changed {_HEADINGS[key]} into a date or time. Format the cell as Text and type it again."
            )
        if isinstance(value, str) and _EXCEL_ERROR.fullmatch(value.strip()):
            raise RowError(f"{_HEADINGS[key]} holds an Excel error ({value.strip()})")


def parse_row(raw: dict, *, course_id: int, outcomes: dict[str, int], source: str) -> QuestionCreate:
    _check_cells(raw)
    v = {k: _cell_text(raw.get(k)) for k in KEYS}
    if not v["type"]:
        raise RowError("Type is empty")
    kind = _TYPES.get(re.sub(r"[^a-z]", "", v["type"].lower()))
    if kind is None:
        raise RowError(f'Unknown type "{v["type"][:40]}". Use one of: {", ".join(TYPE_NAMES.values())}')
    if not v["question"]:
        raise RowError("Question is empty")

    data: dict = {
        "type": kind, "text": v["question"], "course_id": course_id, "source": source,
        "explanation": v["explanation"] or None, "model_answer": v["model_answer"] or None,
        "topics": [t.strip() for t in re.split(r"[,;\n]", v["topics"]) if t.strip()],
    }
    if v["marks"]:
        if not re.fullmatch(r"[0-9]{1,6}", v["marks"]) or not 1 <= int(v["marks"]) <= MAX_MARKS:
            raise RowError(f"Marks must be a whole number from 1 to {MAX_MARKS}")
        data["marks"] = int(v["marks"])
    if v["difficulty"]:
        if v["difficulty"].lower() not in {d.value for d in Difficulty}:
            raise RowError("Difficulty must be Easy, Medium or Hard")
        data["difficulty"] = v["difficulty"].lower()
    if v["bloom_level"]:
        data["bloom_level"] = outcome_service.normalize_bloom(v["bloom_level"])
        if data["bloom_level"] is None:
            raise RowError("Bloom's level must be one of: " + ", ".join(b.value.capitalize() for b in BloomLevel))
    if v["course_outcome"]:
        code = outcome_service.normalize_code(v["course_outcome"])
        if code not in outcomes:
            raise RowError(f'This course has no outcome "{v["course_outcome"][:16]}"')
        data["co_id"] = outcomes[code]

    answer = v["correct_answer"]
    if v["tolerance"] and kind != QuestionType.numerical.value:
        raise RowError("Only numerical questions use Tolerance")
    if kind in DESCRIPTIVE_TYPES:
        if answer:
            raise RowError("Short-answer and essay questions use Model answer, not Correct answer")
        data["options"] = _choice_options("", v)  # the form refuses any
    elif kind == QuestionType.numerical.value:
        data["options"] = _choice_options("", v)
        data["numerical_answer"] = answer or None
        data["numerical_tolerance"] = v["tolerance"] or None
        tolerance = parse_bounded(v["tolerance"])
        if tolerance is not None and tolerance < 0:
            raise RowError("Tolerance can't be negative")
    elif kind == QuestionType.true_false.value:
        word = {"true": True, "t": True, "false": False, "f": False}.get(answer.lower())
        if word is not None:
            data["options"] = [{"text": "True", "is_correct": word}, {"text": "False", "is_correct": not word}]
        elif answer and any(v[f"option_{x.lower()}"] for x in LETTERS):
            data["options"] = _choice_options(answer, v)
        else:
            raise RowError("The correct answer must be True or False")
    else:
        data["options"] = _choice_options(answer, v)
    try:
        question = QuestionCreate(**data)
    except ValidationError as exc:
        raise RowError(_reason(exc))
    if question.topics and question_service.topics_key(question.topics) is None:
        raise RowError("Topics are too long")
    return question


def _answer_text(q: QuestionCreate) -> str:
    if q.type == QuestionType.numerical:
        return q.numerical_answer + (f" (± {q.numerical_tolerance})" if q.numerical_tolerance else "")
    return "; ".join(o.text for o in q.options if o.is_correct)


# --- The import ---

async def import_questions(
    session: AsyncSession, current: CurrentUser, institution_id: int, *,
    course_id: int, filename: str, content: bytes, commit: bool, for_practice: bool = False,
) -> dict:
    """Check a file, and with ``commit`` save its good rows as drafts."""
    course = await outcome_service.teachable_course(session, current, institution_id, course_id)
    limit = get_settings().upload_max_bytes
    if len(content) > limit:
        raise AuthError(f"The file is larger than {limit // (1024 * 1024)} MB", 422)
    table, ignored = await read_upload(read_table, content)

    if commit and session.get_bind().dialect.name == "postgresql":
        # Two imports of one file at the same time must not both save it.
        await session.execute(sql("SELECT pg_advisory_xact_lock(:a, :b)"), {"a": _LOCK, "b": institution_id})
    known = await generation_service.existing_texts(session, institution_id, False)
    outcomes = {o.code: o.id for o in (await session.scalars(
        select(CourseOutcome).where(CourseOutcome.course_id == course.id)
    )).all()}
    source = (_clean(filename.replace("\\", "/").rsplit("/", 1)[-1]) or "spreadsheet")[:255]

    ready: list[tuple[int, QuestionCreate]] = []
    rejected: list[dict] = []
    seen: set[str] = set()
    for number, raw in table:
        text = question_service.normalize_text(_cell_text(raw.get("question")))
        try:
            question = parse_row(raw, course_id=course.id, outcomes=outcomes, source=source)
            if for_practice:
                keep_for_practice(question)
            if text in known:
                raise RowError(IN_BANK_MSG)
            if text in seen:
                raise RowError(TWICE_MSG)
            seen.add(text)
            ready.append((number, question))
        except RowError as exc:
            rejected.append({
                "row": number, "reason": str(exc),
                "values": {k: _cell_text(raw.get(k)) for k in KEYS},
            })

    if commit and ready:
        await _save(session, institution_id, current.id, [q for _, q in ready])
        await record_audit(
            session, "questions.imported", actor_user_id=current.id, institution_id=institution_id,
            target=f"course:{course.id}", detail={
                "created": len(ready), "refused": len(rejected), "for_practice": for_practice,
                "by_type": dict(Counter(q.type.value for _, q in ready)),
            },
        )
    return {
        "committed": commit,
        "ready": len(ready),
        "rejected": rejected,
        "ignored_columns": ignored,
        "questions": [
            {"row": n, "type": q.type.value, "text": q.text, "answer": _answer_text(q), "marks": q.marks}
            for n, q in ready
        ],
    }


def keep_for_practice(question: QuestionCreate) -> None:
    """US-132: the whole file was imported for practice."""
    if question.type.value in DESCRIPTIVE_TYPES:
        raise RowError(PRACTICE_OBJECTIVE_MSG)
    if question.difficulty == Difficulty.hard:
        raise RowError(PRACTICE_LEVEL_MSG)
    question.for_practice = True


async def _save(session: AsyncSession, institution_id: int, actor_id: int, rows: list[QuestionCreate]) -> None:
    """All rows in a few statements instead of several per question. The
    course and its outcomes were checked once for the whole file."""
    questions = [
        Question(institution_id=institution_id, is_global=False, created_by_user_id=actor_id,
                 allowed_in_practice=data.for_practice) for data in rows
    ]
    session.add_all(questions)
    await session.flush()
    for question, data in zip(questions, rows):
        version = QuestionVersion(
            question_id=question.id, version_no=1, status=QuestionStatus.draft.value,
            created_by_user_id=actor_id,
        )
        question_service._apply_version_fields(version, data)
        session.add(version)
        question_service._add_options(session, version, data)
    await session.flush()


# --- The template ---

def template() -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = "Questions"
    bold, fill = Font(bold=True), PatternFill("solid", fgColor="E8EDF7")
    wrap = Alignment(wrap_text=True, vertical="top")
    for c, (key, heading) in enumerate(COLUMNS, start=1):
        for r in range(1, MAX_QUESTIONS + 2):
            # Text, so that Excel does not turn "1/2" into a date.
            sheet.cell(row=r, column=c).number_format = "@"
        cell = sheet.cell(row=1, column=c, value=heading)
        cell.font, cell.fill = bold, fill
        for r, example in enumerate(EXAMPLES, start=2):
            sheet.cell(row=r, column=c, value=example.get(key)).alignment = wrap
        sheet.column_dimensions[get_column_letter(c)].width = (
            {"question": 48, "explanation": 36, "model_answer": 36}.get(key, 16)
        )
    sheet.freeze_panes = "C2"
    guide = book.create_sheet("How to fill")
    for r, (name, note) in enumerate(_HELP, start=1):
        guide.cell(row=r, column=1, value=name).font = bold
        guide.cell(row=r, column=2, value=note).alignment = wrap
    guide.column_dimensions["A"].width = 24
    guide.column_dimensions["B"].width = 90
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
