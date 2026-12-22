"""Regression tests for the critical and high FastAPI review findings."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models import AcademicYear, Course, GenerationJob, RoleName, Term, User
from app.services.attempt_service import _validate_answer
from app.services.auth_service import AuthError
from app.services.scoring_service import _numeric_match


async def _login(client, email: str) -> dict:
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _two_colleges(factory, sessionmaker):
    a = await factory.institution("RVA")
    b = await factory.institution("RVB")
    await factory.user(email="rva_admin@example.com", role=RoleName.institution_admin, institution=a)
    await factory.user(email="rvb_admin@example.com", role=RoleName.institution_admin, institution=b)
    async with sessionmaker() as s:
        year_b = AcademicYear(institution_id=b.id, name="2026-27")
        s.add(year_b)
        await s.flush()
        course_b = Course(institution_id=b.id, code="B101", name="Secret B Course")
        term_b = Term(institution_id=b.id, academic_year_id=year_b.id, name="B term")
        s.add_all([course_b, term_b])
        await s.commit()
        return a, b, course_b.id, term_b.id


# --- CRITICAL: extreme numerical answers ------------------------------------
def test_extreme_stored_answer_scores_wrong_instead_of_crashing():
    # Finite but overflows when subtracted: must not raise decimal.Overflow.
    assert _numeric_match("1e1000000", "3.14", "0.01") is False
    assert _numeric_match("3.14", "1e1000000", None) is False
    assert _numeric_match("3.13", "3.14", "0.01") is True


@pytest.mark.parametrize("bad", ["1e1000000", "-1e999999", "1e-1000000", "9" * 41])
def test_extreme_student_answer_is_refused(bad):
    q = {"type": "numerical", "option_order": []}
    with pytest.raises(AuthError):
        _validate_answer(q, SimpleNamespace(numerical_value=bad, selected_option_ids=None))
    ok = _validate_answer(q, SimpleNamespace(numerical_value="-12.5e3", selected_option_ids=None))
    assert ok == {"numerical_value": "-12.5e3"}


async def test_extreme_numerical_key_is_refused(client, factory):
    inst = await factory.institution("RVN")
    await factory.user(email="rvn_admin@example.com", role=RoleName.institution_admin, institution=inst)
    h = await _login(client, "rvn_admin@example.com")
    for field in ("numerical_answer", "numerical_tolerance"):
        body = {"type": "numerical", "text": "q", "numerical_answer": "2"}
        body[field] = "1e1000000"
        r = await client.post(f"/institutions/{inst.id}/questions", json=body, headers=h)
        assert r.status_code == 422, r.text


# --- HIGH: idempotency key scoped per user ----------------------------------
async def test_idempotency_key_never_returns_another_colleges_job(client, factory, sessionmaker):
    a, b, _, _ = await _two_colleges(factory, sessionmaker)
    body = {"question_type": "single_mcq", "count": 2, "subject": "Physics",
            "idempotency_key": "shared-key-123"}
    rb = await client.post(f"/institutions/{b.id}/ai/generate", json=body,
                           headers=await _login(client, "rvb_admin@example.com"))
    assert rb.status_code == 201, rb.text
    ha = await _login(client, "rva_admin@example.com")
    ra = await client.post(f"/institutions/{a.id}/ai/generate", json=body, headers=ha)
    assert ra.status_code == 201, ra.text
    assert ra.json()["id"] != rb.json()["id"]
    # The same user repeating the key still gets their own first job.
    again = await client.post(f"/institutions/{a.id}/ai/generate", json=body, headers=ha)
    assert again.json()["id"] == ra.json()["id"]
    async with sessionmaker() as s:
        jobs = (await s.scalars(select(GenerationJob).where(
            GenerationJob.idempotency_key == "shared-key-123"))).all()
        assert {j.institution_id for j in jobs} == {a.id, b.id}


# --- HIGH: oversized bodies refused before they are read --------------------
async def test_oversized_request_is_refused(client, factory):
    from app.config import get_settings

    inst = await factory.institution("RVD")
    await factory.user(email="rvd_admin@example.com", role=RoleName.institution_admin, institution=inst)
    h = await _login(client, "rvd_admin@example.com")
    big = b"x" * (get_settings().upload_max_bytes + 2 * 1024 * 1024)
    r = await client.post(f"/institutions/{inst.id}/documents", headers=h,
                          files={"file": ("big.txt", big, "text/plain")})
    assert r.status_code == 413
    # Just over the file limit but under the body limit: the bounded read
    # still lets the service refuse it by size.
    over = b"x" * (get_settings().upload_max_bytes + 10)
    r = await client.post(f"/institutions/{inst.id}/documents", headers=h,
                          files={"file": ("over.txt", over, "text/plain")})
    assert 400 <= r.status_code < 500 and r.status_code != 413, r.text


# --- HIGH: legacy roster import ---------------------------------------------
async def test_roster_import_reports_taken_email_and_caps_rows(client, factory, sessionmaker):
    from app.services import roster_service

    inst = await factory.institution("RVR")
    await factory.user(email="rvr_admin@example.com", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="taken@example.com", role=RoleName.teacher, institution=inst)
    h = await _login(client, "rvr_admin@example.com")
    url = f"/institutions/{inst.id}/roster/import"

    csv_text = ("register_number,full_name,email\n"
                "T1,New One,new1@example.com\nT2,Clash,TAKEN@example.com\n")
    r = await client.post(url, json={"csv_text": csv_text, "commit": True}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "failed"
    assert body["error_rows"] == 1
    assert "already exists" in str(body["errors"])
    async with sessionmaker() as s:
        assert (await s.scalar(select(User).where(User.email == "new1@example.com"))) is None

    # Duplicate emails inside the file are a row error, not a 500.
    dup = "register_number,full_name,email\nD1,A,d@example.com\nD2,B,D@example.com\n"
    r = await client.post(url, json={"csv_text": dup, "commit": False}, headers=h)
    assert r.json()["error_rows"] == 1

    # Rows beyond MAX_ROWS are refused.
    many = "register_number,full_name,email\n" + "".join(
        f"M{i},Student {i},\n" for i in range(roster_service.MAX_ROWS + 1))
    r = await client.post(url, json={"csv_text": many, "commit": False}, headers=h)
    assert r.status_code == 200
    assert f"up to {roster_service.MAX_ROWS} rows" in str(r.json()["errors"])

    # A good file commits, and every new account shares one unusable hash.
    good = "register_number,full_name,email\nG1,Good One,g1@example.com\nG2,Good Two,\n"
    r = await client.post(url, json={"csv_text": good, "commit": True}, headers=h)
    assert r.json()["status"] == "committed", r.text
    async with sessionmaker() as s:
        hashes = (await s.scalars(select(User.hashed_password).where(
            User.full_name.in_(["Good One", "Good Two"])))).all()
        assert len(hashes) == 2 and len(set(hashes)) == 1


async def test_roster_csv_text_has_a_size_limit(client, factory):
    inst = await factory.institution("RVS")
    await factory.user(email="rvs_admin@example.com", role=RoleName.institution_admin, institution=inst)
    h = await _login(client, "rvs_admin@example.com")
    r = await client.post(f"/institutions/{inst.id}/roster/import", headers=h,
                          json={"csv_text": "x" * 2_000_001, "commit": False})
    assert r.status_code == 422


# --- HIGH: argon2 off the event loop ----------------------------------------
async def test_async_password_helpers():
    from app.security import hash_password_async, verify_password_async, verify_password_dummy

    h = await hash_password_async("Secret123!")
    assert await verify_password_async("Secret123!", h) is True
    assert await verify_password_async("wrong", h) is False
    await verify_password_dummy("anything")  # no error, no result


async def test_unknown_and_wrong_password_logins_look_the_same(client, factory):
    inst = await factory.institution("RVL")
    await factory.user(email="rvl_user@example.com", role=RoleName.teacher, institution=inst)
    r1 = await client.post("/auth/login", json={"email": "nobody@example.com", "password": "x"})
    r2 = await client.post("/auth/login", json={"email": "rvl_user@example.com", "password": "x"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json()


# --- HIGH: client-supplied ids must belong to the same college --------------
async def test_other_colleges_ids_are_refused(client, factory, sessionmaker):
    a, _, course_b, term_b = await _two_colleges(factory, sessionmaker)
    h = await _login(client, "rva_admin@example.com")
    base = f"/institutions/{a.id}"

    exam = {"title": "Probe", "course_id": course_b, "duration_minutes": 30,
            "distribution": [{"type": "single_mcq", "count": 1}]}
    r = await client.post(f"{base}/exams", json=exam, headers=h)
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "Choose a course of this college"
    r = await client.post(f"{base}/exams", json={**exam, "course_id": None, "term_id": term_b}, headers=h)
    assert r.status_code == 422, r.text

    q = {"type": "true_false", "text": "Probe?", "term_id": term_b,
         "options": [{"text": "True", "is_correct": True}, {"text": "False", "is_correct": False}]}
    r = await client.post(f"{base}/questions", json=q, headers=h)
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "Choose a term of this college"

    r = await client.post(f"{base}/topics", json={"name": "T", "course_id": course_b}, headers=h)
    assert r.status_code == 422, r.text


# === Medium findings =========================================================

# Faculty may open only exams they could list.
async def test_faculty_cannot_open_an_exam_they_do_not_teach(client, factory):
    from tests.test_offerings import _college, _headers

    c = await _college(client, factory, "RVE")
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])).json()
    exam = await client.post(f"{c['base']}/exams", headers=c["h"], json={
        "title": "CIA-1", "course_offering_id": off["id"], "exam_type": "CIA-1", "weightage": 20,
        "duration_minutes": 30, "distribution": [{"type": "single_mcq", "count": 1}]})
    eid = exam.json()["id"]
    rao, iyer = await _headers(client, "rao@RVE.edu"), await _headers(client, "iyer@RVE.edu")
    for path in ("", "/preview", "/coverage"):
        assert (await client.get(f"{c['base']}/exams/{eid}{path}", headers=iyer)).status_code == 404
        assert (await client.get(f"{c['base']}/exams/{eid}{path}", headers=rao)).status_code == 200
        assert (await client.get(f"{c['base']}/exams/{eid}{path}", headers=c["h"])).status_code == 200


def test_exam_report_csv_guards_formulas():
    from app.services.scoring_service import report_to_csv

    out = report_to_csv({"rows": [{
        "student_name": "=HYPERLINK(\"http://x\")", "register_number": "+1", "attempt_no": 1,
        "status": "submitted", "awarded_marks": 5, "total_marks": 10, "student_user_id": 7}]})
    line = out.splitlines()[1]
    assert line.startswith("\"'=HYPERLINK") and ",'+1," in line


async def test_duplicate_email_self_registration_is_409(client, factory):
    inst = await factory.institution("RVM")
    await factory.user(email="exists@example.com", role=RoleName.teacher, institution=inst)
    r = await client.post("/students/self-register", json={
        "institution_code": "RVM", "register_number": "S-9", "full_name": "New",
        "email": "EXISTS@example.com", "password": "Password123!"})
    assert r.status_code == 409, r.text


async def test_public_writes_and_logins_are_rate_limited(client, factory, monkeypatch):
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "public_write_max_per_hour", 2)
    monkeypatch.setattr(s, "reset_email_max_per_hour", 1)
    monkeypatch.setattr(s, "login_ip_max_per_minute", 3)
    await factory.institution("RVP")
    body = {"institution_code": "RVP", "full_name": "X", "password": "Password123!"}
    codes = [(await client.post("/students/self-register", json={**body, "register_number": f"P{i}"})).status_code
             for i in range(3)]
    assert codes == [201, 201, 429]

    r1 = await client.post("/auth/password/reset-request", json={"email": "a@example.com"})
    r2 = await client.post("/auth/password/reset-request", json={"email": "a@example.com"})
    assert (r1.status_code, r2.status_code) == (202, 429)

    codes = [(await client.post("/auth/login", json={"email": f"u{i}@example.com", "password": "x"})).status_code
             for i in range(4)]
    assert codes == [401, 401, 401, 429]


def test_jwt_secret_rules_outside_development():
    from app.config import Settings

    for bad in ("REPLACE_WITH_STRONG_RANDOM_SECRET", "short-but-not-default"):
        with pytest.raises(RuntimeError):
            Settings(environment="staging", jwt_secret=bad).validate_production_secrets()
    Settings(environment="staging", jwt_secret="y" * 32).validate_production_secrets()
