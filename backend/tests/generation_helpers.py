"""Generation in one step, as before the queue (US-119): ask, call, store."""
from __future__ import annotations

from app.services import generation_service


async def run_generation(session, *, provider, spec, parts=None, mix=None, outcome_ids=None, document_id=None,
                         idempotency_key=None, institution_id, is_global, actor_id, **kwargs):
    if idempotency_key:
        prior = await generation_service.find_prior(session, idempotency_key, actor_id, institution_id, is_global)
        if prior is not None:
            return prior
    job = await generation_service.ask(
        session, provider=provider, spec=spec, parts=parts, mix=mix, outcome_ids=outcome_ids, document_id=document_id,
        idempotency_key=idempotency_key, institution_id=institution_id, is_global=is_global, actor_id=actor_id, **kwargs)
    await session.commit()
    progress = generation_service.Progress()
    reply = await generation_service.call(provider, parts or [spec], progress)
    return await generation_service.settle(session, job, reply, progress, spec=spec, parts=parts, mix=mix,
                                           outcome_ids=outcome_ids, document_id=document_id)
