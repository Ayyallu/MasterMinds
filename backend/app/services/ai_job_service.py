"""AI work that runs after the request has been answered (US-111, US-113).

The job holds the most the work should cost (US-37) before anything is sent,
and settles it at the end like question generation. No database connection is
held while the AI works. A job cut off by a restart is failed by the scheduler
(``ai_budget_service.release_stale_reservations``).
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.base import ProviderAuthError, ProviderError
from app.config import get_settings
from app.email import get_email_provider, send_email, templates as email_templates
from app.email.providers import EmailMessage, EmailProvider
from app.models import GenerationJob, GenerationStatus, Institution
from app.services import college_email_service as college_email
from app.services import ai_budget_service

TIME_LIMIT_SECONDS = 12 * 60  # below ai_budget_service.STALE_BACKGROUND
AT_ONCE = 4  # requests of one job


def maker_of(session: AsyncSession) -> async_sessionmaker[AsyncSession]:
    """Sessions for the background, on the database of this request."""
    return async_sessionmaker(session.bind, class_=AsyncSession, expire_on_commit=False)


async def start(
    session: AsyncSession, *, kind: str, institution_id: int, actor_id: int, provider, count: int,
    tokens: tuple[int, int], course_id: int | None, params: dict,
) -> GenerationJob:
    """Reserve the cost and add the job, or refuse. The caller commits."""
    held = await ai_budget_service.reserve(
        session, institution_id=institution_id, provider=provider, count=count, tokens=tokens
    )
    job = GenerationJob(
        kind=kind, institution_id=institution_id, requested_by_user_id=actor_id, provider=provider.name,
        model=provider.model, own_key=provider.own_key, status=GenerationStatus.running.value,
        requested_count=count, course_id=course_id, params=params,
    )
    if held is not None:
        job.spend_month, job.reserved_inr = held
    session.add(job)
    await session.flush()
    return job


async def running(session: AsyncSession, job_id: int) -> GenerationJob | None:
    """The job, locked, while it is still running."""
    job = await session.get(GenerationJob, job_id, with_for_update=True, populate_existing=True)
    return job if job is not None and job.status == GenerationStatus.running.value else None


async def finish(
    session: AsyncSession, job: GenerationJob, *, usage: dict, error: str | None, ok: bool
) -> None:
    """Settle the cost. Tokens already used are charged, also when it failed."""
    job.status = (GenerationStatus.completed if ok else GenerationStatus.failed).value
    job.error = (error or "")[:500] or None
    job.usage = usage or None
    job.finished_at = datetime.now(timezone.utc)
    warn = False
    if ok or any(usage.values()):
        warn = await ai_budget_service.charge_job(session, job, usage)
    else:
        await ai_budget_service.release(session, job)
    await session.commit()
    if warn and job.institution_id is not None:
        await send_budget_warning(session, job.institution_id)


async def budget_warnings(session: AsyncSession, institution_id: int) -> list[tuple[EmailMessage, EmailProvider]]:
    """US-38: the emails to College Admins and Super Admins that 80% is used."""
    inst = await session.get(Institution, institution_id)
    if inst is None:
        return []
    status = await ai_budget_service.college_status(session, inst)
    month = date.fromisoformat(status["month"]).strftime("%B %Y")
    admins, supers = await ai_budget_service.warning_recipients(session, institution_id)
    # A college's mail server never learns who the Super Admins are.
    providers = [(admins, await college_email.for_college(session, institution_id)), (supers, get_email_provider())]
    return [
        (email_templates.ai_budget_warning(
            to, inst.name, status["spent_inr"], status["effective_budget_inr"], month), provider)
        for people, provider in providers for to in people
    ]


async def send_budget_warning(session: AsyncSession, institution_id: int) -> None:
    for message, provider in await budget_warnings(session, institution_id):
        await send_email(message, kind="ai_budget_warning", provider=provider)


async def ask(provider, client, *, usage: dict, **request) -> dict:
    """One request with the usual retries; adds its tokens to ``usage``."""
    retries = get_settings().ai_retry_max
    for attempt in range(retries + 1):
        try:
            reply, used = await provider.ask_json(client, **request)
        except ProviderAuthError:
            raise
        except ProviderError:
            if attempt == retries:
                raise
            await asyncio.sleep(0.5 * (attempt + 1))
            continue
        for key in ("prompt_tokens", "completion_tokens"):
            usage[key] = usage.get(key, 0) + int(used.get(key) or 0)
        return reply
    raise AssertionError("unreachable")


async def ask_each(
    provider, requests: list, one: Callable[[object, object, dict], Awaitable], usage: dict
) -> list:
    """``one(client, request, usage)`` for each request, a few at a time. The
    result or the exception of each; nothing more is sent once the provider
    refuses the key or the model."""
    gate = asyncio.Semaphore(AT_ONCE)
    stop: list[ProviderAuthError] = []

    async def run(client, request):
        async with gate:
            if stop:
                return stop[0]
            try:
                return await one(client, request, usage)
            except ProviderError as exc:
                from app.ai.base import ProviderRefused

                if isinstance(exc, ProviderAuthError) and not isinstance(exc, ProviderRefused):
                    stop.append(exc)
                return exc
            except (TypeError, ValueError, KeyError) as exc:  # a reply of another shape
                return ProviderError(f"The AI returned an unexpected answer ({type(exc).__name__})")

    async with provider._client() as client:
        return await asyncio.gather(*(run(client, r) for r in requests))
