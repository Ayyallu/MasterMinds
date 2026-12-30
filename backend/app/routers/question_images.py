"""US-12: upload and view images of questions and answer options."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user, require_institution_staff
from app.schemas import CurrentUser
from app.services import question_image_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["questions"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/institutions/{institution_id}/question-images", status_code=201)
async def upload_question_image(
    institution_id: int,
    file: UploadFile = File(...),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """Staff of the college. The image is used by naming its id (with alt
    text) when a question or a new version is saved."""
    # One byte past the limit is enough to refuse an oversized file.
    content = await file.read(question_image_service.MAX_BYTES + 1)
    try:
        image = await question_image_service.upload(
            session, current, institution_id,
            content=content, declared_type=file.content_type or "",
        )
    except AuthError as exc:
        await session.rollback()
        raise _err(exc)
    await session.commit()
    return {
        "id": image.id,
        "url": question_image_service.url_of(image.id),
        "content_type": image.content_type,
        "size_bytes": image.size_bytes,
    }


@router.get("/question-images/{image_id}")
async def get_question_image(
    image_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        image = await question_image_service.viewable(session, current, image_id)
        data = await question_image_service.read(image)
    except AuthError as exc:
        raise _err(exc)
    return Response(
        content=data,
        media_type=image.content_type,
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )
