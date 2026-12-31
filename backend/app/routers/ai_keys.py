"""US-59: AI provider keys. The Super Admin manages the platform's keys and
whether a college may use its own; a College Admin manages the college's own."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.db import get_session
from app.dependencies import require_institution_admin, require_super_admin
from app.schemas import CurrentUser
from app.schemas_ai import AiKeyIn, AiModelsIn, OwnKeyAllowedIn
from app.services import ai_key_service as service
from app.services.auth_service import AuthError

admin_router = APIRouter(prefix="/admin/ai/keys", tags=["ai-keys"])
college_router = APIRouter(prefix="/institutions/{institution_id}/ai/keys", tags=["ai-keys"])

DbDep = Annotated[AsyncSession, Depends(get_session)]
SuperAdmin = Annotated[CurrentUser, Depends(require_super_admin())]
CollegeAdmin = Annotated[CurrentUser, Depends(require_institution_admin())]


async def _run(session: AsyncSession, call):
    try:
        result = await call
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return result


async def _limit(user_id: int) -> None:
    await rate_limit.enforce(f"ai-key-check:{user_id}", 30, 3600, "Too many key checks. Try again later.")


async def _save(session, current, institution_id, provider, payload: AiKeyIn):
    return await _run(session, service.save_key(
        session, actor_id=current.id, institution_id=institution_id, provider=provider,
        api_key=payload.api_key, model=payload.model, in_use=payload.in_use, chat_model=payload.chat_model,
        scan_model=payload.scan_model,
    ))


async def _delete(session, current, institution_id, provider) -> Response:
    await _run(session, service.delete_key(
        session, actor_id=current.id, institution_id=institution_id, provider=provider))
    return Response(status_code=204)


async def _test(session, current, institution_id, provider) -> dict:
    await _limit(current.id)
    return await _run(session, service.test_key(
        session, actor_id=current.id, institution_id=institution_id, provider=provider))


async def _models(session, current, institution_id, provider, payload: AiModelsIn) -> dict:
    await _limit(current.id)
    return {"models": await _run(session, service.list_models(
        session, institution_id=institution_id, provider=provider, api_key=payload.api_key))}


# --- Platform (Super Admin) ---


@admin_router.get("")
async def platform_keys(_: SuperAdmin, session: DbDep) -> dict:
    return await _run(session, service.list_keys(session, None))


@admin_router.put("/colleges/{institution_id}")
async def put_college_allowed(
    institution_id: int, payload: OwnKeyAllowedIn, current: SuperAdmin, session: DbDep
) -> dict:
    return await _run(session, service.set_allowed(
        session, actor_id=current.id, institution_id=institution_id, allowed=payload.allowed))


@admin_router.put("/{provider}")
async def put_platform_key(provider: str, payload: AiKeyIn, current: SuperAdmin, session: DbDep) -> dict:
    return await _save(session, current, None, provider, payload)


@admin_router.delete("/{provider}", status_code=204)
async def delete_platform_key(provider: str, current: SuperAdmin, session: DbDep) -> Response:
    return await _delete(session, current, None, provider)


@admin_router.post("/{provider}/test")
async def test_platform_key(provider: str, current: SuperAdmin, session: DbDep) -> dict:
    return await _test(session, current, None, provider)


@admin_router.post("/{provider}/models")
async def platform_models(provider: str, payload: AiModelsIn, current: SuperAdmin, session: DbDep) -> dict:
    return await _models(session, current, None, provider, payload)


# --- A college's own key (College Admin) ---


@college_router.get("")
async def college_keys(institution_id: int, _: CollegeAdmin, session: DbDep) -> dict:
    return await _run(session, service.list_keys(session, institution_id))


@college_router.put("/{provider}")
async def put_college_key(
    institution_id: int, provider: str, payload: AiKeyIn, current: CollegeAdmin, session: DbDep
) -> dict:
    return await _save(session, current, institution_id, provider, payload)


@college_router.delete("/{provider}", status_code=204)
async def delete_college_key(
    institution_id: int, provider: str, current: CollegeAdmin, session: DbDep
) -> Response:
    return await _delete(session, current, institution_id, provider)


@college_router.post("/{provider}/test")
async def test_college_key(institution_id: int, provider: str, current: CollegeAdmin, session: DbDep) -> dict:
    return await _test(session, current, institution_id, provider)


@college_router.post("/{provider}/models")
async def college_models(
    institution_id: int, provider: str, payload: AiModelsIn, current: CollegeAdmin, session: DbDep
) -> dict:
    return await _models(session, current, institution_id, provider, payload)
