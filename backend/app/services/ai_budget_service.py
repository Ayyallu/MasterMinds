"""Monthly AI budgets per college, model prices and spend (US-36, US-37, US-38).

Costs are in INR. Before a college job calls the provider, its estimated cost
is reserved against the college's month under a row lock on
`ai_monthly_spend`, and refused if it would exceed the budget (US-37). When
the job ends the reservation is replaced by the actual cost (tokens valued
with the model's price), or released if the job failed. Months follow the
college's time zone.

US-38: a month's one-off top-ups are added to the budget, and the first job
that brings spend to 80% of it marks the month warned (one email round per
month; a top-up that drops usage below 80% re-arms the warning).
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import (
    AiModelPrice,
    AiMonthlySpend,
    AiPlatformSettings,
    GenerationJob,
    GenerationStatus,
    Institution,
    InstitutionMembership,
    Role,
    RoleName,
    User,
    UserRole,
    UserStatus,
)
from app.services.auth_service import AuthError, record_audit

# Used only when the settings row is missing (the migration seeds it).
FALLBACK_DEFAULT_BUDGET = Decimal("1000.00")
_MILLION = Decimal(1_000_000)
_COST_STEP = Decimal("0.0001")
_ZERO = Decimal("0")

BUDGET_USED_UP = "Your college's AI budget for this month is used up. Ask your College Admin."
MODEL_NOT_PRICED = (
    "AI generation is paused until the Super Admin sets a price for this AI model."
)
# Estimate per requested question when a model has no history yet.
FALLBACK_INPUT_TOKENS = 300
FALLBACK_OUTPUT_TOKENS = 400
# Recent completed jobs used for the average, and the safety margin on it.
ESTIMATE_SAMPLE_JOBS = 20
ESTIMATE_MARGIN = Decimal("1.25")
# A reservation older than this belongs to a job that never finished.
STALE_RESERVATION = timedelta(hours=1)
STALE_BACKGROUND = timedelta(minutes=15)
WARN_AT = Decimal("0.80")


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
                "reserved_inr": _money(row.reserved_inr if row else Decimal("0")),
                "topup_inr": _money(row.topup_inr if row else Decimal("0")),
                "effective_budget_inr": _money(budget + (row.topup_inr if row else Decimal("0"))),
                "job_count": row.job_count if row else 0,
            }
        )
    return out


# --- US-38: top-ups, status and the 80% warning -----------------------------


async def add_topup(
    session: AsyncSession, *, actor_id: int, institution_id: int, amount: Decimal, reason: str
) -> dict:
    """A one-off top-up for the college's current month, audited with the reason."""
    inst = await session.get(Institution, institution_id)
    if inst is None:
        raise AuthError("College not found", 404)
    month = month_start(inst.time_zone)
    row = await _spend_row(session, inst.id, month)
    row.topup_inr = (row.topup_inr or _ZERO) + amount
    row.updated_at = _utcnow()
    effective = await college_budget(session, inst) + row.topup_inr
    if row.warned_at is not None and (row.spent_inr or _ZERO) < effective * WARN_AT:
        row.warned_at = None  # back under 80%: warn again if it is reached later
    await record_audit(
        session, "ai.budget_topup", actor_user_id=actor_id, institution_id=inst.id,
        target=f"month:{month.isoformat()}",
        detail={"amount_inr": _money(amount), "reason": reason, "month": month.isoformat(),
                "topup_total_inr": _money(row.topup_inr), "effective_budget_inr": _money(effective)},
    )
    await session.flush()
    return await college_status(session, inst)


async def college_status(session: AsyncSession, institution: Institution) -> dict:
    """This month's budget, top-ups, spend and warning state for the AI page."""
    month = month_start(institution.time_zone)
    row = await session.get(AiMonthlySpend, (institution.id, month))
    budget = await college_budget(session, institution)
    topup = row.topup_inr if row else _ZERO
    spent = row.spent_inr if row else _ZERO
    reserved = row.reserved_inr if row else _ZERO
    effective = budget + topup
    used = spent + reserved
    percent = int((used / effective * 100).to_integral_value(rounding=ROUND_HALF_UP)) if effective > 0 else (100 if used > 0 else 0)
    return {
        "month": month.isoformat(),
        "budget_inr": _money(budget),
        "topup_inr": _money(topup),
        "effective_budget_inr": _money(effective),
        "spent_inr": _money(spent),
        "reserved_inr": _money(reserved),
        "percent_used": percent,
        "warning": used > _ZERO and used >= effective * WARN_AT,
        "used_up": used > _ZERO and used >= effective,
    }


async def warning_recipients(session: AsyncSession, institution_id: int) -> tuple[list[str], list[str]]:
    """Active College Admins of the college, and active Super Admins (emails only)."""
    admins = await session.scalars(
        select(User.email)
        .join(InstitutionMembership, InstitutionMembership.user_id == User.id)
        .join(UserRole, (UserRole.user_id == User.id) & (UserRole.institution_id == institution_id))
        .join(Role, Role.id == UserRole.role_id)
        .where(InstitutionMembership.institution_id == institution_id,
               InstitutionMembership.status == UserStatus.active.value,
               Role.name == RoleName.institution_admin.value,
               User.status == UserStatus.active.value, User.email.is_not(None))
    )
    supers = await session.scalars(
        select(User.email).where(User.is_super_admin.is_(True), User.status == UserStatus.active.value,
                                 User.email.is_not(None))
    )
    platform = set(supers.all())
    return sorted(set(admins.all()) - platform), sorted(platform)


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


def unpriced_jobs():
    """SQL count of jobs whose model had no price. A job on the college's own
    key has no platform cost to report, so it is not one of them."""
    return func.count(GenerationJob.id).filter(
        GenerationJob.cost_inr.is_(None), GenerationJob.own_key.is_(False)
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
    # The current values, not those an earlier step of this session saw.
    row = await session.scalar(stmt.execution_options(populate_existing=True))
    if row is not None:
        return row
    try:
        async with session.begin_nested():
            row = AiMonthlySpend(
                institution_id=institution_id,
                month=month,
                spent_inr=Decimal("0"),
                reserved_inr=Decimal("0"),
                job_count=0,
                updated_at=_utcnow(),
            )
            session.add(row)
            await session.flush()
        return row
    except IntegrityError:
        # Another request created it first; lock and use theirs.
        return (await session.execute(stmt.execution_options(populate_existing=True))).scalar_one()


async def _tokens_per_question(session: AsyncSession, provider: str, model: str) -> tuple[Decimal, Decimal]:
    """Average tokens per requested question over recent completed jobs on
    this model, with a margin; a fixed fallback before there is history."""
    recent = (
        select(
            GenerationJob.input_tokens.label("i"),
            GenerationJob.output_tokens.label("o"),
            GenerationJob.requested_count.label("n"),
        )
        .where(
            GenerationJob.provider == provider,
            GenerationJob.model == model,
            GenerationJob.kind == "questions",
            GenerationJob.status == GenerationStatus.completed.value,
            (GenerationJob.input_tokens + GenerationJob.output_tokens) > 0,
            GenerationJob.requested_count > 0,
        )
        .order_by(GenerationJob.id.desc())
        .limit(ESTIMATE_SAMPLE_JOBS)
        .subquery()
    )
    i, o, n = (
        await session.execute(
            select(func.sum(recent.c.i), func.sum(recent.c.o), func.sum(recent.c.n))
        )
    ).one()
    if not n:
        return Decimal(FALLBACK_INPUT_TOKENS), Decimal(FALLBACK_OUTPUT_TOKENS)
    return (
        Decimal(i or 0) / Decimal(n) * ESTIMATE_MARGIN,
        Decimal(o or 0) / Decimal(n) * ESTIMATE_MARGIN,
    )


async def estimate_cost(
    session: AsyncSession, provider, count: int, extra_input_tokens: int = 0
) -> Decimal | None:
    """Estimated INR cost of generating `count` questions, or None when the
    model has no price."""
    price = await price_for(session, provider.name, provider.model)
    if price is None:
        return None
    per_in, per_out = await _tokens_per_question(session, provider.name, provider.model)
    return cost_of(
        price,
        math.ceil(per_in * count) + extra_input_tokens,
        math.ceil(per_out * count),
    )


async def reserve(
    session: AsyncSession, *, institution_id: int, provider, count: int,
    extra_input_tokens: int = 0, tokens: tuple[int, int] | None = None,
) -> tuple[date, Decimal] | None:
    """Hold the estimated cost against the college's month, or refuse.

    Runs under a row lock on the month's spend row, so two requests cannot
    both see the same headroom. Returns (month, amount), or None for a
    provider that costs nothing. The caller commits promptly to release the
    lock before calling the provider. ``tokens`` (input, output) is the
    estimate of a request that is not for ``count`` new questions.
    """
    if not provider.billable or provider.own_key:
        return None  # free, or paid by the college on its own key (US-59)
    if tokens is None:
        estimate = await estimate_cost(session, provider, count, extra_input_tokens)
    else:
        price = await price_for(session, provider.name, provider.model)
        estimate = cost_of(price, *tokens) if price else None
    if estimate is None:
        raise AuthError(MODEL_NOT_PRICED, 503)
    inst = await session.get(Institution, institution_id)
    if inst is None:
        raise AuthError("College not found", 404)
    month = month_start(inst.time_zone)
    row = await _spend_row(session, inst.id, month)
    budget = await college_budget(session, inst) + (row.topup_inr or _ZERO)
    committed = (row.spent_inr or _ZERO) + (row.reserved_inr or _ZERO)
    if committed + estimate > budget:
        raise AuthError(BUDGET_USED_UP, 403)
    row.reserved_inr = (row.reserved_inr or _ZERO) + estimate
    row.updated_at = _utcnow()
    await session.flush()
    return month, estimate


async def _drop_reservation(session: AsyncSession, job: GenerationJob) -> AiMonthlySpend | None:
    """Take the job's reservation off its month row; returns the locked row."""
    if job.institution_id is None or job.spend_month is None:
        return None
    row = await _spend_row(session, job.institution_id, job.spend_month)
    held = job.reserved_inr or _ZERO
    row.reserved_inr = max((row.reserved_inr or _ZERO) - held, _ZERO)
    row.updated_at = _utcnow()
    return row


async def release(session: AsyncSession, job: GenerationJob) -> None:
    """A failed job spends nothing: give its reservation back."""
    await _drop_reservation(session, job)
    await session.flush()


async def charge_job(session: AsyncSession, job: GenerationJob, usage: dict | None) -> bool:
    """Record the job's tokens and INR cost, and settle it on the college's month.

    The reservation (if any) is replaced by the actual cost, in the month the
    reservation was made. A model with no price keeps cost_inr NULL, so the
    gap is visible instead of being counted as free.
    """
    job.input_tokens = _tokens(usage, "prompt_tokens", "input_tokens")
    job.output_tokens = _tokens(usage, "completion_tokens", "output_tokens")
    price = None if job.own_key else await price_for(session, job.provider, job.model)
    job.cost_inr = cost_of(price, job.input_tokens, job.output_tokens) if price else None
    if job.institution_id is None or job.is_global:
        # Global library jobs are reported against the platform budget (US-39)
        # by UTC month; they are not limited yet.
        if job.spend_month is None:
            job.spend_month = month_start("UTC")
        return False
    inst = await session.get(Institution, job.institution_id)
    if inst is None:
        return False
    if job.spend_month is None:
        job.spend_month = month_start(inst.time_zone)
    row = await _drop_reservation(session, job)
    row.spent_inr = (row.spent_inr or _ZERO) + (job.cost_inr or _ZERO)
    row.job_count = (row.job_count or 0) + 1
    if job.own_key:
        await session.flush()
        return False  # counted, but nothing was spent from the platform budget
    crossed = await _mark_warning(session, inst, row)
    await session.flush()
    return crossed


async def _mark_warning(session: AsyncSession, inst: Institution, row: AiMonthlySpend) -> bool:
    """US-38: True for the one charge that brings the (locked) month to 80%."""
    if row.warned_at is not None or not row.spent_inr > _ZERO:
        return False
    effective = await college_budget(session, inst) + (row.topup_inr or _ZERO)
    if row.spent_inr < effective * WARN_AT:
        return False
    row.warned_at = _utcnow()
    await record_audit(
        session, "ai.budget_warning", institution_id=inst.id, target=f"month:{row.month.isoformat()}",
        detail={"spent_inr": _money(row.spent_inr), "budget_inr": _money(effective), "threshold": "80%"},
    )
    return True


async def release_stale_reservations(
    maker: async_sessionmaker[AsyncSession], now: datetime | None = None
) -> int:
    """Fail jobs that have held a reservation for over an hour (the request
    died mid-call) and give the budget back. Returns how many."""
    cutoff = (now or _utcnow()) - STALE_RESERVATION
    async with maker() as session:
        ids = list(
            (
                await session.execute(
                    select(GenerationJob.id).where(
                        GenerationJob.status == GenerationStatus.running.value,
                        or_(
                            and_(
                                GenerationJob.created_at < cutoff,
                                # Own-key jobs hold nothing but can be cut off the same way.
                                GenerationJob.reserved_inr.is_not(None) | GenerationJob.own_key.is_(True),
                                # Jobs of the queue have their own sign of life (generation_queue).
                                GenerationJob.worker.is_(None),
                            ),
                            # Work in the background that a restart cut off (US-111, US-113):
                            # it has its own shorter time limit (ai_job_service).
                            and_(
                                GenerationJob.created_at < (now or _utcnow()) - STALE_BACKGROUND,
                                GenerationJob.kind != "questions",
                            ),
                        ),
                    )
                )
            ).scalars()
        )
    released = 0
    for job_id in ids:
        async with maker() as session:
            job = await session.get(GenerationJob, job_id, with_for_update=True)
            if job is None or job.status != GenerationStatus.running.value:
                continue
            job.status = GenerationStatus.failed.value
            job.error = (
                "The job did not finish." if job.own_key
                else "The job did not finish; its budget reservation was released."
            )
            job.finished_at = _utcnow()
            await release(session, job)
            await record_audit(
                session,
                "ai.reservation_released",
                institution_id=job.institution_id,
                target=f"generation_job:{job.id}",
                detail={"reserved_inr": _money(job.reserved_inr or _ZERO), "automatic": True},
            )
            await session.commit()
            released += 1
    return released
