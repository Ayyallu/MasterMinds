import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text
from starlette.datastructures import Headers

from app.config import get_settings
from app.db import engine
from app.observability import RequestContextMiddleware, metrics, setup_logging
from app.routers import academic as academic_router
from app.routers import audit as audit_router
from app.routers import auth as auth_router
from app.routers import institutions as institutions_router
from app.routers import ai as ai_router
from app.routers import attempts as attempts_router
from app.routers import scoring as scoring_router
from app.routers import teacher_assignments as teacher_assignments_router
from app.routers import exams as exams_router
from app.routers import questions as questions_router
from app.routers import papers as papers_router
from app.routers import question_images as question_images_router
from app.routers import library as library_router
from app.routers import people as people_router
from app.routers import suggestions as suggestions_router
from app.routers import scheduler as scheduler_router
from app.routers import app_version as app_version_router
from app.routers import certificates as certificates_router
from app.routers import colleges_public as colleges_public_router
from app.routers import ai_budget as ai_budget_router
from app.routers import ai_keys as ai_keys_router
from app.routers import password_bulk as password_bulk_router
from app.routers import platform_users as platform_users_router
from app.routers import outcomes as outcomes_router
from app.routers import user_admin as user_admin_router
from app.routers import dashboard as dashboard_router
from app.routers import chat as chat_router
from app.routers import practice as practice_router
from app.routers import study as study_router
from app.routers import college_email as college_email_router
from app.routers import syllabus as syllabus_router
from app.routers import accommodations as accommodations_router
from app.routers import deletion as deletion_router
from app.routers import programmes as programmes_router
from app.routers import cohorts as cohorts_router
from app.routers import offerings as offerings_router

logger = logging.getLogger("masterminds")

settings = get_settings()
setup_logging()

# Reject insecure development defaults when running in production.
settings.validate_production_secrets()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: migrations run as a release step, not here. The exam scheduler
    # (US-20) runs in the background; several instances are safe.
    from app.services import ops_alert_service

    tasks = []
    if settings.scheduler_enabled:
        from app.services.scheduler_service import run_forever

        tasks.append(asyncio.create_task(run_forever(settings.scheduler_interval_seconds)))
        # Per-minute request counts and the exam error-rate alert (US-56).
        tasks.append(asyncio.create_task(ops_alert_service.run_forever(settings.ops_interval_seconds)))
    if settings.ai_queue_workers > 0:
        # Requests for AI questions (US-119); unfinished ones go back on shutdown.
        from app.services import generation_queue

        tasks.append(asyncio.create_task(generation_queue.run_forever(settings.ai_queue_workers)))
    yield
    for task in tasks:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    if settings.scheduler_enabled:
        try:  # keep the last counts of this instance
            await ops_alert_service.run_ops_tick()
        except Exception:  # noqa: BLE001
            logger.warning("final ops flush failed", exc_info=True)
    # Graceful shutdown: drain the connection pool.
    await engine.dispose()


# The interactive API docs and schema are a development aid; deployed
# environments do not publish the full API surface.
_docs_enabled = settings.is_development
app = FastAPI(
    title="MasterMinds API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

# Explicit origin only. allow_credentials with a wildcard origin is invalid and
# must never be configured. Config validation already rejects "*", but guard
# here too so the insecure combination can never reach the middleware.
_allow_credentials = True
_cors_origins = [settings.frontend_origin]
if _allow_credentials and "*" in _cors_origins:
    raise RuntimeError(
        "CORS misconfiguration: allow_credentials=True cannot be combined "
        "with a wildcard origin."
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Request size guard: refuse bodies larger than the biggest legitimate one
# (a 10 MB upload plus multipart overhead) before any route reads them.
MAX_BODY_BYTES = settings.upload_max_bytes + 1024 * 1024


class BodySizeLimitMiddleware:
    """Checks the declared length first, then counts bytes as they arrive, so
    a chunked request without a Content-Length is held to the same limit."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        length = Headers(scope=scope).get("content-length")
        if length is not None:
            if not (length.isascii() and length.isdigit()):
                refusal = JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)
                await refusal(scope, receive, send)
                return
            if len(length) > 18 or int(length) > MAX_BODY_BYTES:
                refusal = JSONResponse({"detail": "The request is too large"}, status_code=413)
                await refusal(scope, receive, send)
                return

        received = 0

        async def counted_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > MAX_BODY_BYTES:
                    # Raised while the route reads its body, so the normal
                    # exception handler turns it into the response.
                    raise HTTPException(status_code=413, detail="The request is too large")
            return message

        await self.app(scope, counted_receive, send)


app.add_middleware(BodySizeLimitMiddleware)


# Browser hardening for every API response (US-06). The API only serves JSON,
# CSV and images, so nothing may be framed, sniffed or run as a page.
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    "Cross-Origin-Resource-Policy": "same-site",
}


@app.middleware("http")
async def _security_headers(request, call_next):
    response = await call_next(request)
    path = request.url.path
    for name, value in _SECURITY_HEADERS.items():
        if name == "Content-Security-Policy" and _docs_enabled and path in ("/docs", "/redoc"):
            continue  # local-only Swagger/ReDoc pages load their own scripts
        response.headers.setdefault(name, value)
    if not settings.is_development:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
        )
    if path.startswith("/auth/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# Outermost: request id, access log, metrics and the 500 fallback (US-56).
app.add_middleware(RequestContextMiddleware)


@app.get("/internal/metrics", include_in_schema=False)
async def internal_metrics(authorization: str | None = Header(default=None)) -> PlainTextResponse:
    """Prometheus text for this worker. Off unless METRICS_TOKEN is set."""
    import hmac

    token = settings.metrics_token
    if not token:
        raise HTTPException(status_code=404, detail="Not Found")
    given = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), token.encode()):
        raise HTTPException(status_code=401, detail="Not authorised")
    return PlainTextResponse(metrics.prometheus(), media_type="text/plain; version=0.0.4")


async def _check_database() -> bool:
    """Run a bounded `SELECT 1` readiness probe against the database."""
    async def _probe() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    try:
        await asyncio.wait_for(_probe(), timeout=settings.health_db_timeout_seconds)
        return True
    except asyncio.TimeoutError:
        logger.warning(
            "Database readiness probe timed out after %ss",
            settings.health_db_timeout_seconds,
        )
        return False
    except Exception:  # noqa: BLE001
        # Log server-side; never leak driver/internal details to the client.
        logger.warning("Database readiness probe failed", exc_info=True)
        return False


@app.get("/health")
async def health() -> JSONResponse:
    db_ok = await _check_database()
    status = "ok" if db_ok else "unavailable"
    code = 200 if db_ok else 503
    return JSONResponse(
        status_code=code,
        content={"status": status, "database": "up" if db_ok else "down"},
    )


app.include_router(suggestions_router.router)
app.include_router(auth_router.router)
app.include_router(institutions_router.router)
app.include_router(academic_router.router)
app.include_router(academic_router.public_router)
app.include_router(questions_router.router)
app.include_router(question_images_router.router)
app.include_router(ai_router.status_router)
app.include_router(ai_router.inst_router)
app.include_router(ai_router.global_router)
app.include_router(library_router.router)
app.include_router(exams_router.router)
app.include_router(attempts_router.router)
app.include_router(scoring_router.router)
app.include_router(scoring_router.student_router)
app.include_router(scoring_router.platform_router)
app.include_router(teacher_assignments_router.router)
app.include_router(people_router.router)
app.include_router(audit_router.router)
app.include_router(programmes_router.router)
app.include_router(cohorts_router.router)
app.include_router(offerings_router.router)
app.include_router(scheduler_router.router)
app.include_router(colleges_public_router.router)
app.include_router(app_version_router.router)
app.include_router(ai_budget_router.router)
app.include_router(ai_keys_router.admin_router)
app.include_router(ai_keys_router.college_router)
app.include_router(platform_users_router.router)
app.include_router(password_bulk_router.router)
app.include_router(outcomes_router.router)
app.include_router(user_admin_router.router)
app.include_router(dashboard_router.router)
app.include_router(syllabus_router.router)
app.include_router(papers_router.router)
app.include_router(chat_router.router)
app.include_router(practice_router.router)
app.include_router(study_router.router)
app.include_router(certificates_router.router)
app.include_router(accommodations_router.router)
app.include_router(deletion_router.router)
app.include_router(college_email_router.router)
