"""Security review of 2027-01-01: what one college may do to an account that
another college also uses, ended memberships, and college documents."""
from __future__ import annotations

from sqlalchemy import select

from app.models import InstitutionMembership, RoleName, User
from tests.test_chat_college import _publish
from tests.test_chat_limits import _ready, ai  # noqa: F401  (fixture)
from tests.test_chat_sharing import storage_root  # noqa: F401  (fixture)
from tests.test_cohorts import _batch, _headers, _setup
from tests.test_student_edit import _body

PASSWORD = "Str0ng-Passage-77"
SHARED = "This account is also used outside your college. Ask the Super Admin to change its name or email."


async def _student(client, base, h, batch):
    """A student without an email, and the link the College Admin was shown."""
    out = (await client.post(f"{base}/students", json=_body(batch), headers=h)).json()
    return out["user_id"], out["token"]


async def _join_other_college(client, factory, token):
    """The student sets a password and joins a second college with the same account."""
    assert (await client.post("/auth/password/reset-confirm", json={"token": token, "new_password": PASSWORD})).status_code == 204
    other = await factory.institution("BBB")
    await factory.user(email="admin@bbb.edu", role=RoleName.institution_admin, institution=other)
    hb = await _headers(client, "admin@bbb.edu")
    inv = (await client.post(f"/institutions/{other.id}/invitations",
                             json={"role": "teacher"}, headers=hb)).json()
    return other, inv["invitation_token"]


async def _sign_in(client, code, password=PASSWORD):
    r = await client.post("/auth/login", json={"institution_code": code, "register_number": "23CS001", "password": password})
    return r


async def _accept(client, inst, token):
    mine = {"Authorization": f"Bearer {(await _sign_in(client, inst.code)).json()['access_token']}"}
    r = await client.post("/invitations/accept-signed-in", json={"token": token}, headers=mine)
    assert r.status_code == 200, r.text
    return mine


async def test_college_cannot_set_the_email_of_a_shared_account(client, factory, sessionmaker):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    uid, link = await _student(client, base, h, b)
    _, invitation = await _join_other_college(client, factory, link)
    await _accept(client, inst, invitation)

    for change in ({"email": "attacker@example.com"}, {"full_name": "Somebody Else"}):
        r = await client.put(f"{base}/students/{uid}", json=_body(b, **change), headers=h)
        assert (r.status_code, r.json()["detail"]) == (403, SHARED)
    # The same through the import, which reports the row.
    prog = (await client.get(f"{base}/programmes", headers=h)).json()[0]["code"]
    head = "roll_number,full_name,email,programme_code,batch,section\n"
    for who in ("Asha Rao,attacker@example.com", "Somebody Else,"):
        r = await client.post(f"{base}/students/import", headers=h, json={
            "csv_text": f"{head}23CS001,{who},{prog},{b['name']},A\n", "commit": True})
        assert r.json()["errors"] == [{"row": 1, "message": SHARED}], r.text
    async with sessionmaker() as s:
        user = await s.get(User, uid)
        assert (user.email, user.full_name) == (None, "Asha Rao")

    # Their own college may still move them, and import the unchanged row again.
    assert (await client.put(f"{base}/students/{uid}", json=_body(b, "B"), headers=h)).status_code == 200
    r = await client.post(f"{base}/students/import", headers=h, json={
        "csv_text": f"{head}23CS001,Asha Rao,,{prog},{b['name']},A\n", "commit": True})
    assert r.json()["updated"] == 1 and not r.json()["errors"], r.text
    # The Super Admin may change it.
    await factory.user(email="root@platform.example", is_super_admin=True)
    root = await _headers(client, "root@platform.example")
    r = await client.put(f"{base}/students/{uid}", json=_body(b, email="asha@example.com"), headers=root)
    assert r.status_code == 200, r.text


async def test_old_links_end_when_the_account_joins_another_college(client, factory):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    uid, link = await _student(client, base, h, b)
    _, invitation = await _join_other_college(client, factory, link)
    # A second link that the first college keeps.
    r = await client.post(f"{base}/members/{uid}/access-link", headers=h)
    assert r.status_code == 201, r.text
    kept = r.json()["token"]
    mine = await _accept(client, inst, invitation)
    r = await client.post("/auth/password/reset-confirm", json={"token": kept, "new_password": "Taken-Over-9911"})
    assert r.status_code == 401, r.text
    assert (await _sign_in(client, inst.code)).status_code == 200  # the password still works
    assert (await client.get("/auth/me", headers=mine)).status_code == 200  # and the session


async def test_ended_membership_is_not_approved_again(client, factory, sessionmaker):
    inst, h, base, _ = await _setup(client, factory)
    student = await factory.user(email="a@abc.edu", role=RoleName.student, institution=inst, register_number="CS1")
    approve = lambda: client.post(f"{base}/memberships/approve", json={"user_id": student.id}, headers=h)  # noqa: E731
    assert (await approve()).status_code == 200  # already active: nothing to do
    async with sessionmaker() as s:
        m = await s.scalar(select(InstitutionMembership).where(InstitutionMembership.user_id == student.id))
        m.status = "disabled"
        await s.commit()
    assert (await approve()).status_code == 409
    async with sessionmaker() as s:
        m = await s.scalar(select(InstitutionMembership).where(InstitutionMembership.user_id == student.id))
        assert m.status == "disabled"


async def test_college_documents_are_not_downloaded_as_plain_documents(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, _, _, h, _ = await _ready(client, factory, sessionmaker)
    draft = (await _publish(client, inst, h, publish=False)).rsplit("/", 1)[1]
    for who in ("fac", "stu"):
        r = await client.get(f"/institutions/{inst.id}/documents/{draft}/download", headers=h[who])
        assert r.status_code in (403, 404), who
    r = await client.get(f"/institutions/{inst.id}/documents/{draft}/download", headers=h["fac"])
    assert r.status_code == 404 and b"Exam hall" not in r.content
