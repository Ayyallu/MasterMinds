"""US-138: a college's own mail server."""
from __future__ import annotations

import smtplib
import socket
import ssl

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.email import providers, set_email_provider
from app.email.providers import CapturingProvider, CollegeSmtpProvider, EmailError, EmailMessage
from app.models import AuditEvent, InstitutionEmail, Notification, RoleName, UserRole, Role
from app.services import college_email_service as service, notification_service as notify

GOOD = {"sender_name": "Alpha College", "sender_email": "exams@alpha.edu", "host": "smtp.alpha.edu", "port": 587,
        "username": "exams@alpha.edu", "password": "mail-secret-77"}


@pytest.fixture
def boxes(monkeypatch):
    """The college's server by host, instead of a real one."""
    monkeypatch.setattr(get_settings(), "ai_keys_secret", "k" * 40)
    out: dict[str, CapturingProvider] = {}
    monkeypatch.setattr(service, "build", lambda row: out.setdefault(row.host, CapturingProvider()))
    return out


@pytest.fixture
async def col(client, factory):
    a, b = await factory.institution("ALP", "Alpha College"), await factory.institution("BET", "Beta College")
    admin = await factory.user(email="admin@alpha.edu", role=RoleName.institution_admin, institution=a)
    fac = await factory.user(email="fac@alpha.edu", role=RoleName.teacher, institution=a)
    return {"a": a, "b": b, "admin": admin, "fac": fac, "url": f"/institutions/{a.id}/email-settings",
            "h": await _login(client, "admin@alpha.edu")}


async def _login(client, email):
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _turn_on(client, col, **more):
    assert (await client.put(col["url"], headers=col["h"], json={**GOOD, **more})).status_code == 200
    r = await client.post(f"{col['url']}/test", headers=col["h"])
    assert r.json()["ok"] is True, r.text
    return r.json()


async def _both_colleges(factory, sessionmaker, col, user):
    from app.models import InstitutionMembership

    async with sessionmaker() as s:
        s.add(InstitutionMembership(user_id=user.id, institution_id=col["b"].id, status="active"))
        await s.commit()


async def test_saved_then_used_after_a_test_email(client, col, boxes, sessionmaker):
    r = await client.put(col["url"], headers=col["h"], json=GOOD)
    assert r.json()["in_use"] is False and r.json()["saved"]["host"] == "smtp.alpha.edu"
    assert "mail-secret-77" not in r.text and "password" not in r.json()["saved"]
    out = await client.post(f"{col['url']}/test", headers=col["h"])
    assert out.json()["in_use"] is True and out.json()["sent_to"] == "admin@alpha.edu"
    assert [m.to for m in boxes["smtp.alpha.edu"].sent] == ["admin@alpha.edu"]
    async with sessionmaker() as s:
        row = await s.get(InstitutionEmail, col["a"].id)
        assert "mail-secret" not in row.encrypted_password
        events = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type.like("email.%")))).all()
        assert len(events) == 2 and "mail-secret" not in str([e.detail for e in events])

    # Any change has to be tested again; the same values change nothing.
    same = {**GOOD, "password": ""}
    assert (await client.put(col["url"], headers=col["h"], json=same)).json()["in_use"] is True
    r = await client.put(col["url"], headers=col["h"], json={**same, "sender_name": "Alpha Exams"})
    assert r.json()["in_use"] is False


async def test_saved_password_never_goes_to_another_server(client, col, boxes):
    await _turn_on(client, col)
    for change in ({"host": "smtp.evil.example"}, {"port": 465}, {"username": "other"}):
        r = await client.put(col["url"], headers=col["h"], json={**GOOD, "password": "", **change})
        assert r.status_code == 422 and "password again" in r.json()["detail"]
    assert (await client.get(col["url"], headers=col["h"])).json()["in_use"] is True


async def test_failed_test_says_why_and_stays_off(client, col, boxes):
    boxes["smtp.alpha.edu"] = CapturingProvider()

    async def refuse(_):
        raise EmailError("no", "login")

    boxes["smtp.alpha.edu"].send = refuse
    await client.put(col["url"], headers=col["h"], json=GOOD)
    out = (await client.post(f"{col['url']}/test", headers=col["h"])).json()
    assert out["ok"] is False and out["in_use"] is False and "app password" in out["problem"]


@pytest.mark.parametrize("change", [
    {"host": "localhost"}, {"host": "10.0.0.5"}, {"host": "a b.example"}, {"host": "x.example\r\n"[:9] + "\n.y"},
    {"port": 25}, {"port": 5432}, {"sender_email": "nobody"}, {"sender_name": "A\r\nBcc: x@y.z"}, {"password": ""},
    {"password": "x" * 501}, {"username": " "},
])
async def test_refused_settings(client, col, boxes, change):
    r = await client.put(col["url"], headers=col["h"], json={**GOOD, **change})
    assert r.status_code == 422, r.text


async def test_only_the_college_admin(client, col, boxes, factory):
    await factory.user(email="admin@beta.edu", role=RoleName.institution_admin, institution=col["b"])
    for email in ("fac@alpha.edu", "admin@beta.edu"):
        h = await _login(client, email)
        assert (await client.get(col["url"], headers=h)).status_code == 403
        assert (await client.put(col["url"], headers=h, json=GOOD)).status_code == 403
        assert (await client.post(f"{col['url']}/test", headers=h)).status_code == 403
        assert (await client.delete(col["url"], headers=h)).status_code == 403


async def test_not_without_the_server_secret(client, col, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_keys_secret", "")
    assert (await client.get(col["url"], headers=col["h"])).json()["can_save"] is False
    assert (await client.put(col["url"], headers=col["h"], json=GOOD)).status_code == 503


async def test_links_and_invitations_use_it_until_removed(client, col, boxes):
    await _turn_on(client, col)
    mine = boxes["smtp.alpha.edu"].sent
    mine.clear()
    link = f"/institutions/{col['a'].id}/members/{col['fac'].id}/access-link"
    r = await client.post(link, headers=col["h"])
    assert r.json()["email_sent"] is True and "token" not in r.json()
    r = await client.post(f"/institutions/{col['a'].id}/invitations", headers=col["h"],
                          json={"role": "teacher", "email": "new@alpha.edu"})
    assert r.json()["email_sent"] is True
    await client.post("/auth/password/reset-request", json={"email": "fac@alpha.edu"})
    assert [m.to for m in mine] == ["fac@alpha.edu", "new@alpha.edu", "fac@alpha.edu"]

    assert (await client.delete(col["url"], headers=col["h"])).status_code == 204
    r = await client.post(link, headers=col["h"])
    assert r.json()["email_sent"] is False and r.json()["token"]


@pytest.mark.parametrize("where", ["other college", "platform role"])
async def test_a_link_that_opens_more_than_this_college_never_goes_there(
    client, col, boxes, factory, sessionmaker, where
):
    """Else a College Admin could read a link into another college."""
    await _turn_on(client, col)
    if where == "other college":
        await _both_colleges(factory, sessionmaker, col, col["fac"])
    else:
        async with sessionmaker() as s:
            role = await s.scalar(select(Role.id).where(Role.name == RoleName.central_academic_reviewer.value))
            s.add(UserRole(user_id=col["fac"].id, role_id=role))
            await s.commit()
    mine = boxes["smtp.alpha.edu"].sent
    mine.clear()
    await client.post("/auth/password/reset-request", json={"email": "fac@alpha.edu"})
    assert mine == []
    platform = CapturingProvider()
    set_email_provider(platform)
    await client.post("/auth/password/reset-request", json={"email": "fac@alpha.edu"})
    assert mine == [] and [m.to for m in platform.sent] == ["fac@alpha.edu"]


async def _rows(sessionmaker, col, kinds, user=None):
    async with sessionmaker() as s:
        for n, kind in enumerate(kinds):
            s.add(Notification(
                institution_id=col["a"].id, user_id=(user or col["fac"]).id, kind=kind, channel="email",
                payload={"approved": True}, dedupe_key=f"{kind}:{n}:{(user or col['fac']).id}", status="pending",
                attempts=0, not_before=notify._utcnow(), created_at=notify._utcnow()))
        await s.commit()


async def _states(sessionmaker):
    async with sessionmaker() as s:
        return [(r.status, r.attempts) for r in (await s.scalars(select(Notification).order_by(Notification.id)))]


async def test_notices_go_through_it(client, col, boxes, sessionmaker):
    await _turn_on(client, col)
    boxes["smtp.alpha.edu"].sent.clear()
    await _rows(sessionmaker, col, [notify.REGISTRATION_DECISION] * 2)
    assert await notify.deliver_pending(sessionmaker) == 2
    assert len(boxes["smtp.alpha.edu"].sent) == 2
    assert await _states(sessionmaker) == [("sent", 0)] * 2


async def test_a_broken_server_is_given_up_and_shown(client, col, boxes, sessionmaker, monkeypatch):
    await _turn_on(client, col)
    monkeypatch.setattr(notify, "COLLEGE_AT_ONCE", 1)
    tries = []

    async def down(message):
        tries.append(message)
        raise EmailError("gone", "connect")

    boxes["smtp.alpha.edu"].send = down
    await _rows(sessionmaker, col, [notify.REGISTRATION_DECISION] * 8)
    assert await notify.deliver_pending(sessionmaker) == 0
    assert len(tries) == service.GIVE_UP_AFTER
    assert await _states(sessionmaker) == [("pending", 1)] * 8
    out = (await client.get(col["url"], headers=col["h"])).json()
    assert out["in_use"] is True and "could not be reached" in out["problem"] and out["problem_at"]


async def test_bulk_reset_links_follow_the_same_rule(client, col, boxes, factory, sessionmaker):
    await _turn_on(client, col)
    both = await factory.user(email="both@alpha.edu", role=RoleName.teacher, institution=col["a"])
    await _both_colleges(factory, sessionmaker, col, both)
    async with sessionmaker() as s:
        ids = [col["fac"].id, both.id]
        assert await service.reachable(s, col["a"].id, ids) == {col["fac"].id}
        set_email_provider(CapturingProvider())
        assert await service.reachable(s, col["a"].id, ids) == set(ids)
        rows = [Notification(id=i, institution_id=col["a"].id, user_id=uid, kind=notify.PASSWORD_RESET_BULK)
                for i, uid in enumerate(ids)]
        ways = await notify._routes(s, rows)
        assert [ways[0][0], ways[1][0]] == [col["a"].id, None]


# --- The connection ------------------------------------------------------------


def _college(**more):
    return CollegeSmtpProvider(**{
        "host": "smtp.alpha.edu", "port": 587, "username": "u", "password": "p", "sender_name": "Älpha, College",
        "sender_email": "exams@alpha.edu", "timeout": 1.0, **more})


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.1.2.3", "169.254.169.254", "192.168.1.1", "100.64.0.1", "::1", "fd00::1", "::ffff:10.0.0.1",
    "0.0.0.0", "224.0.0.1",
])
async def test_never_connects_to_our_own_network(monkeypatch, address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    monkeypatch.setattr(providers.socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 587)), (family, socket.SOCK_STREAM, 6, "", (address, 587))])
    monkeypatch.setattr(providers.socket, "create_connection", lambda *a, **k: pytest.fail("connected"))
    with pytest.raises(EmailError) as err:
        await _college().send(EmailMessage("a@b.example", "s", "t"))
    assert err.value.code == "address"


async def test_connects_to_the_address_that_was_checked(monkeypatch):
    seen = []

    def connect(address, timeout):
        seen.append(address)
        raise ConnectionRefusedError

    monkeypatch.setattr(providers.socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:4700::1", 465, 0, 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 465))])
    monkeypatch.setattr(providers.socket, "create_connection", connect)
    for port in (465, 587):
        with pytest.raises(EmailError) as err:
            await _college(port=port).send(EmailMessage("a@b.example", "s", "t"))
        assert err.value.code == "connect"
    assert seen == [("8.8.8.8", 465)] * 2


async def test_no_password_without_encryption(monkeypatch):
    """A server without STARTTLS gets neither the password nor the email."""
    here, there = socket.socketpair()
    there.sendall(b"220 hello\r\n250 plain.example\r\n")
    monkeypatch.setattr(providers, "public_address", lambda host, port: ("8.8.8.8", port))
    monkeypatch.setattr(providers.socket, "create_connection", lambda *a, **k: here)
    with pytest.raises(EmailError) as err:
        await _college(password="mail-secret").send(EmailMessage("a@b.example", "s", "t"))
    assert err.value.code == "tls"
    said = there.recv(4096)
    there.close()
    assert b"ehlo" in said.lower() and b"AUTH" not in said


async def test_a_server_that_hangs_up_on_a_wrong_password(monkeypatch):
    class Hangs(providers._Smtp):
        def connect(self, host, port):
            return 220, b""

        def starttls(self, context):
            return 220, b""

        def login(self, user, password):
            raise smtplib.SMTPServerDisconnected("closed")

    monkeypatch.setattr(providers, "_Smtp", Hangs)
    with pytest.raises(EmailError) as err:
        await _college().send(EmailMessage("a@b.example", "s", "t"))
    assert err.value.code == "login"


async def test_a_silent_server_is_given_up(monkeypatch):
    here, there = socket.socketpair()
    here.settimeout(0.2)
    monkeypatch.setattr(providers, "public_address", lambda host, port: ("8.8.8.8", port))
    monkeypatch.setattr(providers.socket, "create_connection", lambda *a, **k: here)
    with pytest.raises(EmailError) as err:
        await _college(timeout=0.2).send(EmailMessage("a@b.example", "s", "t"))
    there.close()
    assert err.value.code == "connect"


def test_reasons_and_sender():
    assert str(_college().mime(EmailMessage("a@b.example", "s", "t", "<p>t</p>"))["From"]).endswith("<exams@alpha.edu>")
    code = providers._smtp_code
    assert code(smtplib.SMTPAuthenticationError(535, b"no")) == "login"
    assert code(ssl.SSLCertVerificationError()) == "tls"
    assert code(smtplib.SMTPSenderRefused(550, b"no", "x")) == "sender"
    assert code(smtplib.SMTPRecipientsRefused({})) == "recipient"
    assert code(smtplib.SMTPDataError(554, b"no")) == "other"
    assert code(TimeoutError()) == "connect" and code(socket.gaierror()) == "connect"
