"""B4 / US-103: the oldest mobile app version that may still be used (public)."""
from __future__ import annotations

from fastapi import APIRouter

from app.config import get_settings

router = APIRouter(prefix="/public/app", tags=["public"])


@router.get("")
async def supported_app() -> dict:
    """`min_version` is null when every version may be used."""
    settings = get_settings()
    return {
        "min_version": settings.mobile_min_version or None,
        "android_url": settings.mobile_android_url or None,
        "ios_url": settings.mobile_ios_url or None,
    }
