"""US-12: images in questions and answer options.

An upload is stored once in private storage (``app.storage``) as a
``QuestionImage`` of the college; a question version or option points at it
with its own alt text. Versions are immutable, so replacing an image means a
new version and a frozen exam keeps the image of the version it pinned.

Downloads go through ``GET /question-images/{id}``: staff of the image's
college, or a student whose own attempt pinned a version that shows it (while
the attempt is open, or once its result is released), or in a practice of their
own (US-124). Everyone else gets 404.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import scope_to_institution
from app.models import (
    AttemptStatus,
    Exam,
    ExamAttempt,
    PracticeItem,
    PracticeSession,
    QuestionImage,
    QuestionOption,
    QuestionVersion,
    RoleName,
)
from app.schemas import CurrentUser
from app.schemas_exams import PRACTICE
from app.services.auth_service import AuthError, record_audit
from app.storage import StorageError, StorageNotConfigured, get_storage, new_key

MAX_BYTES = 2 * 1024 * 1024
ALT_MAX = 300
TYPE_MSG = "Use a PNG, JPEG or WebP image up to 2 MB"
ALT_MSG = "Describe the image for screen-reader users"
NOT_FOUND_MSG = "Image not found"
SHARE_MSG = (
    "Questions with images cannot be shared to the global library yet. "
    "Remove the images in a new version to share it."
)
# Declared types a picker may send when it does not know the type; the bytes decide.
_UNKNOWN_TYPES = {"", "application/octet-stream"}
_STAFF = {RoleName.institution_admin.value, RoleName.teacher.value}


def detect_type(data: bytes) -> str | None:
    """The image type from the file's own bytes (never from its name)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def url_of(image_id: int) -> str:
    return f"/question-images/{int(image_id)}"


def image_out(image_id: int | None, alt: str | None) -> dict | None:
    """What every serializer (staff and student) shows of an image."""
    if image_id is None:
        return None
    return {"id": image_id, "url": url_of(image_id), "alt": alt or ""}


def with_image(item: dict, row) -> dict:
    """Student views: add "image" only when the question or option has one, so
    the payload is otherwise unchanged."""
    img = image_out(getattr(row, "image_id", None), getattr(row, "image_alt", None)) if row else None
    if img is not None:
        item["image"] = img
    return item


async def upload(
    session: AsyncSession,
    current: CurrentUser,
    institution_id: int,
    *,
    content: bytes,
    declared_type: str,
) -> QuestionImage:
    declared = (declared_type or "").split(";")[0].strip().lower()
    ctype = detect_type(content) if content else None
    if (
        ctype is None
        or len(content) > MAX_BYTES
        or (declared not in _UNKNOWN_TYPES and declared != ctype)
    ):
        raise AuthError(TYPE_MSG, 400)
    try:
        storage = get_storage()
    except StorageNotConfigured as exc:
        raise AuthError(str(exc), 503) from exc
    key = new_key(institution_id)
    try:
        await storage.put(key, content, ctype)
    except StorageError as exc:
        raise AuthError(f"The file could not be stored: {exc}", 503) from exc
    image = QuestionImage(
        institution_id=institution_id,
        storage_key=key,
        content_type=ctype,
        size_bytes=len(content),
        uploaded_by_user_id=current.id,
    )
    session.add(image)
    await session.flush()
    await record_audit(
        session, "question.image_uploaded", actor_user_id=current.id,
        institution_id=institution_id, target=str(image.id),
        detail={"content_type": ctype, "size_bytes": len(content), "storage": storage.name},
    )
    return image


def clean_alt(alt: str | None) -> str:
    text = " ".join((alt or "").split())
    if not text or len(text) > ALT_MAX:
        raise AuthError(ALT_MSG, 422)
    return text


async def check_refs(session: AsyncSession, institution_id: int, refs: list) -> None:
    """Every image named in a question payload is one of this college's and
    has alt text."""
    refs = [r for r in refs if r is not None]
    for r in refs:
        clean_alt(r.alt)
    ids = {r.id for r in refs}
    if not ids:
        return
    found = set((await session.scalars(
        select(QuestionImage.id).where(
            QuestionImage.id.in_(ids), QuestionImage.institution_id == institution_id
        )
    )).all())
    if found != ids:
        raise AuthError(NOT_FOUND_MSG, 404)


def payload_refs(data) -> list:
    return [getattr(data, "image", None)] + [getattr(o, "image", None) for o in data.options]


async def has_images(session: AsyncSession, version: QuestionVersion) -> bool:
    if version.image_id is not None:
        return True
    found = await session.scalar(
        select(QuestionOption.id).where(
            QuestionOption.question_version_id == version.id,
            QuestionOption.image_id.is_not(None),
        ).limit(1)
    )
    return found is not None


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def _student_may_view(session: AsyncSession, current: CurrentUser, image: QuestionImage) -> bool:
    version_ids = set((await session.scalars(
        select(QuestionVersion.id).where(QuestionVersion.image_id == image.id)
    )).all()) | set((await session.scalars(
        select(QuestionOption.question_version_id).where(QuestionOption.image_id == image.id)
    )).all())
    if not version_ids:
        return False
    now = datetime.now(timezone.utc)
    rows = (await session.execute(
        select(ExamAttempt, Exam.results_published, Exam.exam_type)
        .join(Exam, Exam.id == ExamAttempt.exam_id)
        .where(
            ExamAttempt.student_user_id == current.id,
            ExamAttempt.institution_id == image.institution_id,
            or_(
                ExamAttempt.status == AttemptStatus.in_progress.value,
                Exam.results_published.is_(True),
                Exam.exam_type == PRACTICE,  # its result opens after submitting (US-106)
            ),
        )
    )).all()
    for attempt, published, exam_type in rows:
        is_open = (
            attempt.status == AttemptStatus.in_progress.value
            and _aware(attempt.deadline_at) > now
        )
        practised = exam_type == PRACTICE and attempt.status != AttemptStatus.in_progress.value
        if not (is_open or published or practised):
            continue
        pinned = {q.get("version_id") for q in (attempt.snapshot or {}).get("questions") or []}
        if pinned & version_ids:
            return True
    # US-124: in a practice of their own, while the course is not locked by an exam.
    courses = set((await session.scalars(
        select(PracticeSession.course_id)
        .join(PracticeItem, PracticeItem.session_id == PracticeSession.id)
        .where(PracticeSession.user_id == current.id, PracticeItem.question_version_id.in_(version_ids))
    )).all())
    if courses:
        from app.services.chat_lock_service import current_lock

        lock = await current_lock(session, current)
        return any(not lock.of(c)[0] for c in courses)
    return False


async def viewable(session: AsyncSession, current: CurrentUser, image_id: int) -> QuestionImage:
    image = await session.get(QuestionImage, image_id)
    if image is None:
        raise AuthError(NOT_FOUND_MSG, 404)
    if current.is_super_admin:
        return image
    if image.institution_id not in current.institution_ids:
        raise AuthError(NOT_FOUND_MSG, 404)
    roles = set(scope_to_institution(current, image.institution_id).roles)
    if roles & _STAFF:
        return image
    if RoleName.student.value in roles and await _student_may_view(session, current, image):
        return image
    raise AuthError(NOT_FOUND_MSG, 404)


async def read(image: QuestionImage) -> bytes:
    try:
        return await get_storage().get(image.storage_key)
    except StorageNotConfigured as exc:
        raise AuthError(str(exc), 503) from exc
    except StorageError as exc:
        raise AuthError(f"The file could not be read: {exc}", 404) from exc
