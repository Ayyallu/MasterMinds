"""US-27: common passwords are refused wherever a new one is set."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.models import RoleName
from app.passwords import NEW_PASSWORD_MIN, TOO_COMMON, _common, is_common
from app.schemas import LoginRequest, PasswordChangeRequest, PasswordResetConfirm
from app.schemas_academic import InvitationAccept, RegistrationApprove, StudentSelfRegister
from app.schemas_institution import InstitutionCreate
from app.schemas_platform_users import PasswordResetIn


def test_list_and_spelling():
    assert len(_common()) > 40_000 and all(len(p) >= NEW_PASSWORD_MIN for p in _common())
    assert is_common("password123") and is_common("PassWord123") and is_common(" password123 ")
    assert not is_common("quiet-river-42")


@pytest.mark.parametrize("model, field, rest", [
    (PasswordChangeRequest, "new_password", {"current_password": "x"}),
    (PasswordResetConfirm, "new_password", {"token": "t"}),
    (PasswordResetIn, "new_password", {"reason": "Lost phone"}),
    (InvitationAccept, "password", {"token": "t", "full_name": "A B"}),
    (StudentSelfRegister, "password", {"institution_code": "C", "register_number": "1", "full_name": "A B"}),
    (RegistrationApprove, "admin_password", {"admin_email": "a@example.com", "admin_full_name": "A B"}),
    (InstitutionCreate, "admin_password", {
        "code": "ABC", "name": "ABC College", "admin_email": "a@example.com", "admin_full_name": "A B"}),
])
def test_every_new_password_field(model, field, rest):
    with pytest.raises(ValidationError) as refused:
        model(**{field: "password123"}, **rest)
    assert TOO_COMMON in str(refused.value)
    try:
        model(**{field: "quiet-river-42"}, **rest)
    except ValidationError as exc:  # other fields of the big form are missing here
        assert field not in {e["loc"][0] for e in exc.errors()}


async def test_refused_and_nothing_saved(client, factory):
    inst = await factory.institution("CP")
    await factory.user(email="cp@example.com", role=RoleName.teacher, institution=inst)
    login = {"email": "cp@example.com", "password": "Password123!"}
    token = (await client.post("/auth/login", json=login)).json()["access_token"]
    head = {"Authorization": f"Bearer {token}"}
    r = await client.post("/auth/password/change", headers=head,
                          json={"current_password": "Password123!", "new_password": "password123"})
    assert r.status_code == 422 and TOO_COMMON in r.json()["detail"][0]["msg"]
    assert (await client.post("/auth/login", json=login)).status_code == 200
    r = await client.post("/auth/password/change", headers=head,
                          json={"current_password": "Password123!", "new_password": "quiet-river-42"})
    assert r.status_code == 204
    assert (await client.post("/auth/login", json={**login, "password": "quiet-river-42"})).status_code == 200


def test_a_common_password_set_before_still_signs_in():
    assert LoginRequest(email="a@example.com", password="password123")
