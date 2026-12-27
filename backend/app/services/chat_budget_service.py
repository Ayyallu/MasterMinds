"""US-63: how much the chatbot may be used (ADR-0007).

Checked in this order, under the lock on the college's month row that question
generation uses too, so parallel questions cannot pass a limit together:

1. questions per student per day (college time zone);
2. the chatbot's share of the monthly AI budget, then the whole budget; or,
   with the college's own AI key, a number of questions per month instead.

``reserve`` counts the question and holds the most it can cost; commit before
calling the AI. ``settle`` replaces the hold with the real cost. A question
the AI failed on does not count for the student, but tokens already used do.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import answering
from app.ai.base import ProviderNotConfigured, QuestionProvider
from app.ai.factory import get_provider
from app.models import AiMonthlySpend, ChatCharge, ChatSettings, ChatUsage, Institution
from app.services import ai_budget_service as budget
from app.services import ai_key_service, chat_search
from app.services.auth_service import AuthError, record_audit

DEFAULTS = {"daily_limit": 20, "budget_percent": 30, "monthly_questions": 2000}
DAILY_MSG = "You have asked {n} questions today, the most allowed in a day. You can ask again after midnight ({zone})."
MONTH_MSG = "The chatbot has reached its limit for this month. You can ask again next month."
NOT_PRICED = "The chatbot is paused until the Super Admin sets a price for its AI model."
# No answer takes this long (answering.TOTAL_TIMEOUT_SECONDS): the server stopped.
STALE_AFTER = timedelta(minutes=5)
KEEP_FOR = timedelta(days=7)
_ZERO = Decimal("0")


class DailyLimitReached(AuthError):
    def __init__(self, limit: int, zone: str, resets_at: datetime) -> None:
        super().__init__(DAILY_MSG.format(n=limit, zone=zone), 429)
        self.resets_at = resets_at


async def provider_for(session: AsyncSession, institution_id: int) -> QuestionProvider:
    """The college's own key, else the platform's, else the server's (US-59),
    with the chatbot's model."""
    try:
        return await ai_key_service.resolve(session, institution_id, chat=True) or get_provider()
    except ProviderNotConfigured as exc:
        raise AuthError(str(exc), 503) from exc


# Who receives a question, as the app names them before the first one (US-80).
PROVIDER_NAMES = {"nvidia": "NVIDIA", "openai": "OpenAI", "claude": "Anthropic"}


async def provider_name(session: AsyncSession, institution_id: int) -> str | None:
    """None when no outside company is set up; asking then fails or uses the
    built-in test provider."""
    try:
        provider = await provider_for(session, institution_id)
    except AuthError:
        return None
    return PROVIDER_NAMES.get(provider.name)


async def limits_of(session: AsyncSession, institution_id: int) -> dict[str, int]:
    row = await session.get(ChatSettings, institution_id)
    return {name: getattr(row, name) for name in DEFAULTS} if row else dict(DEFAULTS)


async def _college(session: AsyncSession, institution_id: int) -> Institution:
    inst = await session.get(Institution, institution_id)
    if inst is None:
        raise AuthError("College not found", 404)
    return inst


def _today(inst: Institution, now: datetime) -> tuple[date, datetime]:
    """(the college's date, when its next day starts, in UTC)."""
    zone = budget._zone(inst.time_zone)
    day = now.astimezone(zone).date()
    return day, datetime.combine(day + timedelta(days=1), time(), zone).astimezone(timezone.utc)


async def _asked(session: AsyncSession, institution_id: int, user_id: int, day: date) -> int:
    return await session.scalar(
        select(func.count()).select_from(ChatCharge).where(
            ChatCharge.institution_id == institution_id, ChatCharge.user_id == user_id,
            ChatCharge.day == day, ChatCharge.status != "failed", ChatCharge.trial.is_(False),
        )
    ) or 0


async def _month_questions(session: AsyncSession, institution_id: int, month: date) -> int:
    """Answered this month, plus those being answered now."""
    done = await session.scalar(
        select(func.sum(ChatUsage.questions)).where(
            ChatUsage.institution_id == institution_id, ChatUsage.month == month
        )
    )
    running = await session.scalar(
        select(func.count()).select_from(ChatCharge).where(
            ChatCharge.institution_id == institution_id, ChatCharge.month == month, ChatCharge.status == "pending"
        )
    )
    return (done or 0) + (running or 0)


async def _allowances(
    session: AsyncSession, inst: Institution, row: AiMonthlySpend | None, percent: int
) -> tuple[Decimal, Decimal, Decimal]:
    """(the chatbot's share in rupees, what is left of it, what is left of the
    whole budget). Top-ups count for both."""
    total = await budget.college_budget(session, inst) + (row.topup_inr if row else _ZERO)
    share = total * percent / 100
    if row is None:
        return share, share, total
    return (
        share,
        share - row.chat_spent_inr - row.chat_reserved_inr,
        total - row.spent_inr - row.reserved_inr,
    )


async def reserve(
    session: AsyncSession, *, institution_id: int, user_id: int, course_id: int | None,
    provider: QuestionProvider, tokens: tuple[int, int], trial: bool = False,
) -> ChatCharge:
    """Count the question and hold its cost, or refuse: DailyLimitReached
    (429), the month's limit (403), or no price for the model (503)."""
    inst = await _college(session, institution_id)
    now = datetime.now(timezone.utc)
    day, resets_at = _today(inst, now)
    paid_here = provider.billable and not provider.own_key
    price = await budget.price_for(session, provider.name, provider.model) if paid_here else None

    row = await budget._spend_row(session, inst.id, day.replace(day=1))
    limits = await limits_of(session, inst.id)
    if not trial and await _asked(session, inst.id, user_id, day) >= limits["daily_limit"]:
        raise DailyLimitReached(limits["daily_limit"], inst.time_zone, resets_at)
    held = _ZERO
    if provider.own_key:
        if await _month_questions(session, inst.id, row.month) >= limits["monthly_questions"]:
            raise AuthError(MONTH_MSG, 403)
    elif provider.billable:
        if price is None:
            raise AuthError(NOT_PRICED, 503)
        held = budget.cost_of(price, *tokens)
        _, share_left, total_left = await _allowances(session, inst, row, limits["budget_percent"])
        if held > min(share_left, total_left):
            raise AuthError(MONTH_MSG, 403)
        row.reserved_inr += held
        row.chat_reserved_inr += held
        row.updated_at = now
    charge = ChatCharge(
        institution_id=inst.id, user_id=user_id, course_id=course_id, trial=trial, day=day, month=row.month,
        status="pending", provider=provider.name, model=provider.model, own_key=provider.own_key,
        reserved_inr=held, created_at=now,
    )
    session.add(charge)
    await session.flush()
    return charge


async def settle(session: AsyncSession, charge_id: int, usage: dict | None, *, answered: bool) -> bool:
    """Replace the hold with the real cost. True when this question brought the
    college's month to 80% of its budget (send the US-38 warning)."""
    charge = await session.get(ChatCharge, charge_id, with_for_update=True, populate_existing=True)
    if charge is None or charge.status != "pending":
        return False  # already cleared by the sweep
    row = await budget._spend_row(session, charge.institution_id, charge.month)
    cost = _ZERO
    if charge.reserved_inr:
        price = await budget.price_for(session, charge.provider, charge.model)
        cost = budget.cost_of(
            price, budget._tokens(usage, "prompt_tokens"), budget._tokens(usage, "completion_tokens")
        ) if price else charge.reserved_inr  # the price was just removed
    charge.status = "done" if answered else "failed"
    charge.cost_inr = cost
    row.reserved_inr = max(row.reserved_inr - charge.reserved_inr, _ZERO)
    row.chat_reserved_inr = max(row.chat_reserved_inr - charge.reserved_inr, _ZERO)
    row.spent_inr += cost
    row.chat_spent_inr += cost
    row.updated_at = datetime.now(timezone.utc)
    if answered or cost:
        # The month row's lock makes this safe to read and then write.
        key = {"institution_id": charge.institution_id, "month": charge.month, "course_id": charge.course_id}
        use = await session.scalar(
            select(ChatUsage).filter_by(**key).execution_options(populate_existing=True)
        )
        if use is None:
            use = ChatUsage(**key, questions=0, cost_inr=_ZERO)
            session.add(use)
        use.questions += 1 if answered else 0
        use.cost_inr += cost
    crossed = bool(cost) and await budget._mark_warning(
        session, await _college(session, charge.institution_id), row
    )
    await session.flush()
    return crossed


async def sweep(maker: async_sessionmaker[AsyncSession], now: datetime | None = None) -> int:
    """Scheduler: free what questions cut off by a restart still hold (returns
    how many) and forget old ones. Who asked is not kept beyond a week."""
    now = now or datetime.now(timezone.utc)
    async with maker() as session:
        ids = list(await session.scalars(
            select(ChatCharge.id).where(ChatCharge.status == "pending", ChatCharge.created_at < now - STALE_AFTER)
        ))
        await session.execute(
            delete(ChatCharge).where(ChatCharge.status != "pending", ChatCharge.created_at < now - KEEP_FOR)
        )
        await session.commit()
    for charge_id in ids:
        async with maker() as session:
            await settle(session, charge_id, None, answered=False)
            charge = await session.get(ChatCharge, charge_id)
            await record_audit(
                session, "ai.reservation_released", institution_id=charge.institution_id,
                target=f"chat_question:{charge_id}",
                detail={"reserved_inr": budget._money(charge.reserved_inr), "automatic": True},
            )
            await session.commit()
    return len(ids)


async def student_status(session: AsyncSession, institution_id: int, user_id: int) -> dict:
    inst = await _college(session, institution_id)
    day, resets_at = _today(inst, datetime.now(timezone.utc))
    limit = (await limits_of(session, institution_id))["daily_limit"]
    asked = await _asked(session, institution_id, user_id, day)
    return {
        "daily_limit": limit,
        "questions_left": max(limit - asked, 0),
        "resets_at": resets_at,
        "provider": await provider_name(session, institution_id),
        # US-60: shown to a student who may need help.
        "contact": {"name": inst.name, "phone": inst.phone, "email": inst.email},
    }


async def month_status(session: AsyncSession, institution_id: int) -> dict:
    """For the College Admin: this month's use against the limits, and why the
    chatbot is paused (questions, share, budget, no_price, no_key) if it is."""
    inst = await _college(session, institution_id)
    month = budget.month_start(inst.time_zone)
    row = await session.get(AiMonthlySpend, (inst.id, month))
    limits = await limits_of(session, inst.id)
    questions = await _month_questions(session, inst.id, month)
    share, share_left, total_left = await _allowances(session, inst, row, limits["budget_percent"])
    out = {
        "month": month.isoformat(),
        "own_key": False,
        "questions": questions,
        "spent_inr": budget._money(row.chat_spent_inr if row else _ZERO),
        "share_inr": budget._money(share),
        "paused": None,
    }
    try:
        provider = await provider_for(session, inst.id)
    except AuthError:
        out["paused"] = "no_key"
        return out
    out["own_key"] = provider.own_key
    if provider.own_key:
        if questions >= limits["monthly_questions"]:
            out["paused"] = "questions"
    elif provider.billable:
        price = await budget.price_for(session, provider.name, provider.model)
        if price is None:
            out["paused"] = "no_price"
        else:
            next_one = budget.cost_of(price, *answering.most_tokens(provider, chat_search.MAX_CHARS))
            if next_one > total_left:
                out["paused"] = "budget"
            elif next_one > share_left:
                out["paused"] = "share"
    return out
