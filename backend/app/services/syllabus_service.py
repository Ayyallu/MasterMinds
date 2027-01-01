"""Course syllabus documents for grounded AI generation (US-43), and the
college's own documents for the chatbot (US-65, ``for_college``).

A syllabus (PDF or plain text) is stored in the configured storage backend
(object storage when deployed) and its text is extracted once into sections:
one per PDF page, or per heading ("Unit 3", "Module II", "# Topic") in a text
file. Generation sends only the chosen sections' text. When the chosen text is
longer than ``AI_SOURCE_MAX_CHARS`` the request is refused before anything is
sent, asking for specific pages or sections.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import (
    ChatReport, Course, Document, DocumentSection, GenerationJob, GenerationStatus, QuestionVersion, RoleName,
)
from app.parsing import read_upload
from app.schemas import CurrentUser
from app.services import outcome_service
from app.services.auth_service import AuthError, record_audit
from app.storage import StorageError, StorageNotConfigured, get_storage, new_key

logger = logging.getLogger("masterminds.syllabus")

TYPE_MSG = "Upload a PDF or a plain-text file (.pdf, .txt, .md)"
EMPTY_MSG = "The file is empty"
SIZE_MSG = "The file is larger than {mb} MB"
UNREADABLE_PDF_MSG = "This PDF can't be read (it may be damaged or password-protected)"
DUPLICATE_MSG = "This file is already uploaded for this course"
COLLEGE_DUPLICATE_MSG = "This file is already uploaded"
NOT_FOUND_MSG = "Syllabus not found"
WRONG_COURSE_MSG = "Choose a syllabus of this course"
SECTIONS_MSG = "Choose pages or sections of this syllabus"
NO_TEXT_MSG = "No text has been read from this syllabus (it may be a scan). Read its scanned pages on the course page first."
TITLE_MAX = 200
#: US-134
MAX_CHAPTER = 100
CHAPTER_MSG = f"Enter a chapter number between 1 and {MAX_CHAPTER}"
CHAPTER_TAKEN_MSG = "This course already has chapter {n}. Replace its file instead."
NOT_A_CHAPTER_MSG = "Only the file of a chapter can be replaced"
RIGHTS_MSG = "Confirm that your college may use this book and send its pages to the AI provider"
MAX_PAGES = 1000
#: Sections longer than this are split so a part can still be picked.
SECTION_SPLIT_CHARS = 6000

_HEADING = re.compile(
    r"^\s*(?:#{1,3}\s+\S.*|(?:unit|module|chapter|section|part|topic|lesson|week)\s*[-:.]?\s*(?:\d+|[ivxlc]+)\b.*)$",
    re.IGNORECASE,
)


def too_long_msg(chars: int, limit: int) -> str:
    return (
        f"This text is too long to send at once ({chars:,} characters). "
        f"Choose pages or sections that add up to {limit:,} characters or less."
    )


def _clean(text: str) -> str:
    text = "".join(ch for ch in text if ch in "\n\t" or ch.isprintable())
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _split_long(label: str, text: str, page_from, page_to) -> list[dict]:
    if len(text) <= SECTION_SPLIT_CHARS:
        return [{"label": label, "text": text, "page_from": page_from, "page_to": page_to}]
    chunks: list[str] = []
    current = ""
    for para in re.split(r"\n\s*\n", text):
        while len(para) > SECTION_SPLIT_CHARS:  # one huge paragraph
            if current:
                chunks.append(current)
                current = ""
            chunks.append(para[:SECTION_SPLIT_CHARS])
            para = para[SECTION_SPLIT_CHARS:]
        if current and len(current) + len(para) + 2 > SECTION_SPLIT_CHARS:
            chunks.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        chunks.append(current)
    n = len(chunks)
    return [
        {"label": f"{label} ({i}/{n})"[:120], "text": c, "page_from": page_from, "page_to": page_to}
        for i, c in enumerate(chunks, 1)
    ]


#: A page with a picture and less text than this is a scan with a scanner's mark on it.
SCAN_MARK_CHARS = 100


def _has_picture(page) -> bool:
    """Pictures and grouped drawings, not looking into them."""
    try:
        return len(page["/Resources"]["/XObject"]) > 0
    except (KeyError, TypeError, AttributeError):
        return False


def sections_from_pdf(data: bytes) -> tuple[list[dict], int, list[int]]:
    """(sections, number of pages, pages that need reading as pictures)."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise AuthError(UNREADABLE_PDF_MSG, 400)
        pages = reader.pages
        count = len(pages)
        if count > MAX_PAGES:
            raise AuthError(f"A file can have up to {MAX_PAGES} pages", 400)
        out: list[dict] = []
        scans: list[int] = []
        for i, page in enumerate(pages, 1):
            text = _clean(page.extract_text() or "")
            if len(text) < SCAN_MARK_CHARS and _has_picture(page):
                scans.append(i)
            if text:
                out.extend(_split_long(f"Page {i}", text, i, i))
        if len(scans) == count:
            out = []  # only scanner's marks
        elif not out:
            scans = list(range(1, count + 1))  # drawn in a way not known here; empty pages cost nothing
        return out, count, scans
    except AuthError:
        raise
    except Exception as exc:  # a damaged file fails in many ways, also with pypdf's own limits
        raise AuthError(UNREADABLE_PDF_MSG, 400) from exc


def sections_from_text(text: str) -> list[dict]:
    text = _clean(text)
    if not text:
        return []
    blocks: list[tuple[str, list[str]]] = []
    current_label, current_lines = None, []
    for line in text.split("\n"):
        if len(line) <= 120 and _HEADING.match(line):
            if current_label is not None or any(l.strip() for l in current_lines):
                blocks.append((current_label or "Introduction", current_lines))
            current_label, current_lines = line.strip().lstrip("#").strip()[:100], [line]
        else:
            current_lines.append(line)
    blocks.append((current_label or ("Introduction" if blocks else "Part"), current_lines))
    out: list[dict] = []
    if len(blocks) == 1 and blocks[0][0] == "Part":
        # No headings: numbered parts of a readable size.
        chunks = _split_long("Part", "\n".join(blocks[0][1]).strip(), None, None)
        return [{**c, "label": f"Part {i}"} for i, c in enumerate(chunks, 1)]
    for label, lines in blocks:
        body = "\n".join(lines).strip()
        if body:
            out.extend(_split_long(label, body, None, None))
    return out


def extract(data: bytes, filename: str) -> tuple[str, list[dict], int | None, list[int]]:
    """(content type, sections, page count, scanned pages) decided from the
    bytes, not the client."""
    name = (filename or "").lower()
    if data.startswith(b"%PDF-"):
        return "application/pdf", *sections_from_pdf(data)
    if name.endswith(".pdf"):
        raise AuthError(UNREADABLE_PDF_MSG, 400)
    if not name.endswith((".txt", ".md", ".text")) and "." in name:
        raise AuthError(TYPE_MSG, 400)
    if b"\x00" in data:
        raise AuthError(TYPE_MSG, 400)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AuthError(TYPE_MSG, 400) from exc
    ctype = "text/markdown" if name.endswith(".md") else "text/plain"
    return ctype, sections_from_text(text), None, []


def _safe_name(filename: str) -> str:
    base = (filename or "syllabus").replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(ch for ch in base if ch.isprintable() and ch not in '"<>|:*?')
    return base[:200] or "syllabus"


async def _managed(session, current, institution_id, course_id) -> Course:
    course = await outcome_service.course_of(session, institution_id, course_id)
    if not await outcome_service.can_manage(session, current, institution_id, course):
        raise AuthError(
            "Only the College Admin, the Head of Department or faculty of this course can change its syllabus",
            403,
        )
    return course


def scanned_pages(doc: Document) -> list[int]:
    """Pages that need reading as pictures (US-135)."""
    if doc.scan_pages is not None:
        return list(doc.scan_pages)
    if doc.text_status != "no_text" or doc.content_type != "application/pdf":
        return []
    return list(range(1, (doc.page_count or 0) + 1))  # stored before US-135


def document_out(
    doc: Document, sections: list[DocumentSection], used: int = 0, scan: GenerationJob | None = None
) -> dict:
    """``scan`` is the job that reads or read its pages (US-135)."""
    reading = scan is not None and scan.status == GenerationStatus.running.value
    return {
        "id": doc.id,
        "course_id": doc.course_id,
        "title": doc.title or doc.filename,
        "chapter_no": doc.chapter_no,
        "filename": doc.filename,
        "content_type": doc.content_type,
        "size_bytes": doc.size_bytes,
        "page_count": doc.page_count,
        "text_status": "reading" if reading else doc.text_status,
        "unread_pages": scanned_pages(doc),
        "scan_error": scan.error if scan is not None and not reading else None,
        "created_at": doc.created_at,
        "questions": used,
        "shared_with_students": bool(doc.shared_with_students),
        "readable_by_students": bool(doc.readable_by_students),
        "total_chars": sum(s.char_count for s in sections),
        "sections": [
            {
                "id": s.id,
                "position": s.position,
                "label": s.label,
                "page_from": s.page_from,
                "page_to": s.page_to,
                "char_count": s.char_count,
                "preview": s.text[:240],
            }
            for s in sections
        ],
    }


async def sections_of(session: AsyncSession, document_ids: list[int]) -> dict[int, list[DocumentSection]]:
    out: dict[int, list[DocumentSection]] = {d: [] for d in document_ids}
    if not document_ids:
        return out
    rows = (await session.execute(
        select(DocumentSection)
        .where(DocumentSection.document_id.in_(document_ids))
        .order_by(DocumentSection.document_id, DocumentSection.position)
    )).scalars()
    for s in rows:
        out[s.document_id].append(s)
    return out


async def question_counts(session: AsyncSession, document_ids: list[int]) -> dict[int, int]:
    if not document_ids:
        return {}
    rows = await session.execute(
        select(QuestionVersion.source_document_id, func.count(QuestionVersion.id))
        .where(QuestionVersion.source_document_id.in_(document_ids))
        .group_by(QuestionVersion.source_document_id)
    )
    return {d: n for d, n in rows.all()}


# US-134: the chapters of the textbook in their order, then the other files.
IN_ORDER = (Document.chapter_no.is_(None), Document.chapter_no)


async def list_syllabi(session: AsyncSession, institution_id: int, course_id: int) -> list[dict]:
    await outcome_service.course_of(session, institution_id, course_id)
    docs = list((await session.execute(
        select(Document)
        .where(Document.institution_id == institution_id, Document.course_id == course_id)
        .order_by(*IN_ORDER, Document.created_at.desc(), Document.id.desc())
    )).scalars())
    ids = [d.id for d in docs]
    secs = await sections_of(session, ids)
    used = await question_counts(session, ids)
    jobs = {j.id: j for j in await session.scalars(
        select(GenerationJob).where(GenerationJob.id.in_({d.scan_job_id for d in docs if d.scan_job_id}))
    )}
    return [document_out(d, secs[d.id], used.get(d.id, 0), jobs.get(d.scan_job_id)) for d in docs]


async def upload_syllabus(
    session: AsyncSession,
    current: CurrentUser,
    institution_id: int,
    course_id: int | None,
    *,
    filename: str,
    content: bytes,
    title: str | None,
    chapter_no: int | None = None,
    rights_confirmed: bool = False,
) -> tuple[Document, list[DocumentSection]]:
    """``course_id`` None: a document about the college itself; the caller has
    checked that this is a College Admin. ``chapter_no`` (US-134): a chapter of
    the course's textbook, usually a scan."""
    if course_id is not None:
        await _managed(session, current, institution_id, course_id)
    clean_title = _clean(title or "")[:TITLE_MAX] or None
    if chapter_no is not None:
        if not 1 <= chapter_no <= MAX_CHAPTER:
            raise AuthError(CHAPTER_MSG, 422)
        if not rights_confirmed:
            raise AuthError(RIGHTS_MSG, 422)
        if await session.scalar(select(Document.id).where(
            Document.course_id == course_id, Document.chapter_no == chapter_no
        )) is not None:
            raise AuthError(CHAPTER_TAKEN_MSG.format(n=chapter_no), 409)
        clean_title = f"Chapter {chapter_no}{f': {clean_title}' if clean_title else ''}"[:TITLE_MAX]
    file = await _store(session, institution_id, course_id, filename, content)
    doc = Document(
        institution_id=institution_id,
        uploaded_by_user_id=current.id,
        course_id=course_id,
        for_college=course_id is None,
        title=clean_title,
        chapter_no=chapter_no,
        **file.columns,
    )
    session.add(doc)
    try:
        await session.flush()
    except IntegrityError as exc:  # the same chapter was added at the same moment
        await session.rollback()
        await remove_file(file.columns["storage_key"])
        raise AuthError(CHAPTER_TAKEN_MSG.format(n=chapter_no), 409) from exc
    rows = await _add_sections(session, doc, file.parts)
    await record_audit(
        session, _event(doc, "uploaded"), actor_user_id=current.id, institution_id=institution_id,
        target=str(doc.id), detail=_file_detail(doc, rows),
    )
    return doc, rows


async def replace_file(
    session: AsyncSession, current: CurrentUser, institution_id: int, document_id: int,
    *, filename: str, content: bytes, rights_confirmed: bool,
) -> tuple[Document, list[DocumentSection], str | None]:
    """US-134: a new scan of a chapter. Its questions keep their link to it.
    Students and the chatbot no longer get it, because what the person confirmed
    was about the old file. Returns also the old file's storage key, for the
    caller to remove after the commit."""
    doc = await get_syllabus(session, institution_id, document_id)
    await _managed(session, current, institution_id, doc.course_id)
    await session.refresh(doc, with_for_update=True)
    if doc.chapter_no is None:
        raise AuthError(NOT_A_CHAPTER_MSG, 409)
    if not rights_confirmed:
        raise AuthError(RIGHTS_MSG, 422)
    file = await _store(session, institution_id, doc.course_id, filename, content)
    old_key = doc.storage_key
    for name, value in file.columns.items():
        setattr(doc, name, value)
    doc.shared_with_students = doc.readable_by_students = False
    doc.shared_at = doc.shared_by_user_id = doc.readable_at = doc.readable_by_user_id = None
    await session.execute(delete(DocumentSection).where(DocumentSection.document_id == doc.id))
    rows = await _add_sections(session, doc, file.parts)
    await record_audit(
        session, _event(doc, "replaced"), actor_user_id=current.id, institution_id=institution_id,
        target=str(doc.id), detail=_file_detail(doc, rows),
    )
    return doc, rows, old_key


@dataclass
class _File:
    columns: dict  # of the Document
    parts: list[dict]


async def _store(
    session: AsyncSession, institution_id: int, course_id: int | None, filename: str, content: bytes
) -> _File:
    """Check an uploaded file, read its text and put it in the storage."""
    s = get_settings()
    if not content:
        raise AuthError(EMPTY_MSG, 400)
    if len(content) > s.upload_max_bytes:
        raise AuthError(SIZE_MSG.format(mb=s.upload_max_bytes // (1024 * 1024)), 400)
    try:
        storage = get_storage()
    except StorageNotConfigured as exc:
        raise AuthError(str(exc), 503) from exc
    digest = hashlib.sha256(content).hexdigest()
    exists = await session.scalar(
        select(Document.id).where(
            Document.institution_id == institution_id,
            Document.for_college if course_id is None else Document.course_id == course_id,
            Document.sha256 == digest,
        ).limit(1)
    )
    if exists is not None:
        raise AuthError(DUPLICATE_MSG if course_id is not None else COLLEGE_DUPLICATE_MSG, 409)
    ctype, parts, pages, scans = await read_upload(extract, content, filename)
    key = new_key(institution_id)
    try:
        await storage.put(key, content, ctype)
    except StorageError as exc:
        raise AuthError(f"The file could not be stored: {exc}", 503) from exc
    return _File({
        "filename": _safe_name(filename), "content_type": ctype, "size_bytes": len(content), "storage_key": key,
        "sha256": digest, "text_status": "ready" if parts else "no_text", "page_count": pages,
        "scan_pages": scans, "scan_job_id": None,
    }, parts)


async def _add_sections(session: AsyncSession, doc: Document, parts: list[dict]) -> list[DocumentSection]:
    rows = []
    for i, part in enumerate(parts, 1):
        row = DocumentSection(
            document_id=doc.id, position=i, label=part["label"][:120],
            page_from=part["page_from"], page_to=part["page_to"],
            text=part["text"], char_count=len(part["text"]),
        )
        session.add(row)
        rows.append(row)
    await session.flush()
    return rows


def _file_detail(doc: Document, rows: list[DocumentSection]) -> dict:
    return {
        "course_id": doc.course_id, "pages": doc.page_count, "sections": len(rows),
        "chars": sum(r.char_count for r in rows), "storage": get_storage().name,
        **({"chapter": doc.chapter_no} if doc.chapter_no is not None else {}),
    }


def _event(doc: Document, what: str) -> str:
    return f"{'college_document' if doc.for_college else 'syllabus'}.{what}"


async def get_college_document(session: AsyncSession, institution_id: int, document_id: int) -> Document:
    doc = await session.get(Document, document_id)
    if doc is None or doc.institution_id != institution_id or not doc.for_college:
        raise AuthError("Document not found", 404)
    return doc


async def list_college_documents(session: AsyncSession, institution_id: int) -> list[dict]:
    docs = list(await session.scalars(
        select(Document).where(Document.institution_id == institution_id, Document.for_college)
        .order_by(Document.created_at.desc(), Document.id.desc())
    ))
    return [
        {"id": d.id, "title": d.title or d.filename, "filename": d.filename, "text_status": d.text_status,
         "page_count": d.page_count, "size_bytes": d.size_bytes, "created_at": d.created_at,
         "published_at": d.shared_at if d.shared_with_students else None}
        for d in docs
    ]


async def _changeable(session: AsyncSession, current: CurrentUser, institution_id: int, document_id: int) -> Document:
    """A course document this person manages, or a college document of a
    College Admin."""
    doc = await session.get(Document, document_id)
    if doc is not None and doc.for_college:
        if not (current.is_super_admin or RoleName.institution_admin.value in current.roles):
            raise AuthError(NOT_FOUND_MSG, 404)
        return await get_college_document(session, institution_id, document_id)
    doc = await get_syllabus(session, institution_id, document_id)
    await _managed(session, current, institution_id, doc.course_id)
    return doc


async def get_syllabus(session: AsyncSession, institution_id: int, document_id: int) -> Document:
    doc = await session.get(Document, document_id)
    if doc is None or doc.institution_id != institution_id or doc.course_id is None:
        raise AuthError(NOT_FOUND_MSG, 404)
    return doc


async def get_section(session: AsyncSession, institution_id: int, document_id: int, section_id: int) -> DocumentSection:
    await get_syllabus(session, institution_id, document_id)
    sec = await session.get(DocumentSection, section_id)
    if sec is None or sec.document_id != document_id:
        raise AuthError("Section not found", 404)
    return sec


async def set_shared(
    session: AsyncSession, current: CurrentUser, institution_id: int, document_id: int,
    *, shared: bool, no_exam_questions: bool,
) -> Document:
    """US-61: let the chatbot answer students of the course (US-65: of the
    college) from this document, or stop it. Repeating the same choice changes nothing."""
    doc = await _changeable(session, current, institution_id, document_id)
    await session.refresh(doc, with_for_update=True)
    if shared:
        if doc.text_status != "ready":
            raise AuthError("This file has no readable text, so the chatbot cannot use it", 409)
        if not no_exam_questions:
            raise AuthError("Confirm that this file has no exam questions or answers", 422)
    if doc.shared_with_students != shared:
        doc.shared_with_students = shared
        doc.shared_at = datetime.now(timezone.utc) if shared else None
        doc.shared_by_user_id = current.id if shared else None
        await record_audit(
            session, _event(doc, "shared" if shared else "unshared"), actor_user_id=current.id,
            institution_id=institution_id, target=str(doc.id), detail={"course_id": doc.course_id},
        )
        await session.flush()
    return doc


async def set_readable(
    session: AsyncSession, current: CurrentUser, institution_id: int, document_id: int,
    *, readable: bool, no_exam_questions: bool,
) -> Document:
    """US-126: students of the course may open the file, or no longer. Needs
    neither the chatbot nor readable text (a scan is fine)."""
    doc = await get_syllabus(session, institution_id, document_id)
    await _managed(session, current, institution_id, doc.course_id)
    await session.refresh(doc, with_for_update=True)
    if readable and not no_exam_questions:
        raise AuthError("Confirm that this file has no exam questions or answers", 422)
    if doc.readable_by_students != readable:
        doc.readable_by_students = readable
        doc.readable_at = datetime.now(timezone.utc) if readable else None
        doc.readable_by_user_id = current.id if readable else None
        await record_audit(
            session, _event(doc, "opened_to_students" if readable else "closed_to_students"), actor_user_id=current.id,
            institution_id=institution_id, target=str(doc.id), detail={"course_id": doc.course_id},
        )
        await session.flush()
    return doc


async def delete_syllabus(
    session: AsyncSession, current: CurrentUser, institution_id: int, document_id: int
) -> str | None:
    """Delete the record (questions keep their text; their source link is cleared).
    Returns the storage key for the caller to remove after the commit."""
    doc = await _changeable(session, current, institution_id, document_id)
    key = doc.storage_key
    # Do not rely on the database's ON DELETE rules: clear the links ourselves.
    await session.execute(
        update(QuestionVersion)
        .where(QuestionVersion.source_document_id == doc.id)
        .values(source_document_id=None)
    )
    await session.execute(update(ChatReport).where(ChatReport.document_id == doc.id).values(document_id=None))
    await session.execute(delete(DocumentSection).where(DocumentSection.document_id == doc.id))
    await record_audit(
        session, _event(doc, "deleted"), actor_user_id=current.id, institution_id=institution_id,
        target=str(doc.id), detail={"course_id": doc.course_id},
    )
    await session.delete(doc)
    await session.flush()
    return key


async def remove_file(key: str | None) -> None:
    if not key:
        return
    try:
        await get_storage().delete(key)
    except (StorageError, StorageNotConfigured):
        logger.warning("syllabus file %s could not be removed from storage", key)


async def read_file(doc: Document) -> bytes:
    """Bytes of a stored document (object storage, or an old upload on disk)."""
    if doc.storage_key:
        try:
            return await get_storage().get(doc.storage_key)
        except StorageNotConfigured as exc:
            raise AuthError(str(exc), 503) from exc
        except StorageError as exc:
            raise AuthError(f"The file could not be read: {exc}", 404) from exc
    if doc.storage_path:
        try:
            return await asyncio.to_thread(_read_path, doc.storage_path)
        except OSError as exc:
            raise AuthError("The file is missing from storage", 404) from exc
    raise AuthError("The file is missing from storage", 404)


def _read_path(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


async def resolve_sources(
    session: AsyncSession,
    institution_id: int,
    document_id: int,
    section_ids: list[int] | None,
    course: Course | None,
) -> tuple[Document, list[DocumentSection]]:
    """The syllabus and sections a generation request may send, or a refusal.
    Nothing is sent when the chosen text is over the limit."""
    doc = await session.get(Document, document_id)
    if doc is None or doc.institution_id != institution_id or doc.course_id is None:
        raise AuthError(NOT_FOUND_MSG, 422)
    if course is not None and doc.course_id != course.id:
        raise AuthError(WRONG_COURSE_MSG, 422)
    if doc.text_status != "ready":
        raise AuthError(NO_TEXT_MSG, 422)
    sections = (await sections_of(session, [doc.id]))[doc.id]
    if section_ids:
        wanted = set(section_ids)
        if not wanted <= {s.id for s in sections}:
            raise AuthError(SECTIONS_MSG, 422)
        sections = [s for s in sections if s.id in wanted]
    limit = get_settings().ai_source_max_chars
    total = sum(s.char_count for s in sections)
    if total > limit:
        raise AuthError(too_long_msg(total, limit), 422)
    return doc, sections
