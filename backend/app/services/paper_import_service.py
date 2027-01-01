"""US-111: turn a question paper into draft questions.

The upload reads the paper's text, holds the cost and answers at once; the AI
works in the background. What it finds waits on the check screen of the person
who uploaded it for 10 days (owner decision). Nothing the AI says about the
paper is taken on trust: whether a question's wording is the paper's and
whether an answer came from it are checked against the paper's own text.
Questions are saved with the checks of the spreadsheet import (US-109) and
carry no generation job, so they can never be shared to the global library.
"""
from __future__ import annotations

import asyncio
import hashlib
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError
from sqlalchemy import delete, select, text as sql
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import papers
from app.ai.base import GenerationSpec, ProviderError, ProviderTimeout
from app.ai.batched import normalize_candidate, truthy
from app.config import get_settings
from app.models import DESCRIPTIVE_TYPES, Course, GenerationJob, GenerationStatus, PaperImport, QuestionType
from app.parsing import read_upload
from app.schemas import CurrentUser
from app.schemas_questions import QuestionCreate
from app.services import ai_job_service, generation_service, outcome_service, paper_text, question_service
from app.services import question_import_service as spreadsheet
from app.services.auth_service import AuthError, record_audit

KEEP = timedelta(days=10)
MAX_QUESTIONS = 200
NOT_FOUND_MSG = "Paper not found"
AGAIN_MSG = "This paper is already on your list. Open it there, or delete it first."
READING_MSG = "This paper is still being read"
NONE_FOUND_MSG = "No questions were found in this paper"
CONFIRM_MSG = "Check the answer suggested by AI first"
SAVED_MSG = "Already saved"

_PICTURE_WORDS = re.compile(
    r"\b(?:fig(?:ure|\.)?\s*\d|(?:figure|diagram|graph|circuit|picture|image|map|table)\s+(?:shown|given|above|below)|"
    r"(?:shown|given)\s+(?:in\s+the\s+)?(?:figure|diagram|graph|circuit|picture|image|below|above))", re.I)
_NUMBER = re.compile(r"^\s*(?:q(?:uestion)?\s*[.:]?\s*)?\d{1,3}\s*[.):]\s+", re.I)
_ANSWER_FIELDS = ("options", "numerical_answer", "numerical_tolerance", "type")


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- What the AI returned -----------------------------------------------------

def _item(raw: dict, index: paper_text.PaperIndex, answers_given: bool) -> dict | None:
    kind = str(raw.get("type") or "").strip()
    if kind not in {t.value for t in QuestionType}:
        kind = "single_mcq" if raw.get("options") else "short_answer"
    found = normalize_candidate(raw, GenerationSpec(question_type=kind, count=1))
    text = _NUMBER.sub("", found["text"])
    picture = paper_text.PICTURE in text
    text = " ".join(text.split(paper_text.PICTURE)).strip()[:4000]
    if not text:
        return None
    item = {
        "type": kind, "text": text, "marks": min(found["marks"], spreadsheet.MAX_MARKS),
        "difficulty": found["difficulty"], "options": [], "numerical_answer": None,
        "numerical_tolerance": None, "model_answer": None, "saved": False,
        "needs_picture": picture or truthy(raw.get("needs_picture")) or bool(_PICTURE_WORDS.search(text)),
    }
    if kind in DESCRIPTIVE_TYPES:
        model = str(raw.get("model_answer") or "").strip()
        # A model answer of the AI's own is not wanted here.
        item["model_answer"] = model[:10_000] if model and index.has(model) else None
        item["answer_from"] = "paper" if item["model_answer"] else "none"
    else:
        item["options"] = [
            {"text": o["text"][:2000], "is_correct": o["is_correct"]} for o in found.get("options", [])
        ][:10]
        item["numerical_answer"] = found.get("numerical_answer")
        quote = str(raw.get("answer_quote") or "")
        stated = raw.get("answer_source") == "paper" and answers_given and index.has(quote)
        item["answer_from"] = "paper" if stated else "ai"
    item["confirmed"] = item["answer_from"] != "ai"
    item["wording_differs"] = _differs(item, index)
    return item


def _differs(item: dict, index: paper_text.PaperIndex) -> bool:
    pieces = [item["text"]]
    if item["type"] in ("single_mcq", "multi_mcq"):
        pieces += [o["text"] for o in item["options"] if any(ch.isalnum() for ch in o["text"])]
    return not all(index.has(p) for p in pieces)


def _build(item: dict, *, course_id: int, source: str) -> QuestionCreate:
    """Raises RowError with the words of the question form."""
    if item["saved"]:
        raise spreadsheet.RowError(SAVED_MSG)
    try:
        question = QuestionCreate(
            type=item["type"], text=item["text"].strip(), marks=item["marks"], difficulty=item["difficulty"],
            options=[o for o in item["options"] if o["text"].strip()],
            numerical_answer=item["numerical_answer"] or None,
            numerical_tolerance=item["numerical_tolerance"] or None,
            model_answer=item["model_answer"] or None, course_id=course_id, source=source,
        )
    except ValidationError as exc:
        raise spreadsheet.RowError(spreadsheet._reason(exc))
    if not item["confirmed"]:
        raise spreadsheet.RowError(CONFIRM_MSG)
    return question


def _problem(item: dict, known: set[str], paper: PaperImport) -> str | None:
    try:
        _build(item, course_id=paper.course_id, source=paper.filename)
        if question_service.normalize_text(item["text"]) in known:
            raise spreadsheet.RowError(spreadsheet.IN_BANK_MSG)
    except spreadsheet.RowError as exc:
        return str(exc)
    return None


# --- Starting -----------------------------------------------------------------

async def start(
    session: AsyncSession, current: CurrentUser, institution_id: int, provider, *,
    course_id: int, filename: str, content: bytes,
) -> tuple[PaperImport, GenerationJob]:
    """Refuses a paper without text, or without budget, before any AI call.
    The caller commits and runs ``read`` in the background."""
    course = await outcome_service.teachable_course(session, current, institution_id, course_id)
    limit = get_settings().upload_max_bytes
    if len(content) > limit:
        raise AuthError(f"The file is larger than {limit // (1024 * 1024)} MB", 422)
    text = await read_upload(paper_text.read_paper, content)
    digest = hashlib.sha256(content).hexdigest()
    if session.bind.dialect.name == "postgresql":  # a double click must not read and charge twice
        await session.execute(sql("SELECT pg_advisory_xact_lock(1111, :u)"), {"u": current.id})
    again = await session.scalar(
        select(PaperImport.id).join(GenerationJob, GenerationJob.id == PaperImport.job_id).where(
            PaperImport.institution_id == institution_id, PaperImport.user_id == current.id,
            PaperImport.course_id == course.id, PaperImport.sha256 == digest, PaperImport.expires_at > _now(),
            GenerationJob.status != GenerationStatus.failed.value,
        ).limit(1)
    )
    if again is not None:
        raise AuthError(AGAIN_MSG, 409)
    parts, key = paper_text.split_parts(text)
    job = await ai_job_service.start(
        session, kind="paper", institution_id=institution_id, actor_id=current.id, provider=provider,
        count=len(parts), tokens=papers.tokens(parts, key), course_id=course.id,
        params={"parts": len(parts), "chars": len(text)},
    )
    name = spreadsheet._clean(filename.replace("\\", "/").rsplit("/", 1)[-1]) or "paper"
    paper = PaperImport(
        institution_id=institution_id, course_id=course.id, user_id=current.id, job_id=job.id,
        filename=name[:255], sha256=digest, text=text, questions=[], expires_at=_now() + KEEP,
    )
    session.add(paper)
    await session.flush()
    await record_audit(
        session, "paper.uploaded", actor_user_id=current.id, institution_id=institution_id,
        target=f"course:{course.id}", detail={"paper_id": paper.id, "chars": len(text), "parts": len(parts)},
    )
    return paper, job


async def read(maker: async_sessionmaker[AsyncSession], provider, paper_id: int, job_id: int) -> None:
    """The background part: ask the AI, check its answer against the paper."""
    async with maker() as session:
        paper = await session.get(PaperImport, paper_id)
        if paper is None:
            return
        text = paper.text
        course = await session.get(Course, paper.course_id)
        about = f"{course.code} {course.name}"
    parts, key = paper_text.split_parts(text)
    usage = {"prompt_tokens": 0, "completion_tokens": 0}

    async def one(client, no: int, used: dict) -> list:
        reply = await ai_job_service.ask(
            provider, client, usage=used, **papers.request(about, parts[no], key, no + 1, len(parts))
        )
        rows = reply.get("questions")
        if not isinstance(rows, list):
            raise ProviderError("The AI returned an unexpected answer")
        return [r for r in rows if isinstance(r, dict)]

    try:
        async with asyncio.timeout(ai_job_service.TIME_LIMIT_SECONDS):
            results = await ai_job_service.ask_each(provider, list(range(len(parts))), one, usage)
    except TimeoutError:
        results = [ProviderTimeout("The AI took too long to read this paper")]
    except Exception as exc:
        results = [exc if isinstance(exc, ProviderError) else ProviderError("The AI could not be used")]

    failed = [r for r in results if isinstance(r, BaseException)]
    index = paper_text.PaperIndex(text)
    given = paper_text.has_answers(text)
    items = [i for r in results if isinstance(r, list) for raw in r if (i := _item(raw, index, given))]
    items = items[:MAX_QUESTIONS]
    for no, (item, original) in enumerate(zip(items, index.excerpts([i["text"] for i in items])), start=1):
        item["no"], item["original"] = no, original

    error = None
    if failed:
        error = str(failed[0]) or "The AI could not read this paper"
        if items:
            error = f"{len(failed)} of {len(parts)} parts of the paper could not be read. {error}"
    elif not items:
        error = NONE_FOUND_MSG
    async with maker() as session:
        paper = await session.get(PaperImport, paper_id, with_for_update=True)
        job = await ai_job_service.running(session, job_id)
        if job is None:
            return  # given up on meanwhile, with its reservation released
        if paper is not None:  # else deleted while it was read
            paper.questions = items
        await ai_job_service.finish(session, job, usage=usage, error=error, ok=bool(items))


# --- The check screen ---------------------------------------------------------

async def _load(
    session: AsyncSession, current: CurrentUser, institution_id: int, paper_id: int, *, lock: bool = False
) -> tuple[PaperImport, GenerationJob]:
    paper = await session.get(PaperImport, paper_id, with_for_update=lock or None, populate_existing=lock)
    if paper is None or paper.institution_id != institution_id or paper.user_id != current.id:
        raise AuthError(NOT_FOUND_MSG, 404)
    expires = paper.expires_at if paper.expires_at.tzinfo else paper.expires_at.replace(tzinfo=timezone.utc)
    if expires <= _now():
        raise AuthError(NOT_FOUND_MSG, 404)
    return paper, await session.get(GenerationJob, paper.job_id)


def _head(paper: PaperImport, job: GenerationJob, course: Course) -> dict:
    status = {"running": "reading", "completed": "ready"}.get(job.status, "failed")
    return {
        "id": paper.id, "filename": paper.filename, "course_id": paper.course_id,
        "course": f"{course.code} - {course.name}", "status": status, "error": job.error,
        "found": len(paper.questions), "saved": sum(1 for q in paper.questions if q["saved"]),
        "created_at": paper.created_at, "expires_at": paper.expires_at,
    }


async def list_papers(session: AsyncSession, current: CurrentUser, institution_id: int) -> list[dict]:
    rows = await session.execute(
        select(PaperImport, GenerationJob, Course)
        .join(GenerationJob, GenerationJob.id == PaperImport.job_id)
        .join(Course, Course.id == PaperImport.course_id)
        .where(PaperImport.institution_id == institution_id, PaperImport.user_id == current.id,
               PaperImport.expires_at > _now())
        .order_by(PaperImport.id.desc())
    )
    return [_head(*row) for row in rows]


async def get_paper(session: AsyncSession, current: CurrentUser, institution_id: int, paper_id: int) -> dict:
    paper, job = await _load(session, current, institution_id, paper_id)
    known = await generation_service.existing_texts(session, institution_id, False) if paper.questions else set()
    return {
        **_head(paper, job, await session.get(Course, paper.course_id)),
        "questions": [{**q, "problem": _problem(q, known, paper)} for q in paper.questions],
    }


async def change_question(
    session: AsyncSession, current: CurrentUser, institution_id: int, paper_id: int, no: int, payload
) -> dict:
    """Keep the person's changes. A changed answer is theirs, so it needs no
    further confirmation."""
    paper, job = await _load(session, current, institution_id, paper_id, lock=True)
    old = next((q for q in paper.questions if q["no"] == no), None)
    if old is None:
        raise AuthError("Question not found", 404)
    if old["saved"]:
        raise AuthError(SAVED_MSG, 409)
    new = {**old, **payload.model_dump(exclude={"confirmed"})}
    changed = any((new[k] or None) != (old[k] or None) for k in _ANSWER_FIELDS)
    if new["type"] in DESCRIPTIVE_TYPES:
        if (new["model_answer"] or "") != (old["model_answer"] or "") or old["answer_from"] == "ai":
            new["answer_from"] = "person" if new["model_answer"] else "none"
        new["confirmed"] = True
    elif changed:
        new["answer_from"], new["confirmed"] = "person", True
    else:
        new["confirmed"] = payload.confirmed or old["answer_from"] != "ai"
    new["wording_differs"] = _differs(new, paper_text.PaperIndex(paper.text))
    paper.questions = [new if q["no"] == no else q for q in paper.questions]
    known = await generation_service.existing_texts(session, institution_id, False)
    return {**new, "problem": _problem(new, known, paper)}


async def save_questions(
    session: AsyncSession, current: CurrentUser, institution_id: int, paper_id: int, numbers: list[int],
    *, for_practice: bool = False,
) -> dict:
    """Save the chosen questions as drafts; those with a problem are listed."""
    paper, job = await _load(session, current, institution_id, paper_id, lock=True)
    if job.status == GenerationStatus.running.value:
        raise AuthError(READING_MSG, 409)
    await outcome_service.teachable_course(session, current, institution_id, paper.course_id)
    if session.bind.dialect.name == "postgresql":  # as the spreadsheet import
        await session.execute(
            sql("SELECT pg_advisory_xact_lock(:a, :b)"), {"a": spreadsheet._LOCK, "b": institution_id}
        )
    known = await generation_service.existing_texts(session, institution_id, False)
    wanted, ready, refused = set(numbers), [], []
    for item in paper.questions:
        if item["no"] not in wanted:
            continue
        try:
            question = _build(item, course_id=paper.course_id, source=paper.filename)
            if for_practice:
                spreadsheet.keep_for_practice(question)
            text = question_service.normalize_text(question.text)
            if text in known:
                raise spreadsheet.RowError(spreadsheet.IN_BANK_MSG)
            known.add(text)
            ready.append((item["no"], question))
        except spreadsheet.RowError as exc:
            refused.append({"no": item["no"], "reason": str(exc)})
    if ready:
        await spreadsheet._save(session, institution_id, current.id, [q for _, q in ready])
        done = {no for no, _ in ready}
        paper.questions = [{**q, "saved": q["saved"] or q["no"] in done} for q in paper.questions]
        await record_audit(
            session, "questions.imported", actor_user_id=current.id, institution_id=institution_id,
            target=f"course:{paper.course_id}", detail={
                "from": "paper", "paper_id": paper.id, "created": len(ready), "refused": len(refused),
                "for_practice": for_practice,
                "by_type": dict(Counter(q.type.value for _, q in ready)),
            },
        )
    return {"saved": [no for no, _ in ready], "refused": refused}


async def delete_paper(session: AsyncSession, current: CurrentUser, institution_id: int, paper_id: int) -> None:
    paper, _ = await _load(session, current, institution_id, paper_id, lock=True)
    await session.delete(paper)


async def sweep(maker: async_sessionmaker[AsyncSession], now: datetime) -> None:
    async with maker() as session:
        await session.execute(delete(PaperImport).where(PaperImport.expires_at <= now))
        await session.commit()
