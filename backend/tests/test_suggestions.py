"""US-116 to US-118 and US-121: suggestions about MasterMinds."""
from __future__ import annotations

import logging

import pytest_asyncio
from sqlalchemy import select

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import AuditEvent, Notification, RoleName, Suggestion, SuggestionVote, User, UserRole
from app.services import deletion_service, notification_service
from tests.test_ai_generic_generation import _login

IDEA = {"client_id": "client-0001", "kind": "feature", "area": "exams", "title": "Copy an exam",
        "text": "I want to copy last year's exam and change it."}


@pytest_asyncio.fixture
async def env(client, factory, sessionmaker):
    class E:
        pass

    e = E()
    e.client, e.maker = client, sessionmaker
    e.a, e.b = await factory.institution("AAA"), await factory.institution("BBB")
    e.users, e.h = {}, {}
    for name, role, college in (
        ("fac", RoleName.teacher, e.a), ("other", RoleName.teacher, e.a), ("admin", RoleName.institution_admin, e.a),
        ("stu", RoleName.student, e.a), ("far", RoleName.teacher, e.b),
    ):
        e.users[name] = await factory.user(email=f"sg_{name}@example.com", role=role, institution=college,
                                           full_name=f"Synthetic {name}")
        e.h[name] = await _login(client, f"sg_{name}@example.com")
    e.users["root"] = await factory.user(email="sg_root@example.com", is_super_admin=True)
    e.h["root"] = await _login(client, "sg_root@example.com")
    e.url = f"/institutions/{e.a.id}/suggestions"
    e.far_url = f"/institutions/{e.b.id}/suggestions"

    async def send(who="fac", **more):
        return await client.post(e.url, headers=e.h[who], json={**IDEA, **more})

    async def answer(sid, status, answer="", note=""):
        return await client.put(f"/admin/suggestions/{sid}", headers=e.h["root"],
                                json={"status": status, "answer": answer, "note": note})

    async def share(sid, **more):
        return await client.put(f"/admin/suggestions/{sid}/share", headers=e.h["root"],
                                json={"title": "Copy an exam", "text": "Copy an earlier exam as a draft.", **more})

    e.send, e.answer, e.share = send, answer, share
    return e


async def _titles(e, who, url=None):
    r = await e.client.get(url or e.url, headers=e.h[who])
    return [s["title"] for s in r.json()] if r.status_code == 200 else r.status_code


async def test_staff_send_and_see_their_own(env, caplog):
    caplog.set_level(logging.DEBUG, "masterminds")
    r = await env.send()
    assert r.status_code == 201 and r.json()["status"] == "new" and r.json()["can_withdraw"]
    assert (await env.send()).json()["id"] == r.json()["id"]  # pressed twice
    assert (await env.send("admin", client_id="client-0002", title="Dark reports", area=None)).status_code == 201
    assert await _titles(env, "fac") == ["Copy an exam"]
    assert await _titles(env, "other") == []
    assert await _titles(env, "admin") == ["Dark reports", "Copy an exam"]
    assert await _titles(env, "stu") == 403 and (await env.send("stu")).status_code == 403
    assert await _titles(env, "far") == 403 and (await env.send("root")).status_code == 403
    async with env.maker() as s:
        event = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "suggestion.sent"))
        assert event.detail == {"kind": "feature"}
    assert "last year's exam" not in "".join(r.getMessage() for r in caplog.records if r.name.startswith("masterminds"))


async def test_what_is_wrong_is_named(env):
    for change, words in (({"title": "ab"}, "title of 3 to 120"), ({"text": "short   "}, "10 to 2000"),
                          ({"text": "x" * 2001}, "10 to 2000"), ({"kind": "joke"}, "feature")):
        r = await env.send(**change)
        assert r.status_code == 422 and words in r.text
    r = await env.send(text="First line\r\nsecond\x07 line")
    assert r.json()["text"] == "First line\nsecond line"


async def test_ten_a_day(env):
    for i in range(10):
        assert (await env.send(client_id=f"client-{i:04}")).status_code == 201
    r = await env.send(client_id="client-9999")
    assert r.status_code == 429 and r.json()["detail"].startswith("You can send 10 suggestions a day")
    assert (await env.send(client_id="client-0000")).status_code == 201  # a repeat is not a new one


async def test_withdraw_only_your_own_new_one(env):
    sid = (await env.send()).json()["id"]
    assert (await env.client.delete(f"{env.url}/{sid}", headers=env.h["admin"])).status_code == 404
    assert (await env.client.delete(f"{env.far_url}/{sid}", headers=env.h["far"])).status_code == 404
    await env.answer(sid, "under_review")
    assert (await env.client.delete(f"{env.url}/{sid}", headers=env.h["fac"])).status_code == 409
    await env.answer(sid, "new")
    assert (await env.client.delete(f"{env.url}/{sid}", headers=env.h["fac"])).status_code == 204
    assert await _titles(env, "fac") == []


async def test_super_admin_finds_and_answers(env):
    sid = (await env.send()).json()["id"]
    await env.client.post(env.far_url, headers=env.h["far"],
                          json={**IDEA, "kind": "problem", "area": "app", "title": "100% battery", "text": "The app is slow."})
    dash = (await env.client.get("/admin/dashboard", headers=env.h["root"])).json()
    assert dash["new_suggestions"] == 2

    async def find(**params):
        r = await env.client.get("/admin/suggestions", headers=env.h["root"], params=params)
        assert r.status_code == 200, r.text
        return [i["title"] for i in r.json()["items"]]

    assert await find() == ["100% battery", "Copy an exam"]
    assert await find(kind="problem") == await find(q="0%") == await find(institution_id=env.b.id) == ["100% battery"]
    assert await find(area="exams", status="new") == ["Copy an exam"] and await find(q="_") == []
    assert (await env.client.get("/admin/suggestions", headers=env.h["admin"])).status_code == 403

    r = await env.answer(sid, "not_planned")
    assert r.status_code == 422 and r.json()["detail"] == "Write a short reason for the college"
    r = await env.answer(sid, "planned", "Next term.", "ask team")
    assert r.json()["note"] == "ask team" and r.json()["institution_code"] == "AAA"
    [mine] = (await env.client.get(env.url, headers=env.h["fac"])).json()
    assert (mine["status"], mine["answer"], mine["can_withdraw"]) == ("planned", "Next term.", False)
    assert "ask team" not in str(mine) and "note" not in mine
    assert (await env.answer(9999, "done")).status_code == 404


async def test_the_author_gets_one_email(env):
    box = CapturingProvider()
    set_email_provider(box)
    sid = (await env.send()).json()["id"]
    await env.answer(sid, "under_review")
    await env.answer(sid, "planned", "Next term.")
    await env.answer(sid, "planned", "Next term, in June.")
    await notification_service.deliver_pending(env.maker)
    [mail] = box.sent
    assert mail.to == "sg_fac@example.com" and "Copy an exam" in mail.text
    assert "is planned" in mail.text and "in June" in mail.text
    # No longer staff there: nothing is sent.
    async with env.maker() as s:
        role = await s.scalar(select(UserRole).where(UserRole.user_id == env.users["fac"].id))
        await s.delete(role)
        await s.commit()
    await env.answer(sid, "done")
    await notification_service.deliver_pending(env.maker)
    assert len(box.sent) == 1
    async with env.maker() as s:
        rows = (await s.scalars(select(Notification).order_by(Notification.id))).all()
        assert [r.status for r in rows] == ["sent", "skipped"]


async def test_shared_ideas_show_no_names_and_take_one_vote_each(env):
    sid = (await env.send()).json()["id"]
    shared = env.far_url + "/shared"
    vote = lambda who, url, voted=True, i=sid: env.client.put(  # noqa: E731
        f"{url}/shared/{i}/vote", headers=env.h[who], json={"voted": voted})
    assert (await env.client.get(shared, headers=env.h["far"])).json() == []
    assert (await vote("far", env.far_url)).status_code == 404
    assert (await env.client.put(f"/admin/suggestions/{sid}/share", headers=env.h["admin"],
                                 json={"title": "abc", "text": "x" * 20})).status_code == 403

    assert (await env.share(sid)).status_code == 200
    [idea] = (await env.client.get(shared, headers=env.h["far"])).json()
    assert idea == {"id": sid, "kind": "feature", "area": "exams", "title": "Copy an exam",
                    "text": "Copy an earlier exam as a draft.", "answer": None, "status": "new", "votes": 0,
                    "voted": False, "open": True}
    assert (await env.client.delete(f"{env.url}/{sid}", headers=env.h["fac"])).status_code == 409

    assert (await vote("far", env.far_url)).json()["votes"] == 1
    assert (await vote("far", env.far_url)).json()["votes"] == 1
    assert (await vote("other", env.url)).json()["votes"] == 2
    assert (await vote("stu", env.url)).status_code == 403 and (await vote("root", env.url)).status_code == 403
    r = await env.client.get("/admin/suggestions", headers=env.h["root"], params={"sort": "votes"})
    [row] = r.json()["items"]
    assert (row["votes"], row["colleges"]) == (2, 2)
    assert (await vote("other", env.url, False)).json() == {"id": sid, "votes": 1, "voted": False}

    await env.answer(sid, "done")
    assert (await vote("other", env.url)).status_code == 409
    r = await env.client.delete(f"/admin/suggestions/{sid}/share", headers=env.h["root"])
    assert r.json()["shared"] is None and r.json()["votes"] == 0
    assert (await env.client.get(shared, headers=env.h["far"])).json() == []


async def test_delete_and_account_deletion(env):
    first, second = (await env.send()).json()["id"], (await env.send(client_id="client-0002")).json()["id"]
    await env.share(first)
    await env.client.put(f"{env.url}/shared/{first}/vote", headers=env.h["fac"], json={"voted": True})
    async with env.maker() as s:
        await deletion_service._empty_account(s, await s.get(User, env.users["fac"].id))
        await s.commit()
        assert (await s.scalars(select(SuggestionVote))).all() == []
    names = {i["author_name"] for i in (await env.client.get(env.url, headers=env.h["admin"])).json()}
    assert names == {"Deleted user"}
    for sid in (first, second):
        assert (await env.client.delete(f"/admin/suggestions/{sid}", headers=env.h["admin"])).status_code == 403
        assert (await env.client.delete(f"/admin/suggestions/{sid}", headers=env.h["root"])).status_code == 204
    async with env.maker() as s:
        assert (await s.scalars(select(Suggestion))).all() == []
