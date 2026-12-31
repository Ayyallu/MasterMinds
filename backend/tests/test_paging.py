"""US-24: the lists of people and exams come in pages and are searched on the server."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.models import (
    AuditEvent, Exam, InstitutionMembership, Role, RoleName, User, UserRole,
)
from sqlalchemy import func, select

NOW = datetime.now(timezone.utc)


async def _headers(client, email):
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def college(client, factory, sessionmaker):
    inst, other = await factory.institution("PG"), await factory.institution("PG2")
    await factory.user(email="admin@pg.example.com", role=RoleName.institution_admin, institution=inst)
    fac = await factory.user(email="fac@pg.example.com", role=RoleName.teacher, institution=inst)
    async with sessionmaker() as s:
        role = await s.scalar(select(Role.id).where(Role.name == RoleName.student.value))
        users = [User(full_name=f"Student {i:03}", email=f"s{i}@pg.example.com", hashed_password="x", status="active")
                 for i in range(230)]
        s.add_all(users)
        await s.flush()
        for i, u in enumerate(users):
            college = other if i == 229 else inst
            s.add(InstitutionMembership(user_id=u.id, institution_id=college.id, register_number=f"MM-DEMO-{i:03}",
                                        status="pending" if i < 3 else "active"))
            s.add(UserRole(user_id=u.id, role_id=role, institution_id=college.id))
        await s.commit()
    return {"id": inst.id, "base": f"/institutions/{inst.id}", "h": await _headers(client, "admin@pg.example.com"),
            "fac": fac, "fac_h": await _headers(client, "fac@pg.example.com")}


async def test_people_in_pages(client, college):
    c = college

    async def get(query):
        r = await client.get(f"{c['base']}/members?{query}", headers=c["h"])
        assert r.status_code == 200, r.text
        return r.json()

    first = await get("role=student&page=1")
    assert (first["total"], first["page_size"], first["next_page"], len(first["items"])) == (229, 50, 2, 50)
    last = await get("role=student&page=5")
    assert (len(last["items"]), last["next_page"]) == (29, None)
    assert {i["user_id"] for i in first["items"]}.isdisjoint({i["user_id"] for i in last["items"]})
    # Never more than 200, whatever is asked for, also for older apps.
    big = await get("role=student&page=1&page_size=10000")
    assert (len(big["items"]), big["page_size"], big["next_page"]) == (200, 200, 2)
    assert len(await get("role=student")) == 200

    found = await get("role=student&page=1&q=mm-demo-201")
    assert [i["register_number"] for i in found["items"]] == ["MM-DEMO-201"] and found["total"] == 1
    assert (await get("page=1&q=mm-demo-229"))["total"] == 0  # another college's
    assert (await get("page=1&q=%25"))["total"] == 0  # a percent sign is only text
    assert (await get("page=1&q=S7%40pg"))["items"][0]["full_name"] == "Student 007"
    assert (await get("role=student&status=pending&page=1&page_size=1"))["total"] == 3
    staff = await get("role=teacher&role=institution_admin")
    assert sorted(i["email"] for i in staff) == ["admin@pg.example.com", "fac@pg.example.com"]


async def test_exams_in_pages(client, college, sessionmaker):
    c = college
    async with sessionmaker() as s:
        s.add_all([Exam(institution_id=c["id"], title=f"Quiz {i}", status="draft",
                        created_by_user_id=c["fac"].id if i < 2 else None) for i in range(60)])
        s.add_all([
            Exam(institution_id=c["id"], title="Old", status="archived"),
            Exam(institution_id=c["id"], title="Started", status="scheduled", start_at=NOW - timedelta(minutes=5),
                 end_at=NOW + timedelta(hours=1)),
            Exam(institution_id=c["id"], title="Over", status="live", start_at=NOW - timedelta(hours=2),
                 end_at=NOW - timedelta(hours=1)),
        ])
        await s.commit()

    async def get(query, head="h"):
        r = await client.get(f"{c['base']}/exams{query}", headers=c[head])
        assert r.status_code == 200, r.text
        return r.json()

    # The clock moved two of them on: the filter goes by where they are now.
    live = await get("?page=1&status=live")
    assert [e["title"] for e in live["items"]] == ["Started"]
    assert [e["title"] for e in (await get("?page=1&status=closed"))["items"]] == ["Over"]
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.event_type == "exam.closed")) == 1
    page = await get("?page=1&archived=false")
    assert (page["total"], len(page["items"]), page["next_page"]) == (62, 50, 2)
    assert (await get("?page=1"))["total"] == 63 and len(await get("")) == 63
    assert [e["title"] for e in (await get("?page=1&q=quiz%2059"))["items"]] == ["Quiz 59"]
    assert (await get("?page=1", "fac_h"))["total"] == 2
    assert (await client.get(f"{c['base']}/dashboard", headers=c["h"])).json()["exams_by_status"]["draft"] == 60
    assert (await client.get(f"{c['base']}/exams?status=nonsense", headers=c["h"])).status_code == 422
