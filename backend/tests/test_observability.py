"""US-56: request IDs, safe logs, error reporting, metrics and the exam error-rate alert."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app import observability
from app.config import get_settings
from app.email import set_email_provider
from app.models import ApiMinuteStat, Exam, ExamStatus, OpsAlert, RoleName
from app.observability import RequestContextMiddleware, metrics, scrub_event
from app.services import ops_alert_service


class Capture:
    name = "capture"

    def __init__(self):
        self.reports = []

    def report(self, exc, tags):
        self.reports.append((exc, dict(tags)))


@pytest.fixture
def reporter():
    rep = Capture()
    observability.set_error_reporter(rep)
    yield rep
    observability.set_error_reporter(None)


@pytest.fixture
def access_log(caplog):
    lg = logging.getLogger("masterminds.access")
    lg.addHandler(caplog.handler)
    caplog.set_level(logging.INFO, logger="masterminds.access")
    yield caplog
    lg.removeHandler(caplog.handler)


def _app() -> FastAPI:
    app = FastAPI()

    @app.get("/institutions/{institution_id}/boom")
    async def boom(institution_id: int):
        raise RuntimeError("duplicate key (email)=(student@example.com)")

    app.add_middleware(RequestContextMiddleware)
    return app


async def test_every_response_has_a_request_id(client):
    r = await client.get("/health")
    rid = r.headers["x-request-id"]
    assert len(rid) == 32
    again = await client.get("/health")
    assert again.headers["x-request-id"] != rid


async def test_incoming_request_id_is_kept_only_when_well_formed(client):
    r = await client.get("/health", headers={"X-Request-ID": "lb-abc12345"})
    assert r.headers["x-request-id"] == "lb-abc12345"
    bad = await client.get("/health", headers={"X-Request-ID": "x\ny" * 3})
    assert bad.headers["x-request-id"] != "x\ny" * 3
    assert len(bad.headers["x-request-id"]) == 32


async def test_access_log_has_request_id_and_no_secrets(client, factory, access_log):
    inst = await factory.institution("OBS1")
    await factory.user(email="obs@example.com", role=RoleName.institution_admin, institution=inst)
    r = await client.post("/auth/login", json={"email": "obs@example.com", "password": "Password123!"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    await client.get(
        f"/institutions/{inst.id}/students?q=Secret%20Name", headers={"Authorization": f"Bearer {token}"}
    )
    records = [rec for rec in access_log.records if rec.name == "masterminds.access"]
    login = next(rec for rec in records if rec.route == "/auth/login")
    assert login.request_id and login.request_id != "-"
    assert login.status == 200
    listing = next(rec for rec in records if rec.route == "/institutions/{institution_id}/students")
    assert listing.institution_id == str(inst.id)
    text = "\n".join(
        observability.JsonFormatter().format(rec) for rec in records
    )
    for secret in ("Password123!", token, "Secret", "obs@example.com", "q="):
        assert secret not in text


async def test_unhandled_error_returns_500_with_id_and_is_reported(reporter, access_log):
    transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.get("/institutions/7/boom", headers={"X-Request-ID": "req-12345678"})
    assert r.status_code == 500
    assert r.json() == {"detail": "Internal server error", "request_id": "req-12345678"}
    assert r.headers["x-request-id"] == "req-12345678"
    assert "student@example.com" not in r.text
    exc, tags = reporter.reports[0]
    assert isinstance(exc, RuntimeError)
    assert tags == {
        "request_id": "req-12345678",
        "route": "/institutions/{institution_id}/boom",
        "method": "GET",
        "institution_id": "7",
    }
    line = next(rec for rec in access_log.records if rec.name == "masterminds.access")
    assert line.status == 500


def test_scrub_removes_personal_data():
    event = {
        "request": {"data": {"password": "x"}, "headers": {"Authorization": "Bearer t"}},
        "user": {"email": "a@b.c"},
        "breadcrumbs": {"values": [{"message": "a@b.c"}]},
        "extra": {"x": 1},
        "contexts": {"runtime": {"name": "CPython"}, "response": {"x": 1}},
        "exception": {"values": [{
            "type": "IntegrityError",
            "value": "Key (email)=(a@b.c) already exists",
            "stacktrace": {"frames": [{"function": "f", "vars": {"password": "x"}}]},
        }]},
        "tags": {"request_id": "r1"},
    }
    out = scrub_event(event)
    assert "request" not in out and "user" not in out and "breadcrumbs" not in out and "extra" not in out
    assert out["contexts"] == {"runtime": {"name": "CPython"}}
    exc = out["exception"]["values"][0]
    assert exc["type"] == "IntegrityError" and exc["value"] == "[removed]"
    assert "vars" not in exc["stacktrace"]["frames"][0]
    assert out["tags"] == {"request_id": "r1"}


def test_sentry_reporter_sends_scrubbed_event_with_tags():
    import sentry_sdk
    from sentry_sdk.transport import Transport

    sent = []

    class Fake(Transport):
        def capture_envelope(self, envelope):
            sent.append(envelope)

    rep = observability.SentryReporter("https://key@o0.ingest.example.invalid/1", "test", "abc", transport=Fake())
    try:
        try:
            password = "Password123!"  # noqa: F841 - must not be sent as a frame variable
            raise ValueError("student@example.com is broken")
        except ValueError as exc:
            rep.report(exc, {"request_id": "r-1", "route": "/x/{institution_id}", "institution_id": "3"})
        sentry_sdk.flush()
        events = [e.get_event() for e in sent if e.get_event()]
        assert events
        event = events[0]
        assert event["tags"]["request_id"] == "r-1"
        assert event["tags"]["institution_id"] == "3"
        blob = str(event)
        assert "student@example.com" not in blob
        assert "Password123!" not in blob
        from sentry_sdk.integrations import _installed_integrations

        assert _installed_integrations == set()  # nothing patched (asyncpg, logging, starlette ...)
    finally:
        sentry_sdk.init(dsn=None, default_integrations=False, auto_enabling_integrations=False)


async def test_metrics_endpoint_needs_token(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "metrics_token", "")
    assert (await client.get("/internal/metrics")).status_code == 404
    monkeypatch.setattr(s, "metrics_token", "m" * 40)
    assert (await client.get("/internal/metrics")).status_code == 401
    await client.get("/public/colleges/NOPE")
    r = await client.get("/internal/metrics", headers={"Authorization": "Bearer " + "m" * 40})
    assert r.status_code == 200
    assert 'mm_http_requests_total{method="GET",route="/public/colleges/{code}",status="4xx"}' in r.text
    assert "mm_http_request_duration_seconds_bucket" in r.text
    assert "/internal/metrics" not in r.text.split("mm_http_request_duration")[0]


# --- exam error-rate alert ---------------------------------------------------

NOW = datetime(2026, 12, 21, 10, 30, 20, tzinfo=timezone.utc)


class CapturingEmail:
    name = "capture"
    delivers = True

    def __init__(self):
        self.sent = []

    async def send(self, message):
        self.sent.append(message)


@pytest.fixture
def alert_owner(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "alert_owner_email", "owner@example.com")
    monkeypatch.setattr(s, "alert_webhook_url", "")
    mail = CapturingEmail()
    set_email_provider(mail)
    metrics.reset()
    yield mail
    metrics.reset()


async def _live_exam(sessionmaker, factory, status=ExamStatus.live.value):
    inst = await factory.institution("ALRT")
    async with sessionmaker() as s:
        s.add(Exam(institution_id=inst.id, title="CIA-1", status=status,
                   start_at=NOW - timedelta(minutes=30), end_at=NOW + timedelta(minutes=30)))
        await s.commit()


def _traffic(minutes_ago: int, requests: int, errors: int):
    minute = NOW.replace(second=0, microsecond=0) - timedelta(minutes=minutes_ago)
    for i in range(requests):
        metrics.observe("PUT", "/attempts/{attempt_id}/answers/{qid}", 500 if i < errors else 200, 0.02, minute)


async def _alerts(sessionmaker):
    async with sessionmaker() as s:
        return list((await s.execute(select(OpsAlert))).scalars())


async def test_alert_fires_once_when_errors_stay_above_1_percent(client, sessionmaker, factory, alert_owner):
    await _live_exam(sessionmaker, factory)
    for m in range(1, 6):
        _traffic(m, 100, 3)
    _traffic(0, 50, 50)  # current minute is incomplete and not judged yet
    out = await ops_alert_service.run_ops_tick(now=NOW, maker=sessionmaker)
    assert out["alert"]["requests"] == 500 and out["alert"]["errors"] == 15
    assert out["delivered"] is True
    [mail] = alert_owner.sent
    assert mail.to == "owner@example.com"
    assert "3.0%" in mail.subject
    assert "15 server errors in 500 requests" in mail.text
    [row] = await _alerts(sessionmaker)
    assert row.delivered is True

    # Still failing a minute later: cooldown, no second alert.
    _traffic(-1, 100, 10)
    out = await ops_alert_service.run_ops_tick(now=NOW + timedelta(minutes=1), maker=sessionmaker)
    assert out["alert"] is None
    assert len(alert_owner.sent) == 1


async def test_counts_from_instances_are_summed(sessionmaker, factory, alert_owner):
    minute = NOW.replace(second=0, microsecond=0) - timedelta(minutes=1)
    async with sessionmaker() as s:
        await ops_alert_service.flush_minutes(s, {minute: (10, 1)})
        await ops_alert_service.flush_minutes(s, {minute: (5, 2)})
        await s.commit()
        row = await s.get(ApiMinuteStat, minute)
        assert (row.requests, row.errors) == (15, 3)


@pytest.mark.parametrize("case", ["no_live_exam", "one_good_minute", "too_little_traffic", "scheduled_not_started"])
async def test_alert_does_not_fire(client, sessionmaker, factory, alert_owner, case):
    if case == "scheduled_not_started":
        inst = await factory.institution("ALRT")
        async with sessionmaker() as s:
            s.add(Exam(institution_id=inst.id, title="Later", status=ExamStatus.scheduled.value,
                       start_at=NOW + timedelta(hours=1), end_at=NOW + timedelta(hours=2)))
            await s.commit()
    elif case != "no_live_exam":
        await _live_exam(sessionmaker, factory)
    for m in range(1, 6):
        if case == "one_good_minute" and m == 3:
            _traffic(m, 100, 1)  # exactly 1% is not above 1%
        elif case == "too_little_traffic":
            _traffic(m, 5, 2)
        else:
            _traffic(m, 100, 5)
    out = await ops_alert_service.run_ops_tick(now=NOW, maker=sessionmaker)
    assert out["alert"] is None
    assert alert_owner.sent == []
    assert await _alerts(sessionmaker) == []


async def test_scheduled_exam_inside_window_counts_as_live(sessionmaker, factory, alert_owner):
    await _live_exam(sessionmaker, factory, status=ExamStatus.scheduled.value)
    for m in range(1, 6):
        _traffic(m, 20, 2)
    out = await ops_alert_service.run_ops_tick(now=NOW, maker=sessionmaker)
    assert out["alert"]["live_exams"] == 1


async def test_alert_without_owner_is_recorded_as_not_delivered(sessionmaker, factory, alert_owner, monkeypatch):
    monkeypatch.setattr(get_settings(), "alert_owner_email", "")
    await _live_exam(sessionmaker, factory)
    for m in range(1, 6):
        _traffic(m, 20, 2)
    out = await ops_alert_service.run_ops_tick(now=NOW, maker=sessionmaker)
    assert out["alert"] is not None and out["delivered"] is False
    [row] = await _alerts(sessionmaker)
    assert row.delivered is False


async def test_webhook_gets_counts_only(sessionmaker, factory, alert_owner, monkeypatch):
    monkeypatch.setattr(get_settings(), "alert_owner_email", "")
    monkeypatch.setattr(get_settings(), "alert_webhook_url", "https://hooks.example.invalid/x")
    posted = []

    async def fake_post(self, url, json=None, **kw):
        posted.append((url, json))
        return httpx.Response(200)

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    await _live_exam(sessionmaker, factory)
    for m in range(1, 6):
        _traffic(m, 20, 2)
    out = await ops_alert_service.run_ops_tick(now=NOW, maker=sessionmaker)
    assert out["delivered"] is True
    [(url, body)] = posted
    assert url == "https://hooks.example.invalid/x"
    assert set(body["detail"]) == {"window_minutes", "requests", "errors", "error_rate", "live_exams", "threshold"}
    assert "10.0%" in body["text"]


async def test_failed_flush_keeps_counts(sessionmaker, alert_owner):
    _traffic(1, 3, 1)

    class Broken:
        def __call__(self):
            raise RuntimeError("db down")

    with pytest.raises(RuntimeError):
        await ops_alert_service.run_ops_tick(now=NOW, maker=Broken())
    assert sum(r for r, _ in metrics.drain_minutes().values()) == 3
