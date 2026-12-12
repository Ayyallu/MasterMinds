"""US-04: account emails (invitations, password reset, access links, first admin)."""
from __future__ import annotations

import re

import pytest

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import RoleName

TOKEN_RE = re.compile(r"\?token=([A-Za-z0-9_\-%]+)")


async def _headers(client, email, password="Password123!"):
    r = await client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _token(message, path):
    assert f"{path}?token=" in message.text
    return TOKEN_RE.search(message.text).group(1)


@pytest.fixture
def outbox():
    box = CapturingProvider()
    set_email_provider(box)
    return box


@pytest.fixture
async def inst(factory):
    inst = await factory.institution("EM", name="Emerald College")
    await factory.user(email="em_admin@example.com", role=RoleName.institution_admin, institution=inst)
    return inst


async def test_invitation_is_emailed_and_token_not_returned(client, inst, outbox):
    h = await _headers(client, "em_admin@example.com")
    r = await client.post(
        f"/institutions/{inst.id}/invitations", json={"role": "teacher", "email": "New.Teacher@example.com"}, headers=h
    )
    assert r.status_code == 201
    body = r.json()
    assert body["email_sent"] is True and "invitation_token" not in body
    [msg] = outbox.sent
    assert msg.to == "new.teacher@example.com"
    assert "Emerald College" in msg.subject and "14 days" in msg.text
    assert msg.text.count("http://localhost:3000/invite?token=") == 1

    token = _token(msg, "/invite")
    accept = await client.post(
        "/invitations/accept", json={"token": token, "full_name": "Nia Teacher", "password": "Teacher#2026x"}
    )
    assert accept.status_code in (200, 201), accept.text


async def test_invitation_without_email_still_returns_link(client, inst, outbox):
    h = await _headers(client, "em_admin@example.com")
    r = await client.post(
        f"/institutions/{inst.id}/invitations", json={"role": "student", "register_number": "S-9"}, headers=h
    )
    assert r.json()["email_sent"] is False and r.json()["invitation_token"]
    assert outbox.sent == []


async def test_fallback_when_email_not_configured(client, inst):
    # Default console provider: nothing is sent, links are shown once as before.
    h = await _headers(client, "em_admin@example.com")
    r = await client.post(
        f"/institutions/{inst.id}/invitations", json={"role": "teacher", "email": "t@example.com"}, headers=h
    )
    assert r.json()["email_sent"] is False and r.json()["invitation_token"]


async def test_delivery_failure_falls_back_to_link(client, inst):
    set_email_provider(CapturingProvider(fail=True))
    h = await _headers(client, "em_admin@example.com")
    r = await client.post(
        f"/institutions/{inst.id}/invitations", json={"role": "teacher", "email": "t@example.com"}, headers=h
    )
    assert r.status_code == 201
    assert r.json()["email_sent"] is False and r.json()["invitation_token"]


async def test_forgot_password_emails_reset_link(client, factory, outbox):
    await factory.user(email="forgetful@example.com")
    r = await client.post("/auth/password/reset-request", json={"email": "Forgetful@example.com"})
    assert r.status_code == 202
    [msg] = outbox.sent
    assert msg.to == "forgetful@example.com" and "30 minutes" in msg.text
    token = _token(msg, "/reset-password")
    ok = await client.post("/auth/password/reset-confirm", json={"token": token, "new_password": "Brand#New2026"})
    assert ok.status_code == 204
    await _headers(client, "forgetful@example.com", "Brand#New2026")


async def test_forgot_password_unknown_email_same_response_no_mail(client, factory, outbox):
    await factory.user(email="real@example.com")
    known = await client.post("/auth/password/reset-request", json={"email": "real@example.com"})
    unknown = await client.post("/auth/password/reset-request", json={"email": "ghost@example.com"})
    assert known.status_code == unknown.status_code == 202
    # (A local dev server also returns a debug token; deployed ones never do.)
    assert {k for k in known.json() if k != "debug_reset_token"} == set(unknown.json()) == {"status"}
    assert [m.to for m in outbox.sent] == ["real@example.com"]


async def test_access_link_emailed_to_member_with_email(client, inst, factory, outbox):
    t = await factory.user(email="em_teacher@example.com", role=RoleName.teacher, institution=inst)
    h = await _headers(client, "em_admin@example.com")
    r = await client.post(f"/institutions/{inst.id}/members/{t.id}/access-link", headers=h)
    assert r.status_code == 201
    body = r.json()
    assert body["email_sent"] is True and body["sent_to"] == "em_teacher@example.com"
    assert "token" not in body
    [msg] = outbox.sent
    assert "7 days" in msg.text and "Emerald College" in msg.text
    token = _token(msg, "/reset-password")
    ok = await client.post("/auth/password/reset-confirm", json={"token": token, "new_password": "Teach#Again2026"})
    assert ok.status_code == 204


async def test_access_link_for_student_without_email_returns_token(client, inst, factory, outbox):
    s = await factory.user(role=RoleName.student, institution=inst, register_number="S-1")
    h = await _headers(client, "em_admin@example.com")
    r = await client.post(f"/institutions/{inst.id}/members/{s.id}/access-link", headers=h)
    assert r.json()["email_sent"] is False and r.json()["token"]
    assert outbox.sent == []


async def test_first_admin_gets_set_password_email(client, factory, outbox):
    await factory.user(email="root@example.com", is_super_admin=True)
    h = await _headers(client, "root@example.com")
    sub = await client.post(
        "/registrations",
        json={"institution_name": "Beta School", "requested_code": "BETA",
              "contact_name": "Head", "contact_email": "head@example.com"},
    )
    r = await client.post(
        f"/admin/registrations/{sub.json()['id']}/approve",
        json={"admin_email": "beta_admin@example.com", "admin_full_name": "Beta Admin"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["admin_setup_email_sent"] is True and "admin_temp_password" not in body
    [msg] = outbox.sent
    assert msg.to == "beta_admin@example.com" and "Beta School" in msg.subject
    token = _token(msg, "/reset-password")
    ok = await client.post("/auth/password/reset-confirm", json={"token": token, "new_password": "Beta#Admin2026"})
    assert ok.status_code == 204
    await _headers(client, "beta_admin@example.com", "Beta#Admin2026")


async def test_first_admin_temp_password_when_email_fails(client, factory):
    set_email_provider(CapturingProvider(fail=True))
    await factory.user(email="root@example.com", is_super_admin=True)
    h = await _headers(client, "root@example.com")
    sub = await client.post(
        "/registrations",
        json={"institution_name": "Gamma School", "requested_code": "GAMMA",
              "contact_name": "Head", "contact_email": "head@example.com"},
    )
    r = await client.post(
        f"/admin/registrations/{sub.json()['id']}/approve",
        json={"admin_email": "gamma_admin@example.com", "admin_full_name": "Gamma Admin"},
        headers=h,
    )
    body = r.json()
    assert body["admin_setup_email_sent"] is False
    await _headers(client, "gamma_admin@example.com", body["admin_temp_password"])


async def test_email_body_escapes_institution_name(client, factory, outbox):
    inst = await factory.institution("XSS", name="<b>Evil</b> & Co")
    await factory.user(email="x_admin@example.com", role=RoleName.institution_admin, institution=inst)
    h = await _headers(client, "x_admin@example.com")
    await client.post(f"/institutions/{inst.id}/invitations", json={"role": "teacher", "email": "v@example.com"}, headers=h)
    [msg] = outbox.sent
    assert "<b>Evil</b>" not in msg.html and "&lt;b&gt;Evil&lt;/b&gt; &amp; Co" in msg.html


def test_provider_selection_falls_back_when_unconfigured(monkeypatch):
    from app.config import get_settings
    from app.email import service

    s = get_settings()
    set_email_provider(None)
    monkeypatch.setattr(service, "_cached", None)
    monkeypatch.setattr(s, "email_provider", "smtp")
    monkeypatch.setattr(s, "smtp_host", "")
    assert service.get_email_provider().name == "console"
    monkeypatch.setattr(service, "_cached", None)
    monkeypatch.setattr(s, "email_provider", "resend")
    monkeypatch.setattr(s, "resend_api_key", "re_dummy")
    monkeypatch.setattr(s, "email_from", "MasterMinds <no-reply@example.com>")
    assert service.get_email_provider().name == "resend"
    monkeypatch.setattr(service, "_cached", None)
