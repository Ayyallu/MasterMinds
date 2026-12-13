"""Audit log viewer and CSV export (US-08)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_institution_admin, require_super_admin
from app.models import Institution
from app.net import client_ip
from app.schemas import CurrentUser
from app.services import audit_service
from app.services.audit_service import AuditFilters
from app.services.auth_service import record_audit

router = APIRouter(tags=["audit"])

DbDep = Annotated[AsyncSession, Depends(get_session)]


class _Params:
    def __init__(
        self,
        action: str | None = Query(default=None, max_length=64),
        actor_user_id: int | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        page: int = Query(default=1, ge=1, le=10_000),
    ) -> None:
        if date_from and date_to and date_from > date_to:
            raise HTTPException(status_code=422, detail="The start date must be on or before the end date.")
        self.action = action.strip() if action else None
        self.actor_user_id = actor_user_id
        self.date_from = date_from
        self.date_to = date_to
        self.page = page

    def filters(self, institution_id: int | None, tz: str) -> AuditFilters:
        return AuditFilters(
            institution_id=institution_id,
            action=self.action,
            actor_user_id=self.actor_user_id,
            date_from=self.date_from,
            date_to=self.date_to,
            time_zone=tz,
        )

    def summary(self) -> dict:
        return {k: str(v) for k, v in vars(self).items() if v is not None and k != "page"}


async def _institution(session: AsyncSession, institution_id: int) -> Institution:
    inst = await session.get(Institution, institution_id)
    if inst is None:
        raise HTTPException(status_code=404, detail="Institution not found")
    return inst


async def _audit_access(
    session: AsyncSession, request: Request, current: CurrentUser, event: str,
    institution_id: int | None, detail: dict,
) -> None:
    await record_audit(
        session, event, actor_user_id=current.id, institution_id=institution_id,
        detail=detail, ip=client_ip(request),
    )
    await session.commit()


def _csv_response(body: str, name: str) -> PlainTextResponse:
    return PlainTextResponse(
        body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


# --- Institution scope (Institution Admin; Super Admin cross-tenant, audited) ---
@router.get("/institutions/{institution_id}/audit-events")
async def institution_events(
    institution_id: int, request: Request, session: DbDep,
    params: Annotated[_Params, Depends()],
    current: CurrentUser = Depends(require_institution_admin()),
) -> dict:
    inst = await _institution(session, institution_id)
    result = await audit_service.list_events(session, params.filters(institution_id, inst.time_zone), params.page)
    result["time_zone"] = inst.time_zone
    if current.is_super_admin:
        await _audit_access(session, request, current, "audit.viewed", institution_id,
                            {"scope": "institution", **params.summary()})
    return result


@router.get("/institutions/{institution_id}/audit-events.csv", response_class=PlainTextResponse)
async def institution_events_csv(
    institution_id: int, request: Request, session: DbDep,
    params: Annotated[_Params, Depends()],
    current: CurrentUser = Depends(require_institution_admin()),
) -> PlainTextResponse:
    inst = await _institution(session, institution_id)
    rows = await audit_service.export_rows(session, params.filters(institution_id, inst.time_zone))
    await _audit_access(session, request, current, "audit.exported", institution_id,
                        {"scope": "institution", "rows": len(rows), **params.summary()})
    return _csv_response(audit_service.to_csv(rows), f"audit-log-{inst.code.lower()}.csv")


@router.get("/institutions/{institution_id}/audit-events/filters")
async def institution_filters(
    institution_id: int, session: DbDep,
    _: CurrentUser = Depends(require_institution_admin()),
) -> dict:
    return {
        "actions": await audit_service.event_types(session, institution_id),
        "actors": await audit_service.actors(session, institution_id),
    }


# --- Platform scope (Super Admin; every view and export is audited) ---
@router.get("/admin/audit-events")
async def platform_events(
    request: Request, session: DbDep,
    params: Annotated[_Params, Depends()],
    institution_id: int | None = None,
    current: CurrentUser = Depends(require_super_admin()),
) -> dict:
    tz = (await _institution(session, institution_id)).time_zone if institution_id else "UTC"
    result = await audit_service.list_events(session, params.filters(institution_id, tz), params.page)
    result["time_zone"] = tz
    await _audit_access(session, request, current, "audit.viewed", institution_id,
                        {"scope": "platform", **params.summary()})
    return result


@router.get("/admin/audit-events.csv", response_class=PlainTextResponse)
async def platform_events_csv(
    request: Request, session: DbDep,
    params: Annotated[_Params, Depends()],
    institution_id: int | None = None,
    current: CurrentUser = Depends(require_super_admin()),
) -> PlainTextResponse:
    tz = (await _institution(session, institution_id)).time_zone if institution_id else "UTC"
    rows = await audit_service.export_rows(session, params.filters(institution_id, tz))
    await _audit_access(session, request, current, "audit.exported", institution_id,
                        {"scope": "platform", "rows": len(rows), **params.summary()})
    return _csv_response(audit_service.to_csv(rows), "audit-log-platform.csv")


@router.get("/admin/audit-events/filters")
async def platform_filters(
    session: DbDep,
    institution_id: int | None = None,
    _: CurrentUser = Depends(require_super_admin()),
) -> dict:
    return {
        "actions": await audit_service.event_types(session, institution_id),
        "actors": await audit_service.actors(session, institution_id),
    }
