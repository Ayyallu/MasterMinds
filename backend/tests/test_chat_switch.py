"""The Super Admin turns the chatbot on or off for each college."""
from __future__ import annotations

from sqlalchemy import select

from app.config import get_settings
from app.models import AuditEvent, ChatSettings, Institution, RoleName
from tests.test_ai_generic_generation import _login
from tests.test_chat_limits import _ready, ai  # noqa: F401  (fixture)
from tests.test_chat_sharing import OFF, YES, _seen, _turn, storage_root  # noqa: F401  (fixture)
from tests.test_chat_threads import ASK, _body

COLLEGES = "/admin/chat/colleges"


async def _root(client, factory):
    await factory.user(email="root@example.com", role=RoleName.super_admin, is_super_admin=True)
    return await _login(client, "root@example.com")


async def _allow(client, inst, root, allowed):
    r = await client.put(f"{COLLEGES}/{inst.id}", json={"allowed": allowed}, headers=root)
    assert r.status_code == 200, r.text


async def test_a_new_college_starts_without_the_chatbot(sessionmaker):
    async with sessionmaker() as s:
        s.add(Institution(name="New", code="NEW", status="active"))
        await s.commit()
        assert await s.scalar(select(Institution.chat_allowed)) is False


async def test_turning_a_college_off_stops_everything_and_on_restores_it(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, doc, h, _ = await _ready(client, factory, sessionmaker)
    root = await _root(client, factory)
    r = await client.post(ASK, json=_body(inst, course), headers=h["stu"])
    assert r.status_code == 200, r.text
    thread = r.json()["thread_id"]
    row = {"institution_id": inst.id, "name": inst.name, "code": inst.code, "allowed": True,
           "on_for_students": True, "documents": 1}
    assert (await client.get(COLLEGES, headers=root)).json() == {"server_on": True, "colleges": [row]}

    await _allow(client, inst, root, False)
    await _allow(client, inst, root, False)  # again changes nothing
    base, sent = f"/institutions/{inst.id}", len(ai.sent)
    assert await _seen(client, inst, h["stu"]) == OFF
    refused = [
        await client.post(ASK, json=_body(inst, course), headers=h["stu"]),
        await client.get(f"/student/chat/threads/{thread}", headers=h["stu"]),
        await client.get(f"/student/chat/threads?institution_id={inst.id}", headers=h["stu"]),
        await _turn(client, inst, h["admin"]),
        await client.get(f"{base}/chat/documents", headers=h["admin"]),
        await client.get(f"{base}/chat/reports", headers=h["fac"]),
        await client.put(f"{base}/courses/{course}/syllabus/{doc}/sharing", json=YES, headers=h["fac"]),
        await client.post(f"{base}/courses/{course}/chat/try", json={"question": "Why?"}, headers=h["fac"]),
        await client.post(f"{base}/chat/try", json={"question": "Why?"}, headers=h["admin"]),
    ]
    assert [r.status_code for r in refused] == [404] * len(refused)
    assert len(ai.sent) == sent
    me = (await client.get("/auth/me", headers=h["fac"])).json()
    assert me["chat_available"] is False and me["colleges"][0]["chat_available"] is False
    assert (await client.get(f"{base}/chat/settings", headers=h["admin"])).json()["available"] is False
    assert (await client.get(f"{base}/ai/keys", headers=h["admin"])).json()["chat_available"] is False

    await _allow(client, inst, root, True)  # the college's own setting was kept
    assert (await _seen(client, inst, h["stu"]))["enabled"] is True
    assert (await client.get(f"/student/chat/threads/{thread}", headers=h["stu"])).status_code == 200
    async with sessionmaker() as s:
        events = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "chat.allowed_changed")
                                  .order_by(AuditEvent.id))).all()
        assert [(e.institution_id, e.detail) for e in events] == [
            (inst.id, {"previous": True, "new": False}), (inst.id, {"previous": False, "new": True})]


async def test_available_is_not_yet_on_for_students(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, _, _, h, _ = await _ready(client, factory, sessionmaker)
    async with sessionmaker() as s:
        (await s.get(ChatSettings, inst.id)).enabled = False
        await s.commit()
    row = (await client.get(COLLEGES, headers=await _root(client, factory))).json()["colleges"][0]
    assert (row["allowed"], row["on_for_students"]) == (True, False)
    assert await _seen(client, inst, h["stu"]) == OFF


async def test_one_college_does_not_change_another(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, _, _, h, _ = await _ready(client, factory, sessionmaker)
    other = await factory.institution("OTHER")
    await factory.user(email="oth@example.com", role=RoleName.institution_admin, institution=other)
    await _allow(client, other, await _root(client, factory), False)
    assert (await _seen(client, inst, h["stu"]))["enabled"] is True
    me = (await client.get("/auth/me", headers=await _login(client, "oth@example.com"))).json()
    assert me["chat_available"] is False


async def test_only_the_super_admin_may_change_it(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, _, _, h, _ = await _ready(client, factory, sessionmaker)
    for who in ("admin", "fac", "stu"):
        assert (await client.get(COLLEGES, headers=h[who])).status_code == 403
        assert (await client.put(f"{COLLEGES}/{inst.id}", json={"allowed": False}, headers=h[who])).status_code == 403
    root = await _root(client, factory)
    assert (await client.put(f"{COLLEGES}/999999", json={"allowed": True}, headers=root)).status_code == 404


async def test_the_server_stop_switch_wins(client, factory, sessionmaker, storage_root, ai, monkeypatch):  # noqa: F811
    inst, _, _, h, _ = await _ready(client, factory, sessionmaker)
    monkeypatch.setattr(get_settings(), "chat_enabled", False)
    assert await _seen(client, inst, h["stu"]) == OFF
    body = (await client.get(COLLEGES, headers=await _root(client, factory))).json()
    assert body["server_on"] is False and body["colleges"][0]["allowed"] is True
