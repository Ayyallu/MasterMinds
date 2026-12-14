"""External trigger for the exam scheduler (US-20).

Hosts whose idle instances sleep (e.g. a free web service) never run the
in-process loop on time, so a cron (the Cloudflare Worker's scheduled
handler) calls this endpoint every minute. It is off unless
SCHEDULER_SECRET is set and needs that secret in X-Scheduler-Secret.
"""
import hmac

from fastapi import APIRouter, Header, HTTPException

from app.config import get_settings
from app.services import scheduler_service

router = APIRouter(prefix="/internal/scheduler", tags=["internal"])


@router.post("/tick")
async def tick(x_scheduler_secret: str | None = Header(default=None)) -> dict:
    secret = get_settings().scheduler_secret
    if not secret:
        raise HTTPException(status_code=404, detail="Not Found")
    if not x_scheduler_secret or not hmac.compare_digest(
        x_scheduler_secret.encode(), secret.encode()
    ):
        raise HTTPException(status_code=403, detail="Forbidden")
    return await scheduler_service.run_tick()
