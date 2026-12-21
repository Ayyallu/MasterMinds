"""Request IDs, access logs, error reporting and request metrics (US-56).

Every request gets an id (a well-formed incoming ``X-Request-ID`` is kept,
otherwise a new one is made). It is returned in the ``X-Request-ID`` header,
added to every log line written while the request runs, and sent with any
error report.

The access log line holds method, route template (``/institutions/{institution_id}/exams``),
status, duration, college id and request id. It never holds the query string,
headers or body, so search text, tokens, passwords and answers stay out.

Unhandled errors return a plain 500 with the request id and go to the error
reporter: ``ERROR_TRACKER=sentry`` with ``SENTRY_DSN`` sends them to Sentry
with request data, user, local variables and exception messages removed;
otherwise they are only logged here.

Counters per route (requests, 5xx, latency buckets) are kept in memory for
``GET /internal/metrics`` and per minute for the exam error-rate alert
(``app.services.ops_alert_service``).
"""
from __future__ import annotations

import contextvars
import json
import logging
import re
import threading
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Protocol

from app.config import get_settings

logger = logging.getLogger("masterminds.access")
error_logger = logging.getLogger("masterminds.errors")

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)

#: Paths that are not counted (scrapes of the metrics themselves).
_UNCOUNTED = frozenset({"/internal/metrics"})


def current_request_id() -> str | None:
    return request_id_var.get()


def new_request_id(incoming: str | None) -> str:
    if incoming and _VALID_ID.match(incoming):
        return incoming
    return uuid.uuid4().hex


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------


class RequestIdFilter(logging.Filter):
    """Adds ``request_id`` to every record (``-`` outside a request)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = current_request_id() or "-"
        return True


class JsonFormatter(logging.Formatter):
    _EXTRA = ("method", "route", "status", "duration_ms", "institution_id")

    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", None) or "-",
            "msg": record.getMessage(),
        }
        for key in self._EXTRA:
            if hasattr(record, key):
                out[key] = getattr(record, key)
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def setup_logging() -> None:
    """Attach the request-id filter (and JSON output when LOG_FORMAT=json) once."""
    settings = get_settings()
    root = logging.getLogger()
    if getattr(root, "_mm_configured", False):
        return
    handler = logging.StreamHandler()
    handler.addFilter(RequestIdFilter())
    if settings.log_format.lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"
        ))
    for name in ("masterminds", "app"):
        lg = logging.getLogger(name)
        lg.addHandler(handler)
        lg.setLevel(settings.log_level.upper())
        lg.propagate = False
    root._mm_configured = True  # type: ignore[attr-defined]


# --------------------------------------------------------------------------
# Error reporting
# --------------------------------------------------------------------------


class ErrorReporter(Protocol):
    name: str

    def report(self, exc: BaseException, tags: dict[str, str]) -> None: ...


class LogOnlyReporter:
    name = "log"

    def report(self, exc: BaseException, tags: dict[str, str]) -> None:  # logged by the middleware
        return None


def scrub_event(event: dict, hint: dict | None = None) -> dict:
    """Remove anything that could hold personal data before it leaves the API."""
    for key in ("request", "user", "breadcrumbs", "extra", "server_name"):
        event.pop(key, None)
    contexts = event.get("contexts")
    if isinstance(contexts, dict):
        for key in list(contexts):
            if key not in ("runtime", "os", "trace"):
                contexts.pop(key, None)
    for exc in (event.get("exception") or {}).get("values") or []:
        # Messages can quote stored values (e.g. a duplicate email); the type,
        # stack and tags are enough to find the cause.
        exc["value"] = "[removed]"
        for frame in (exc.get("stacktrace") or {}).get("frames") or []:
            for key in ("vars", "pre_context", "context_line", "post_context"):
                frame.pop(key, None)
    event.pop("logentry", None)
    event.pop("message", None)
    return event


class SentryReporter:
    name = "sentry"

    def __init__(self, dsn: str, environment: str, release: str | None, transport: Any = None) -> None:
        import sentry_sdk

        self._sdk = sentry_sdk
        extra = {"transport": transport} if transport is not None else {}
        sentry_sdk.init(
            **extra,
            dsn=dsn,
            environment=environment,
            release=release or None,
            # Only what we send explicitly: no automatic request, logging or
            # database integrations that could pick up personal data.
            default_integrations=False,
            auto_enabling_integrations=False,
            data_collection={
                "user_info": False,
                "http_bodies": [],
                "stack_frame_variables": False,
                "database_query_data": False,
                "frame_context_lines": 0,
            },
            max_breadcrumbs=0,
            traces_sample_rate=None,
            before_send=scrub_event,
        )

    def report(self, exc: BaseException, tags: dict[str, str]) -> None:
        with self._sdk.new_scope() as scope:
            for key, value in tags.items():
                scope.set_tag(key, value)
            self._sdk.capture_exception(exc)


_reporter: ErrorReporter | None = None


def set_error_reporter(reporter: ErrorReporter | None) -> None:
    """Tests replace the reporter; None rebuilds it from settings."""
    global _reporter
    _reporter = reporter


def get_error_reporter() -> ErrorReporter:
    global _reporter
    if _reporter is None:
        s = get_settings()
        choice = s.error_tracker.strip().lower()
        if choice == "sentry" and s.sentry_dsn:
            try:
                _reporter = SentryReporter(s.sentry_dsn, s.environment, s.release_version)
            except Exception:  # noqa: BLE001 - never fail requests because the tracker is broken
                error_logger.exception("Error tracker could not start; errors are only logged")
                _reporter = LogOnlyReporter()
        else:
            if choice == "sentry":
                error_logger.warning("ERROR_TRACKER=sentry but SENTRY_DSN is missing; errors are only logged")
            _reporter = LogOnlyReporter()
    return _reporter


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

#: Latency bucket bounds in seconds (Prometheus histogram ``le`` labels).
BUCKETS = (0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


class Metrics:
    """Process-local counters. Each API worker keeps its own; scrape each."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with getattr(self, "_lock", threading.Lock()):
            self.requests: dict[tuple[str, str, str], int] = defaultdict(int)
            self.latency_buckets: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0] * len(BUCKETS))
            self.latency_sum: dict[tuple[str, str], float] = defaultdict(float)
            self.latency_count: dict[tuple[str, str], int] = defaultdict(int)
            self.unhandled = 0
            # minute (UTC, truncated) -> [requests, server errors]; drained by the ops loop.
            self.minutes: dict[datetime, list[int]] = defaultdict(lambda: [0, 0])

    def observe(self, method: str, route: str, status: int, seconds: float, now: datetime) -> None:
        cls = f"{status // 100}xx"
        key = (method, route)
        with self._lock:
            self.requests[(method, route, cls)] += 1
            self.latency_sum[key] += seconds
            self.latency_count[key] += 1
            row = self.latency_buckets[key]
            for i, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    row[i] += 1
            minute = now.replace(second=0, microsecond=0)
            cell = self.minutes[minute]
            cell[0] += 1
            if status >= 500:
                cell[1] += 1

    def drain_minutes(self) -> dict[datetime, tuple[int, int]]:
        with self._lock:
            out = {m: (v[0], v[1]) for m, v in self.minutes.items()}
            self.minutes.clear()
        return out

    def restore_minutes(self, rows: dict[datetime, tuple[int, int]]) -> None:
        """Put counts back after a failed flush so they are not lost."""
        with self._lock:
            for minute, (req, err) in rows.items():
                cell = self.minutes[minute]
                cell[0] += req
                cell[1] += err

    def prometheus(self) -> str:
        def esc(v: str) -> str:
            return v.replace("\\", "\\\\").replace('"', '\\"')

        lines = [
            "# HELP mm_http_requests_total HTTP requests by method, route and status class.",
            "# TYPE mm_http_requests_total counter",
        ]
        with self._lock:
            for (method, route, cls), n in sorted(self.requests.items()):
                lines.append(f'mm_http_requests_total{{method="{method}",route="{esc(route)}",status="{cls}"}} {n}')
            lines += [
                "# HELP mm_http_request_duration_seconds Request duration.",
                "# TYPE mm_http_request_duration_seconds histogram",
            ]
            for (method, route), row in sorted(self.latency_buckets.items()):
                labels = f'method="{method}",route="{esc(route)}"'
                for bound, n in zip(BUCKETS, row):
                    lines.append(f'mm_http_request_duration_seconds_bucket{{{labels},le="{bound}"}} {n}')
                count = self.latency_count[(method, route)]
                lines.append(f'mm_http_request_duration_seconds_bucket{{{labels},le="+Inf"}} {count}')
                lines.append(f"mm_http_request_duration_seconds_sum{{{labels}}} {self.latency_sum[(method, route)]:.6f}")
                lines.append(f"mm_http_request_duration_seconds_count{{{labels}}} {count}")
            lines += [
                "# HELP mm_unhandled_errors_total Unhandled exceptions (returned as 500).",
                "# TYPE mm_unhandled_errors_total counter",
                f"mm_unhandled_errors_total {self.unhandled}",
            ]
        return "\n".join(lines) + "\n"


metrics = Metrics()


# --------------------------------------------------------------------------
# Middleware
# --------------------------------------------------------------------------


def _route_template(scope: dict) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    # Unmatched paths (404s, scanners) are grouped so they cannot blow up the label set.
    return path or "unmatched"


def _institution_id(scope: dict) -> str | None:
    params = scope.get("path_params") or {}
    value = params.get("institution_id")
    return str(value) if value is not None else None


class RequestContextMiddleware:
    """Pure ASGI middleware, outermost: ids, access log, metrics, 500 handling."""

    def __init__(self, app: Callable, clock: Callable[[], datetime] | None = None) -> None:
        self.app = app
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = None
        for name, value in scope.get("headers") or []:
            if name == b"x-request-id":
                incoming = value.decode("latin-1")
                break
        rid = new_request_id(incoming)
        token = request_id_var.set(rid)
        started = time.perf_counter()
        status_holder = {"status": 500, "sent": False}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                status_holder["sent"] = True
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", rid.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:  # noqa: BLE001 - last line of defence
            route = _route_template(scope)
            inst = _institution_id(scope)
            metrics.unhandled += 1
            error_logger.error(
                "Unhandled error on %s %s", scope.get("method"), route,
                exc_info=exc, extra={"route": route, "institution_id": inst},
            )
            tags = {"request_id": rid, "route": route, "method": scope.get("method", "")}
            if inst:
                tags["institution_id"] = inst
            try:
                get_error_reporter().report(exc, tags)
            except Exception:  # noqa: BLE001
                error_logger.exception("Error tracker failed")
            status_holder["status"] = 500
            if not status_holder["sent"]:
                body = json.dumps({"detail": "Internal server error", "request_id": rid}).encode()
                await send({
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                        (b"x-request-id", rid.encode("latin-1")),
                        (b"cache-control", b"no-store"),
                        (b"x-content-type-options", b"nosniff"),
                    ],
                })
                await send({"type": "http.response.body", "body": body})
        finally:
            elapsed = time.perf_counter() - started
            route = _route_template(scope)
            status = status_holder["status"]
            if scope.get("path") not in _UNCOUNTED:
                metrics.observe(scope.get("method", ""), route, status, elapsed, self.clock())
                logger.info(
                    "%s %s %s %.1fms", scope.get("method"), route, status, elapsed * 1000,
                    extra={
                        "method": scope.get("method"),
                        "route": route,
                        "status": status,
                        "duration_ms": round(elapsed * 1000, 1),
                        "institution_id": _institution_id(scope),
                    },
                )
            request_id_var.reset(token)
