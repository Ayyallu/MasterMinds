"""AI usage and cost reports (US-39).

College view: this month's spend against the budget, a 6-month history, and
spend per faculty member and per course for one month. Platform view: spend
per college this month, colleges at or above 80%, and global-library spend
against the platform budget.

Spend comes from completed jobs (`generation_jobs.cost_inr`, charged to
`spend_month`). Jobs on a model with no price have no cost; they are counted
in `unpriced_jobs` so the gap is visible instead of looking free.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AiMonthlySpend,
    AiPlatformSettings,
    ChatUsage,
    Course,
    GenerationJob,
    GenerationStatus,
    Institution,
    User,
)
from app.services import chat_switch
from app.services.ai_budget_service import (
    WARN_AT,
    _money,
    _utcnow,
    budgets_overview,
    college_status,
    month_start,
    unpriced_jobs,
)
from app.services.auth_service import AuthError, record_audit

HISTORY_MONTHS = 6
_ZERO = Decimal("0")
MONTH_MSG = "Choose one of the last 6 months"
_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


def months_back(month: date, n: int) -> date:
    """The first day of the month `n` months before `month`."""
    index = month.year * 12 + (month.month - 1) - n
    return date(index // 12, index % 12 + 1, 1)


def history_months(current: date) -> list[date]:
    """The last six months, oldest first, ending with `current`."""
    return [months_back(current, n) for n in range(HISTORY_MONTHS - 1, -1, -1)]


def parse_month(text: str | None, current: date) -> date:
    if not text:
        return current
    match = _MONTH_RE.match(text.strip())
    if not match or not 1 <= int(match.group(2)) <= 12:
        raise AuthError(MONTH_MSG, 422)
    month = date(int(match.group(1)), int(match.group(2)), 1)
    if month not in history_months(current):
        raise AuthError(MONTH_MSG, 422)
    return month


def _percent(used: Decimal, budget: Decimal) -> int:
    if budget > 0:
        return int((used / budget * 100).to_integral_value())
    return 100 if used > 0 else 0


def _jobs_in(institution_id: int, month: date):
    return (
        GenerationJob.institution_id == institution_id,
        GenerationJob.is_global.is_(False),
        GenerationJob.spend_month == month,
        GenerationJob.status == GenerationStatus.completed.value,
    )


async def _breakdown(session: AsyncSession, institution_id: int, month: date, key, label_cols, join) -> list:
    unpriced = unpriced_jobs()
    stmt = (
        select(
            key,
            *label_cols,
            func.count(GenerationJob.id),
            func.coalesce(func.sum(GenerationJob.cost_inr), 0),
            func.coalesce(func.sum(GenerationJob.stored_count), 0),
            unpriced,
        )
        .select_from(GenerationJob)
        .outerjoin(*join)
        .where(*_jobs_in(institution_id, month))
        .group_by(key, *label_cols)
    )
    return list((await session.execute(stmt)).all())


async def college_usage(session: AsyncSession, institution: Institution, month_text: str | None = None) -> dict:
    current = month_start(institution.time_zone)
    selected = parse_month(month_text, current)
    months = history_months(current)

    rows = await session.execute(
        select(AiMonthlySpend).where(
            AiMonthlySpend.institution_id == institution.id, AiMonthlySpend.month.in_(months)
        )
    )
    by_month = {r.month: r for r in rows.scalars()}
    history = [
        {
            "month": m.isoformat(),
            "spent_inr": _money(by_month[m].spent_inr if m in by_month else _ZERO),
            "topup_inr": _money(by_month[m].topup_inr if m in by_month else _ZERO),
            "job_count": by_month[m].job_count if m in by_month else 0,
            "chat_inr": _money(by_month[m].chat_spent_inr if m in by_month else _ZERO),
        }
        for m in months
    ]

    faculty_rows = await _breakdown(
        session, institution.id, selected,
        GenerationJob.requested_by_user_id, (User.full_name,),
        (User, User.id == GenerationJob.requested_by_user_id),
    )
    faculty = [
        {
            "user_id": uid,
            "name": name or "Removed account",
            "job_count": jobs,
            "questions": int(questions),
            "spent_inr": _money(Decimal(spent)),
            "unpriced_jobs": int(unpriced),
        }
        for uid, name, jobs, spent, questions, unpriced in faculty_rows
    ]
    course_rows = await _breakdown(
        session, institution.id, selected,
        GenerationJob.course_id, (Course.code, Course.name),
        (Course, Course.id == GenerationJob.course_id),
    )
    courses = [
        {
            "course_id": cid,
            "code": code,
            "name": name if cid is not None else "No course chosen",
            "job_count": jobs,
            "questions": int(questions),
            "spent_inr": _money(Decimal(spent)),
            "unpriced_jobs": int(unpriced),
        }
        for cid, code, name, jobs, spent, questions, unpriced in course_rows
    ]
    order = lambda r: (-Decimal(r["spent_inr"]), -r["job_count"], r["name"] or "")  # noqa: E731
    faculty.sort(key=order)
    courses.sort(key=lambda r: (r["course_id"] is None, *order(r)))
    return {
        "institution_id": institution.id,
        "name": institution.name,
        "current": await college_status(session, institution),
        "history": history,
        "month": selected.isoformat(),
        "by_faculty": faculty,
        "by_course": courses,
        "unpriced_jobs": sum(r["unpriced_jobs"] for r in faculty),
        "chatbot": await _chatbot(session, institution.id, selected),
    }


async def _chatbot(session: AsyncSession, institution_id: int, month: date) -> dict | None:
    """US-63: the chatbot's own part, per course (no course: the college itself,
    US-65) and never per person. None
    while the college has no chatbot and nothing was asked."""
    rows = (
        await session.execute(
            select(ChatUsage, Course.code, Course.name)
            .outerjoin(Course, Course.id == ChatUsage.course_id)
            .where(ChatUsage.institution_id == institution_id, ChatUsage.month == month)
            .order_by(ChatUsage.cost_inr.desc(), ChatUsage.questions.desc(), Course.code, Course.id)
        )
    ).all()
    if not rows and not await chat_switch.available(session, institution_id):
        return None
    return {
        "questions": sum(u.questions for u, _, _ in rows),
        "spent_inr": _money(sum((u.cost_inr for u, _, _ in rows), _ZERO)),
        "by_course": [
            {"course_id": u.course_id, "code": code, "name": name, "questions": u.questions,
             "spent_inr": _money(u.cost_inr)}
            for u, code, name in rows
        ],
    }


async def global_budget(session: AsyncSession) -> Decimal | None:
    row = await session.get(AiPlatformSettings, 1)
    return row.global_monthly_budget_inr if row else None


async def set_global_budget(session: AsyncSession, *, actor_id: int, amount: Decimal | None) -> Decimal | None:
    row = await session.get(AiPlatformSettings, 1, with_for_update=True)
    if row is None:
        from app.services.ai_budget_service import FALLBACK_DEFAULT_BUDGET

        row = AiPlatformSettings(id=1, default_college_budget_inr=FALLBACK_DEFAULT_BUDGET)
        session.add(row)
    previous = row.global_monthly_budget_inr
    row.global_monthly_budget_inr = amount
    row.updated_at = _utcnow()
    row.updated_by_user_id = actor_id
    await record_audit(
        session, "ai.global_budget_changed", actor_user_id=actor_id,
        detail={"previous": _money(previous), "new": _money(amount)},
    )
    await session.flush()
    return amount


async def platform_usage(session: AsyncSession) -> dict:
    colleges = []
    for c in await budgets_overview(session):
        used = Decimal(c["spent_inr"]) + Decimal(c["reserved_inr"])
        effective = Decimal(c["effective_budget_inr"])
        colleges.append(
            {
                "institution_id": c["institution_id"],
                "name": c["name"],
                "code": c["code"],
                "status": c["status"],
                "month": c["month"],
                "effective_budget_inr": c["effective_budget_inr"],
                "spent_inr": c["spent_inr"],
                "reserved_inr": c["reserved_inr"],
                "job_count": c["job_count"],
                "percent_used": _percent(used, effective),
                "above_80": used > 0 and used >= effective * WARN_AT,
            }
        )
    colleges.sort(key=lambda c: (-c["percent_used"], c["name"]))

    month = month_start("UTC")
    jobs, spent, unpriced = (
        await session.execute(
            select(
                func.count(GenerationJob.id),
                func.coalesce(func.sum(GenerationJob.cost_inr), 0),
                unpriced_jobs(),
            ).where(
                GenerationJob.is_global.is_(True),
                GenerationJob.spend_month == month,
                GenerationJob.status == GenerationStatus.completed.value,
            )
        )
    ).one()
    budget = await global_budget(session)
    spent = Decimal(spent)
    return {
        "colleges": colleges,
        "above_80": [c["institution_id"] for c in colleges if c["above_80"]],
        "colleges_spent_inr": _money(sum((Decimal(c["spent_inr"]) for c in colleges), _ZERO)),
        "global_library": {
            "month": month.isoformat(),
            "budget_inr": _money(budget),
            "spent_inr": _money(spent),
            "job_count": jobs,
            "unpriced_jobs": int(unpriced),
            "percent_used": _percent(spent, budget) if budget is not None else None,
        },
    }
