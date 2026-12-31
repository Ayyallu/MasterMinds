"""US-136: questions from whole chapters, part by part.

A chapter is longer than one request to the AI may be. Its text is cut into
parts within ``AI_SOURCE_MAX_CHARS`` and sent one after another; the questions
of a part are stored before the next part starts. How far a request is, is kept
in ``generation_jobs.params["parts"]``, so a restart, or a retry after a failed
part, goes on where it stopped and never repeats a finished part.
"""
from __future__ import annotations

import copy
import hashlib
import math
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.base import GenerationSpec, QuestionProvider
from app.ai.batched import BATCH_SIZE
from app.config import get_settings
from app.models import Course, Document, DocumentSection, GenerationJob, GenerationStatus, QuestionVersion
from app.services import generation_service, syllabus_service
from app.services.auth_service import AuthError, record_audit

KNOWN_QUESTIONS = 40   # told to the AI, so it does not write them again
KNOWN_CHARS = 120
KNOWN_TOKENS = math.ceil(KNOWN_QUESTIONS * KNOWN_CHARS / 4)
CHANGED_MSG = "The text of the chapters has changed since this request. Ask for new questions."

Piece = tuple[str, str, int]  # question type, difficulty, how many


@dataclass
class Section:
    id: int
    document_id: int
    title: str
    label: str
    chars: int

    @property
    def name(self) -> str:
        """The chapter and page, as each question shows it (120 characters)."""
        return f"{self.title[:117 - len(self.label)]}, {self.label}" if len(self.label) < 100 else self.label[:120]


@dataclass
class Chapters:
    titles: list[str]
    parts: list[list[Section]]
    mark: str  # changes when the text does
    state: dict

    def label(self, index: int) -> str:
        first, last = self.parts[index][0], self.parts[index][-1]
        return first.name if first is last else f"{first.name} to {last.label}"


def _mark(rows) -> str:
    return hashlib.sha256(repr(sorted((i, chars) for i, chars in rows)).encode()).hexdigest()[:16]


async def _current_mark(session: AsyncSession, document_ids: list[int]) -> str:
    return _mark((await session.execute(
        select(DocumentSection.id, DocumentSection.char_count).where(DocumentSection.document_id.in_(document_ids))
    )).all())


def cut(sections: list[Section], limit: int) -> list[list[Section]]:
    """Parts within the limit, in reading order; no part has two chapters."""
    parts: list[list[Section]] = []
    size = 0
    for s in sections:
        if not parts or parts[-1][-1].document_id != s.document_id or size + s.chars > limit:
            parts.append([])
            size = 0
        parts[-1].append(s)
        size += s.chars
    return parts


def share(pieces: list[Piece], sizes: list[int]) -> list[list[Piece]]:
    """What to ask of each part: spread over the text by its length, in groups
    of up to one request to the AI, with types and difficulties mixed."""
    total = sum(n for _, _, n in pieces)
    group = max(1, min(BATCH_SIZE, math.ceil(total / len(sizes))))
    groups: list[tuple[float, int, Piece]] = []
    for order, (qtype, difficulty, n) in enumerate(pieces):
        count = math.ceil(n / group)
        groups += [((i + 0.5) / count, order, (qtype, difficulty, min(group, n - i * group))) for i in range(count)]
    groups.sort(key=lambda g: g[:2])

    length = sum(sizes)
    out: list[Counter] = [Counter() for _ in sizes]
    part, end = 0, sizes[0]
    for i, (_, _, (qtype, difficulty, n)) in enumerate(groups):
        at = (i + 0.5) / len(groups) * length
        while at > end and part < len(sizes) - 1:
            part += 1
            end += sizes[part]
        out[part][(qtype, difficulty)] += n
    return [[(t, d, n) for (t, d), n in c.items()] for c in out]


def extra_tries(count: int) -> int:
    """How many more questions may be asked for, to replace duplicates and
    invalid ones. Their cost is held as well."""
    return max(5, math.ceil(count / 2))


async def prepare(
    session: AsyncSession, institution_id: int, document_ids: list[int], course: Course | None,
    pieces: list[Piece], rest: dict | None,
) -> Chapters:
    """The chapters of a request and its parts, or a refusal. ``rest`` is what
    a stopped request left to do."""
    docs = list((await session.scalars(
        select(Document).where(Document.id.in_(document_ids)).order_by(*syllabus_service.IN_ORDER, Document.id)
    )).all())
    if len(docs) != len(set(document_ids)) or any(
        d.institution_id != institution_id or d.course_id is None for d in docs
    ):
        raise AuthError(syllabus_service.NOT_FOUND_MSG, 422)
    if course is None or any(d.course_id != course.id for d in docs):
        raise AuthError(syllabus_service.WRONG_COURSE_MSG, 422)
    if any(d.text_status != "ready" for d in docs):
        raise AuthError(syllabus_service.NO_TEXT_MSG, 422)
    rows = (await session.execute(
        select(DocumentSection.id, DocumentSection.document_id, DocumentSection.label, DocumentSection.char_count)
        .where(DocumentSection.document_id.in_(document_ids)).order_by(DocumentSection.position)
    )).all()
    titles = {d.id: d.title or d.filename for d in docs}
    sections = [Section(i, doc, titles[doc], label, chars) for d in docs for i, doc, label, chars in rows if doc == d.id]
    if not sections:
        raise AuthError(syllabus_service.NO_TEXT_MSG, 422)
    parts = cut(sections, get_settings().ai_source_max_chars)
    mark = _mark((s.id, s.chars) for s in sections)
    first = 0
    if rest is not None:
        if rest["mark"] != mark:
            raise AuthError(CHANGED_MSG, 409)
        first, pieces = rest["first"], [tuple(p) for p in rest["pieces"]]
    count = sum(n for _, _, n in pieces)
    left = [list(p) for p in pieces]
    return Chapters(list(titles.values()), parts, mark, {
        "mark": mark, "total": len(parts), "first": first, "done": first, "step": 0, "gained": 0,
        "asked": 0, "limit": count + extra_tries(count), "round": left, "left": left,
    })


def source_tokens(chapters: Chapters) -> int:
    """The text goes along with every request to the AI, also for the extra tries."""
    state, first = chapters.state, chapters.state["first"]
    sizes = [sum(s.chars for s in part) for part in chapters.parts[first:]]
    tokens = sum(
        (math.ceil(size / 4) + KNOWN_TOKENS) * math.ceil(n / BATCH_SIZE)
        for size, pieces in zip(sizes, share([tuple(p) for p in state["left"]], sizes)) for _, _, n in pieces
    )
    return math.ceil(tokens * state["limit"] / max(1, sum(n for _, _, n in state["left"])))


def turn(state: dict, sizes: list[int]) -> tuple[int, list[Piece]] | None:
    """The next part and what to ask of it. After the last part, further
    rounds ask for what is still missing, until a round brings nothing or the
    allowed tries are used."""
    first = state["first"]
    span = len(sizes) - first
    while state["left"] and state["asked"] < state["limit"]:
        at = state["step"] % span
        if at == 0 and state["step"]:
            if not state["gained"]:
                return None
            state["round"], state["gained"] = state["left"], 0
        room = state["limit"] - state["asked"]
        pieces: list[Piece] = []
        for qtype, difficulty, n in share([tuple(p) for p in state["round"]], sizes[first:])[at]:
            if n := min(n, room):
                pieces.append((qtype, difficulty, n))
                room -= n
        if pieces:
            return first + at, pieces
        state["step"] += 1
        state["done"] = min(state["total"], first + state["step"])
    return None


async def _known(session: AsyncSession, part: list[Section]) -> list[str]:
    """The newest questions that were already made from this part."""
    rows = await session.scalars(
        select(QuestionVersion.text).where(
            QuestionVersion.source_document_id == part[0].document_id,
            QuestionVersion.source_section.in_({s.name for s in part} | {s.label for s in part}),
        ).order_by(QuestionVersion.id.desc()).limit(KNOWN_QUESTIONS)
    )
    return [" ".join(t.replace("<<<", "").replace(">>>", "").split())[:KNOWN_CHARS] for t in rows]


async def _specs(
    session: AsyncSession, spec: GenerationSpec, part: list[Section], pieces: list[Piece], seed: int
) -> list[GenerationSpec]:
    texts = dict((await session.execute(
        select(DocumentSection.id, DocumentSection.text).where(DocumentSection.id.in_([s.id for s in part]))
    )).all())
    if len(texts) != len(part):
        raise AuthError(CHANGED_MSG, 409)
    sources = [
        {"code": f"S{i}", "label": s.name, "text": texts[s.id].replace("<<<", "").replace(">>>", ""),
         "document_id": s.document_id, "group": s.title}
        for i, s in enumerate(part, 1)
    ]
    known = await _known(session, part)
    out = []
    for qtype, difficulty, n in pieces:
        out.append(replace(spec, question_type=qtype, difficulty=difficulty, count=n, sources=sources, known=known,
                           seed=seed))
        seed += n
    return out


async def make(
    maker: async_sessionmaker[AsyncSession],
    mine: Callable[[AsyncSession], Awaitable[GenerationJob | None]],
    *,
    chapters: Chapters,
    state: dict,
    spec: GenerationSpec,
    provider: QuestionProvider,
    outcome_ids: dict[str, int],
    for_practice: bool,
    progress: generation_service.Progress,
) -> str | None:
    """Ask for part after part and store each one. Returns why it stopped
    early, or None. ``mine`` gives the job, locked, while it is this worker's."""
    state = copy.deepcopy(state)
    if state["mark"] != chapters.mark:
        return CHANGED_MSG
    sizes = [sum(s.chars for s in part) for part in chapters.parts]
    while (now := turn(state, sizes)) is not None:
        index, pieces = now
        try:
            async with maker() as session:
                specs = await _specs(session, spec, chapters.parts[index], pieces, state["first"] * 1000 + state["asked"])
        except AuthError as exc:
            return exc.message
        reply = await generation_service.call(provider, specs, progress)
        async with maker() as session:
            job = await mine(session)
            if job is None or job.cancel_requested:
                return None  # the caller sees why
            if await _current_mark(session, job.params["document_ids"]) != chapters.mark:
                return CHANGED_MSG
            kept = Counter()
            if reply.results:
                kept = await generation_service.store_replies(
                    session, job, reply.results, spec=spec, outcome_ids=outcome_ids, for_practice=for_practice,
                    room=Counter({(t, d): n for t, d, n in state["left"]}),
                )
                job.model = reply.results[-1][1].model
            state["left"] = [[t, d, n - kept[(t, d)]] for t, d, n in state["left"] if n > kept[(t, d)]]
            state["gained"] += sum(kept.values())
            failed = None
            if reply.failed_parts and state["left"]:
                failed = f"Part {index + 1} of {state['total']} ({chapters.label(index)}) could not be made: {reply.error}"
            else:
                state["asked"] += sum(n for _, _, n in pieces)
                state["step"] += 1
                state["done"] = min(state["total"], state["first"] + state["step"])
            job.params = {**job.params, "parts": copy.deepcopy(state)}
            job.input_tokens, job.output_tokens = progress.input_tokens, progress.output_tokens
            progress.done = job.done_count = job.stored_count
            await session.commit()
        if failed:
            return failed
    return None


async def finish(session: AsyncSession, job: GenerationJob, stopped: str | None, usage: dict) -> None:
    """The end of a request: ready, partly ready or, without questions, failed.
    ``stopped`` is why it ended early; it can then be continued."""
    state = job.params["parts"]
    error = stopped
    if stopped:
        if job.stored_count:
            error = f"{stopped.rstrip('.')[:400]}. The {job.stored_count} questions made before are kept."
    elif state["left"]:
        error = (
            f"{job.stored_count} of {job.requested_count} questions were made. Further tries did not give more: "
            f"{job.duplicate_count} were already there and {job.rejected_count} could not be used."
        )
    job.params = {**job.params, "parts": {
        **state, "stopped": bool(stopped),
        **({} if stopped else {"done": state["total"]}),
    }}
    if job.stored_count:
        await generation_service.complete(session, job, error=error, usage=usage)
        return
    await generation_service.end(session, job, status=GenerationStatus.failed, error=error, usage=usage)
    await record_audit(session, "ai.generation_failed", actor_user_id=job.requested_by_user_id,
                       institution_id=job.institution_id, detail={"provider": job.provider})


def can_continue(job: GenerationJob) -> bool:
    """A request that stopped after some questions, and was not continued yet."""
    state = (job.params or {}).get("parts")
    return bool(
        state and state["left"] and job.stored_count and not state.get("continued")
        and (job.status == GenerationStatus.cancelled.value
             or (job.status == GenerationStatus.completed.value and state.get("stopped")))
    )


async def mark_continued(session: AsyncSession, job_id: int) -> None:
    """Its rest is asked for now, so it cannot be asked for a second time."""
    job = await session.get(GenerationJob, job_id)
    job.params = {**job.params, "parts": {**job.params["parts"], "continued": True}}


def rest_of(job: GenerationJob) -> dict | None:
    """What a stopped request left to do, for a new one."""
    state = (job.params or {}).get("parts")
    if state is None or not (job.stored_count or (job.request or {}).get("rest")):
        return None
    span = state["total"] - state["first"]
    return {"of": job.id, "mark": state["mark"], "first": state["first"] + state["step"] % span, "pieces": state["left"]}
