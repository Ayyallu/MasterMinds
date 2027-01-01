"""Private document storage. Files live outside the DB and are never executed."""
from __future__ import annotations

import os

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Document
from app.services.auth_service import AuthError, record_audit
from app.storage import StorageError, StorageNotConfigured, get_storage, new_key

_settings = get_settings()


def _safe_name(filename: str) -> str:
    base = os.path.basename(filename or "upload")
    # Strip any path separators / nulls; keep it simple and inert.
    return base.replace("\\", "_").replace("/", "_").replace("\x00", "")[:200] or "upload"


async def store_document(
    session: AsyncSession,
    *,
    institution_id: int,
    actor_id: int,
    filename: str,
    content_type: str,
    content: bytes,
) -> Document:
    if content_type not in _settings.upload_allowed_types:
        raise AuthError(f"Unsupported file type: {content_type}", 400)
    if len(content) == 0:
        raise AuthError("Empty file", 400)
    if len(content) > _settings.upload_max_bytes:
        raise AuthError("File exceeds maximum allowed size", 400)

    safe = _safe_name(filename)
    # US-43: the configured storage backend (object storage when deployed),
    # so the file survives restarts and redeploys.
    try:
        storage = get_storage()
        key = new_key(institution_id)
        await storage.put(key, content, content_type)
    except StorageNotConfigured as exc:
        raise AuthError(str(exc), 503) from exc
    except StorageError as exc:
        raise AuthError(f"The file could not be stored: {exc}", 503) from exc

    doc = Document(
        institution_id=institution_id,
        uploaded_by_user_id=actor_id,
        filename=safe,
        content_type=content_type,
        size_bytes=len(content),
        storage_key=key,
    )
    session.add(doc)
    await record_audit(
        session,
        "document.uploaded",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=safe,
    )
    await session.flush()
    return doc


async def get_document(
    session: AsyncSession, institution_id: int, document_id: int
) -> Document:
    doc = await session.get(Document, document_id)
    # Documents about the college itself (US-65) are the College Admins' until published.
    if doc is None or doc.institution_id != institution_id or doc.for_college:
        raise AuthError("Document not found", 404)
    return doc
