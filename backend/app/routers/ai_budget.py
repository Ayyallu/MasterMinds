"""US-36/US-38: Super Admin AI budgets per college, top-ups and model prices (INR)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.dependencies import require_super_admin
from app.schemas import CurrentUser
from app.schemas_ai import BudgetIn, DefaultBudgetIn, GlobalBudgetIn, ModelPriceIn, TopupIn
from app.services import ai_budget_service, ai_usage_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/admin/ai", tags=["ai-budget"])

DbDep = Annotated[AsyncSession, Depends(get_session)]
SuperAdmin = Annotated[CurrentUser, Depends(require_super_admin())]


def _http(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


def _active_model() -> tuple[str, str]:
    s = get_settings()
    return s.ai_provider, (s.nvidia_model if s.ai_provider == "nvidia" else "mock-1")


@router.get("/budgets")
async def get_budgets(_: SuperAdmin, session: DbDep) -> dict:
    """Platform default, every college's budget and this month's spend, and
    whether the active model has a price."""
    provider, model = _active_model()
    price = await ai_budget_service.price_for(session, provider, model)
    default = await ai_budget_service.get_default_budget(session)
    return {
        "default_college_budget_inr": str(default),
        "active_provider": provider,
        "active_model": model,
        "active_model_priced": price is not None,
        "colleges": await ai_budget_service.budgets_overview(session),
    }


@router.put("/default-budget")
async def put_default_budget(payload: DefaultBudgetIn, current: SuperAdmin, session: DbDep) -> dict:
    amount = await ai_budget_service.set_default_budget(
        session, actor_id=current.id, amount=payload.default_college_budget_inr
    )
    await session.commit()
    return {"default_college_budget_inr": str(amount)}


@router.put("/budgets/{institution_id}")
async def put_college_budget(
    institution_id: int, payload: BudgetIn, current: SuperAdmin, session: DbDep
) -> dict:
    try:
        inst = await ai_budget_service.set_college_budget(
            session,
            actor_id=current.id,
            institution_id=institution_id,
            amount=payload.monthly_budget_inr,
        )
    except AuthError as exc:
        raise _http(exc)
    await session.commit()
    return {"institution_id": inst.id, "monthly_budget_inr": str(inst.ai_monthly_budget_inr)}


@router.post("/budgets/{institution_id}/topups")
async def post_topup(
    institution_id: int, payload: TopupIn, current: SuperAdmin, session: DbDep
) -> dict:
    """US-38: add a one-off top-up to the college's budget for this month."""
    try:
        status = await ai_budget_service.add_topup(
            session,
            actor_id=current.id,
            institution_id=institution_id,
            amount=payload.amount_inr,
            reason=payload.reason,
        )
    except AuthError as exc:
        raise _http(exc)
    await session.commit()
    return status


@router.get("/usage")
async def get_usage(_: SuperAdmin, session: DbDep) -> dict:
    """US-39: spend per college this month, colleges at or above 80%, and
    global-library spend against the platform budget."""
    return await ai_usage_service.platform_usage(session)


@router.put("/global-budget")
async def put_global_budget(payload: GlobalBudgetIn, current: SuperAdmin, session: DbDep) -> dict:
    amount = await ai_usage_service.set_global_budget(
        session, actor_id=current.id, amount=payload.global_monthly_budget_inr
    )
    await session.commit()
    return {"global_monthly_budget_inr": None if amount is None else str(amount)}


@router.get("/prices")
async def get_prices(_: SuperAdmin, session: DbDep) -> list[dict]:
    return await ai_budget_service.list_prices(session)


@router.post("/prices", status_code=201)
async def post_price(payload: ModelPriceIn, current: SuperAdmin, session: DbDep) -> dict:
    try:
        out = await ai_budget_service.create_price(session, actor_id=current.id, data=payload)
    except AuthError as exc:
        raise _http(exc)
    await session.commit()
    return out


@router.put("/prices/{price_id}")
async def put_price(price_id: int, payload: ModelPriceIn, current: SuperAdmin, session: DbDep) -> dict:
    try:
        out = await ai_budget_service.update_price(
            session, actor_id=current.id, price_id=price_id, data=payload
        )
    except AuthError as exc:
        raise _http(exc)
    await session.commit()
    return out


@router.delete("/prices/{price_id}", status_code=204)
async def delete_price(price_id: int, current: SuperAdmin, session: DbDep) -> Response:
    try:
        await ai_budget_service.delete_price(session, actor_id=current.id, price_id=price_id)
    except AuthError as exc:
        raise _http(exc)
    await session.commit()
    return Response(status_code=204)
