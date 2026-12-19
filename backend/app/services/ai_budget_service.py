"""Monthly AI budgets per college, model prices and spend (US-36).

Costs are in INR. A generation job's tokens are valued with the price set for
its provider and model, and the cost is added to the college's spend for the
current month in the college's own time zone. US-37 will reserve budget
against the same `ai_monthly_spend` row before calling the provider.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AiModelPrice,
    AiMonthlySpend,
    AiPlatformSettings,
    GenerationJob,
    Institution,
)
from app.services.auth_service import AuthError, record_audit

# Used only when the settings row is missing (the migration seeds it).
FALLBACK_DEFAULT_BUDGET = Decimal("1000.00")
_MILLION = Decimal(1_000_000)
_COST_STEP = Decimal("0.0001")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _money(value: Decimal | None) -> str | None:
    return None if value is None else str(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def month_start(time_zone: str | None, now: datetime | None = None) -> date:
    """First day of the current month in the given time zone."""
    local = (now or _utcnow()).astimezone(_zone(time_zone))
    return local.date().replace(day=1)


# --- Platform default -------------------------------------------------------


async def get_default_budget(session: AsyncSession) -> Decimal:
    row = await session.get(AiPlatformSettings, 1)
    return row.default_college_budget_inr if row else FALLBACK_DEFAULT_BUDGET


async def set_default_budget(session: AsyncSession, *, actor_id: int, amount: Decimal) -> Decimal:
    row = await session.get(AiPlatformSettings, 1, with_for_update=True)
    previous = row.default_college_budget_inr if row else FALLBACK_DEFAULT_BUDGET
    if row is None:
        row = AiPlatformSettings(id=1, default_college_budget_inr=amount)
        session.add(row)
    row.default_college_budget_inr = amount
    row.updated_at = _utcnow()
    row.updated_by_user_id = actor_id
    await record_audit(
        session,
        "ai.default_budget_changed",
        actor_user_id=actor_id,
        detail={"previous": _money(previous), "new": _money(amount)},
    )
    await session.flush()
    return amount


# --- College budgets --------------------------------------------------------


async def college_budget(session: AsyncSession, institution: Institution) -> Decimal:
    if institution.ai_monthly_budget_inr is not None:
        return institution.ai_monthly_budget_inr
    return await get_default_budget(session)


async def set_college_budget(
    session: AsyncSession, *, actor_id: int, institution_id: int, amount: Decimal
) -> Institution:
    inst = await session.get(Institution, institution_id, with_for_update=True)
    if inst is None:
        raise AuthError("College not found", 404)
    previous = await college_budget(session, inst)
    inst.ai_monthly_budget_inr = amount
    await record_audit(
        session,
        "ai.budget_changed",
        actor_user_id=actor_id,
        institution_id=inst.id,
        target=f"institution:{inst.id}",
        detail={"previous": _money(previous), "new": _money(amount)},
    )
    await session.flush()
    return inst


async def month_spend(session: AsyncSession, institution: Institution) -> tuple[date, Decimal, int]:
    month = month_start(institution.time_zone)
    row = await session.get(AiMonthlySpend, (institution.id, month))
    if row is None:
        return month, Decimal("0"), 0
    return month, row.spent_inr, row.job_count


async def budgets_overview(session: AsyncSession) -> list[dict]:
    """Every college with its budget and this month's spend."""
    default = await get_default_budget(session)
    institutions = list(
        (await session.execute(select(Institution).order_by(Institution.name))).scalars()
    )
    months = {i.id: month_start(i.time_zone) for i in institutions}
    spend: dict[tuple[int, date], AiMonthlySpend] = {}
    if institutions:
        rows = await session.execute(
            select(AiMonthlySpend).where(
                AiMonthlySpend.institution_id.in_(list(months)),
                AiMonthlySpend.month.in_(set(months.values())),
            )
        )
        spend = {(r.institution_id, r.month): r for r in rows.scalars()}
    out = []
    for inst in institutions:
        month = months[inst.id]
        row = spend.get((inst.id, month))
        budget = inst.ai_monthly_budget_inr if inst.ai_monthly_budget_inr is not None else default
        out.append(
            {
                "institution_id": inst.id,
                "name": inst.name,
                "code": inst.code,
                "status": inst.status,
                "time_zone": inst.time_zone,
                "monthly_budget_inr": _money(budget),
                "uses_default": inst.ai_monthly_budget_inr is None,
                "month": month.isoformat(),
                "spent_inr": _money(row.spent_inr if row else Decimal("0")),
                "job_count": row.job_count if row else 0,
            }
        )
    return out


# --- Model prices -----------------------------------------------------------


def _price_out(p: AiModelPrice) -> dict:
    return {
        "id": p.id,
        "provider": p.provider,
        "model": p.model,
        "input_inr_per_million": str(p.input_inr_per_million),
        "output_inr_per_million": str(p.output_inr_per_million),
        "updated_at": p.updated_at,
    }


async def list_prices(session: AsyncSession) -> list[dict]:
    rows = await session.execute(
        select(AiModelPrice).order_by(AiModelPrice.provider, AiModelPrice.model)
    )
    return [_price_out(p) for p in rows.scalars()]


async def _price_exists(session: AsyncSession, provider: str, model: str, exclude_id: int | None) -> bool:
    stmt = select(AiModelPrice.id).where(
        AiModelPrice.provider == provider, AiModelPrice.model == model
    )
    if exclude_id is not None:
        stmt = stmt.where(AiModelPrice.id != exclude_id)
    return (await session.scalar(stmt)) is not None


_DUPLICATE_PRICE = "A price for this model already exists"


async def create_price(session: AsyncSession, *, actor_id: int, data) -> dict:
    if await _price_exists(session, data.provider, data.model, None):
        raise AuthError(_DUPLICATE_PRICE, 409)
    price = AiModelPrice(
        provider=data.provider,
        model=data.model,
        input_inr_per_million=data.input_inr_per_million,
        output_inr_per_million=data.output_inr_per_million,
        updated_at=_utcnow(),
        updated_by_user_id=actor_id,
    )
    session.add(price)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError:
        raise AuthError(_DUPLICATE_PRICE, 409)
    await record_audit(
        session,
        "ai.price_created",
        actor_user_id=actor_id,
        target=f"ai_model_price:{price.id}",
        detail={
            "provider": price.provider,
            "model": price.model,
            "input_inr_per_million": str(price.input_inr_per_million),
            "output_inr_per_million": str(price.output_inr_per_million),
        },
    )
    await session.flush()
    return _price_out(price)


async def update_price(session: AsyncSession, *, actor_id: int, price_id: int, data) -> dict:
    price = await session.get(AiModelPrice, price_id, with_for_update=True)
    if price is None:
        raise AuthError("Price not found", 404)
    if await _price_exists(session, data.provider, data.model, price.id):
        raise AuthError(_DUPLICATE_PRICE, 409)
    previous = _price_out(price)
    price.provider = data.provider
    price.model = data.model
    price.input_inr_per_million = data.input_inr_per_million
    price.output_inr_per_million = data.output_inr_per_million
    price.updated_at = _utcnow()
    price.updated_by_user_id = actor_id
    await session.flush()
    current = _price_out(price)
    keys = ("provider", "model", "input_inr_per_million", "output_inr_per_million")
    await record_audit(
        session,
        "ai.price_updated",
        actor_user_id=actor_id,
        target=f"ai_model_price:{price.id}",
        detail={
            "previous": {k: previous[k] for k in keys},
            "new": {k: current[k] for k in keys},
        },
    )
    await session.flush()
    return current


async def delete_price(session: AsyncSession, *, actor_id: int, price_id: int) -> None:
    price = await session.get(AiModelPrice, price_id)
    if price is None:
        raise AuthError("Price not found", 404)
    await record_audit(
        session,
        "ai.price_deleted",
        actor_user_id=actor_id,
        target=f"ai_model_price:{price.id}",
        detail={"provider": price.provider, "model": price.model},
    )
    await session.delete(price)
    await session.flush()


async def price_for(session: AsyncSession, provider: str, model: str | None) -> AiModelPrice | None:
    if not model:
        return None
    return await session.scalar(
        select(AiModelPrice).where(AiModelPrice.provider == provider, AiModelPrice.model == model)
    )


# --- Charging a job ---------------------------------------------------------


def _tokens(usage: dict | None, *names: str) -> int:
    for name in names:
        value = (usage or {}).get(name)
        if value is not None:
            try:
                return max(int(value), 0)
            except (TypeError, ValueError):
                return 0
    return 0


def cost_of(price: AiModelPrice, input_tokens: int, output_tokens: int) -> Decimal:
    cost = (
        Decimal(input_tokens) * price.input_inr_per_million
        + Decimal(output_tokens) * price.output_inr_per_million
    ) / _MILLION
    return cost.quantize(_COST_STEP, rounding=ROUND_HALF_UP)


async def _spend_row(session: AsyncSession, institution_id: int, month: date) -> AiMonthlySpend:
    """The college's spend row for the month, locked for update."""
    stmt = (
        select(AiMonthlySpend)
        .where(AiMonthlySpend.institution_id == institution_id, AiMonthlySpend.month == month)
        .with_for_update()
    )
    row = await session.scalar(stmt)
    if row is not None:
        return row
    try:
        async with session.begin_nested():
            row = AiMonthlySpend(
                institution_id=institution_id,
                month=month,
                spent_inr=Decimal("0"),
                job_count=0,
                updated_at=_utcnow(),
            )
            session.add(row)
            await session.flush()
        return row
    except IntegrityError:
        # Another request created it first; lock and use theirs.
        return (await session.execute(stmt.execution_options(populate_existing=True))).scalar_one()


async def charge_job(session: AsyncSession, job: GenerationJob, usage: dict | None) -> None:
    """Record the job's tokens and INR cost, and add it to the college's month.

    A model with no price keeps cost_inr NULL, so the gap is visible instead of
    being counted as free.
    """
    job.input_tokens = _tokens(usage, "prompt_tokens", "input_tokens")
    job.output_tokens = _tokens(usage, "completion_tokens", "output_tokens")
    price = await price_for(session, job.provider, job.model)
    job.cost_inr = cost_of(price, job.input_tokens, job.output_tokens) if price else None
    if job.institution_id is None or job.is_global:
        return  # global library jobs use the platform budget (later story)
    inst = await session.get(Institution, job.institution_id)
    if inst is None:
        return
    month = month_start(inst.time_zone)
    job.spend_month = month
    row = await _spend_row(session, inst.id, month)
    row.spent_inr = (row.spent_inr or Decimal("0")) + (job.cost_inr or Decimal("0"))
    row.job_count = (row.job_count or 0) + 1
    row.updated_at = _utcnow()
    await session.flush()
