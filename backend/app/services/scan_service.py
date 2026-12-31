"""US-135: read the scanned pages of a course's file with the AI provider
(owner decision 2026-12-31).

A picture of each page that has no text goes to the provider the college uses,
with the model for scans (``ai_provider_keys.scan_model``). The cost is held and
charged like question generation (``ai_job_service``). While the job runs the
file is "reading"; a job cut off by a restart is failed by the scheduler, so a
file never stays in that state. Pages that could not be read stay in
``documents.scan_pages`` and can be sent again; pages already read are not.
"""
from __future__ import annotations

import asyncio
import io
import logging
import threading

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import scans
from app.ai.base import ProviderAuthError, ProviderError, ProviderNotConfigured, ProviderRefused
from app.models import Document, DocumentSection, GenerationJob, GenerationStatus
from app.schemas import CurrentUser
from app.services import ai_job_service, ai_key_service, generation_queue, syllabus_service
from app.services.auth_service import AuthError, record_audit

logger = logging.getLogger("masterminds.scans")

MAX_PAGES = 60  # in one go; what fits into ai_job_service.TIME_LIMIT_SECONDS
LONG_SIDE = 2000  # pixels
RIGHTS_MSG = "Confirm that your college may use this file and send its pages to the AI provider"
READING_MSG = "The pages of this file are being read"
NOTHING_MSG = "This file has no scanned pages left to read"
TOO_MANY_MSG = "This file has {n} scanned pages. Up to {max} can be read at once. Upload it chapter by chapter."
UNREADABLE_MSG = "These pages could not be read. Scan them again, straight and in good light."

MODEL_MSG = " The model for scanned pages must be able to see pictures; it is chosen on the AI keys page."

_pdfium = threading.Lock()  # the PDF library must not be used by two threads at once


def page_picture(data: bytes, page: int) -> bytes | None:
    """Page ``page`` (from 1) as a grey JPEG, or None when nothing is on it."""
    import pypdfium2

    with _pdfium:
        pdf = pypdfium2.PdfDocument(data)
        try:
            sheet = pdf[page - 1]
            # A page may claim any size; the picture is always LONG_SIDE long.
            scale = LONG_SIDE / max(*sheet.get_size(), 1)
            picture = sheet.render(scale=scale, grayscale=True).to_pil().convert("L")
        finally:
            pdf.close()
    darkest, lightest = picture.getextrema()
    if lightest - darkest < 16:
        return None  # one even colour
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=80)
    return out.getvalue()


async def choose_provider(session: AsyncSession, institution_id: int):
    try:
        return await ai_key_service.resolve(session, institution_id, scan=True) or generation_queue.get_provider()
    except ProviderNotConfigured as exc:
        raise AuthError(str(exc), 503) from exc


async def start(
    session: AsyncSession, current: CurrentUser, institution_id: int, document_id: int, *, rights_confirmed: bool
) -> tuple[Document, GenerationJob, object]:
    """Hold the cost, or refuse before anything is sent. The caller commits and
    runs ``read`` in the background."""
    doc = await syllabus_service.get_syllabus(session, institution_id, document_id)
    await syllabus_service._managed(session, current, institution_id, doc.course_id)
    await session.refresh(doc, with_for_update=True)
    if not rights_confirmed:
        raise AuthError(RIGHTS_MSG, 422)
    job = await session.get(GenerationJob, doc.scan_job_id) if doc.scan_job_id else None
    if job is not None and job.status == GenerationStatus.running.value:
        raise AuthError(READING_MSG, 409)
    pages = syllabus_service.scanned_pages(doc)
    if not pages:
        raise AuthError(NOTHING_MSG, 409)
    if len(pages) > MAX_PAGES:
        raise AuthError(TOO_MANY_MSG.format(n=len(pages), max=MAX_PAGES), 422)
    provider = await choose_provider(session, institution_id)
    job = await ai_job_service.start(
        session, kind="scan", institution_id=institution_id, actor_id=current.id, provider=provider,
        count=len(pages), tokens=scans.tokens(len(pages)), course_id=doc.course_id,
        params={"pages": len(pages), "document_id": doc.id},
    )
    doc.scan_job_id = job.id
    await record_audit(
        session, "syllabus.pages_sent_to_ai", actor_user_id=current.id, institution_id=institution_id,
        target=str(doc.id), detail={"course_id": doc.course_id, "pages": len(pages), "provider": provider.name},
    )
    await session.flush()
    return doc, job, provider


async def read(maker: async_sessionmaker[AsyncSession], provider, document_id: int, job_id: int) -> None:
    """The background part. Pages that were read are kept, also when others failed."""
    async with maker() as session:
        doc = await session.get(Document, document_id)
        if doc is None or doc.scan_job_id != job_id:
            pages, file = [], None  # deleted or replaced at once; the job still has to end
        else:
            pages, file = syllabus_service.scanned_pages(doc), doc
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    texts: dict[int, str] = {}
    failures: list[BaseException] = []

    async def one(client, page: int, used: dict) -> None:
        try:
            picture = await asyncio.to_thread(page_picture, data, page)
        except Exception:  # a damaged page fails in many ways
            return
        text = "" if picture is None else scans.parse(
            await ai_job_service.ask(provider, client, usage=used, **scans.request(picture))
        )
        if text is not None:
            texts[page] = syllabus_service._clean(text)

    if file is not None:
        try:
            data = await syllabus_service.read_file(file)
            async with asyncio.timeout(ai_job_service.TIME_LIMIT_SECONDS):
                results = await ai_job_service.ask_each(provider, pages, one, usage)
            failures = [r for r in results if isinstance(r, BaseException)]
        except TimeoutError:
            failures = [ProviderError("Reading took too long. Read the other pages again.")]
        except AuthError as exc:
            failures = [exc]
        except Exception as exc:
            logger.warning("reading document %s failed (%s)", document_id, type(exc).__name__)
            failures = [exc if isinstance(exc, ProviderError) else ProviderError("The AI could not be used")]

    left = [p for p in pages if p not in texts]
    error = None
    if left:
        error = UNREADABLE_MSG
        if failures:
            first = failures[0]
            error = str(getattr(first, "message", "") or first)
            if isinstance(first, ProviderAuthError) and not isinstance(first, ProviderRefused):
                error = error[:350] + MODEL_MSG
    async with maker() as session:
        # The document first, as in start() and when its file is replaced.
        doc = await session.get(Document, document_id, with_for_update=True)
        job = await ai_job_service.running(session, job_id)
        if job is None:
            return  # given up on meanwhile, with its reservation released
        if doc is not None and doc.scan_job_id == job_id and texts:
            await _store(session, doc, texts, left)
        await ai_job_service.finish(session, job, usage=usage, error=error, ok=bool(texts))


async def _store(session: AsyncSession, doc: Document, texts: dict[int, str], left: list[int]) -> None:
    """Put the text of these pages into the file, in page order. Sections of
    other pages keep their ids: waiting requests to the AI name them."""
    rows = list(await session.scalars(
        select(DocumentSection).where(DocumentSection.document_id == doc.id).order_by(DocumentSection.position)
    ))
    kept = []
    for row in rows:
        if texts.get(row.page_from):  # a few printed words on a scan, now read in full
            await session.delete(row)
        else:
            kept.append(row)
    new = [
        DocumentSection(document_id=doc.id, label=part["label"][:120], page_from=page, page_to=page,
                        text=part["text"], char_count=len(part["text"]))
        for page, text in sorted(texts.items()) if text
        for part in syllabus_service._split_long(f"Page {page}", text, page, page)
    ]
    for i, row in enumerate(kept, 1):
        row.position = -i  # a position may be used only once, also halfway
    await session.flush()
    # sorted() keeps the order of the parts of one page.
    for i, row in enumerate(sorted([*kept, *new], key=lambda r: r.page_from or 0), 1):
        row.position = i
        session.add(row)
    doc.scan_pages = left
    doc.text_status = "ready" if kept or new else "no_text"
    await session.flush()
