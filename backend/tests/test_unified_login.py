"""US-47: one sign-in for everyone; failures never reveal whether an account exists."""
from __future__ import annotations

from app.models import RoleName
from app.services.auth_service import LOGIN_FAILED


async def test_staff_and_student_sign_in_on_one_endpoint(client, factory):
    inst = await factory.institution("ABC")
    await factory.user(email="rao@abc.edu.in", role=RoleName.teacher, institution=inst)
    await factory.user(email="s@abc.edu.in", role=RoleName.student, institution=inst, register_number="23CS001")
    staff = await client.post("/auth/login", json={"email": "Rao@ABC.edu.in", "password": "Password123!"})
    assert staff.status_code == 200, staff.text
    for code, roll in (("ABC", "23CS001"), (" abc ", " 23CS001 ")):
        r = await client.post("/auth/login", json={"institution_code": code, "register_number": roll,
                                                   "password": "Password123!"})
        assert r.status_code == 200, (code, r.text)
        me = await client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
        assert me.json()["roles"] == ["student"]


async def test_failures_share_one_message(client, factory):
    inst = await factory.institution("ABC")
    await factory.user(email="rao@abc.edu.in", role=RoleName.teacher, institution=inst)
    await factory.user(email="s@abc.edu.in", role=RoleName.student, institution=inst, register_number="23CS001")
    attempts = [
        {"email": "rao@abc.edu.in", "password": "wrong"},
        {"email": "nobody@abc.edu.in", "password": "Password123!"},
        {"institution_code": "ABC", "register_number": "23CS001", "password": "wrong"},
        {"institution_code": "ABC", "register_number": "99XX999", "password": "Password123!"},
        {"institution_code": "NOPE", "register_number": "23CS001", "password": "Password123!"},
    ]
    for body in attempts:
        r = await client.post("/auth/login", json=body)
        assert r.status_code == 401 and r.json()["detail"] == LOGIN_FAILED, body
    assert LOGIN_FAILED == "Email/roll number or password is incorrect"


async def test_rate_limit_counts_case_variants_together(client, factory):
    inst = await factory.institution("ABC")
    await factory.user(email="s@abc.edu.in", role=RoleName.student, institution=inst, register_number="23CS001")
    codes = []
    for i in range(7):
        body = {"institution_code": "abc" if i % 2 else "ABC", "register_number": "23CS001", "password": "wrong"}
        codes.append((await client.post("/auth/login", json=body)).status_code)
    # 5 allowed (login_max_attempts); without normalising, each spelling would get its own 5.
    assert codes == [401] * 5 + [429, 429]
