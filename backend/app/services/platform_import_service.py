"""US-45: Super Admin bulk-imports students or staff into a chosen college.

Students reuse `cohort_service.import_students` (create or update by roll
number). Staff rows are matched on email: a staff member already in this
college is updated (name, department, roles added), a new email creates an
account with a set-password token. Both are preview-first and re-runnable:
running the same file again updates instead of duplicating. One audit entry
per committed import holds the counts only, never names, emails or tokens.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Department,
    Institution,
    InstitutionMembership,
    PasswordResetToken,
    Role,
    RoleName,
    UserRole,
    UserStatus,
)
from app.security import generate_opaque_token, hash_password, hash_token
from app.services import cohort_service, provisioning
from app.services.auth_service import AuthError, record_audit
from app.services.platform_user_service import SET_PASSWORD_TTL

MAX_STAFF_ROWS = 2000
STAFF_ALIASES = {
    "full_name": "full_name", "name": "full_name", "email": "email", "role": "role", "roles": "role",
    "department": "department", "department_code": "department", "dept": "department",
}
STAFF_REQUIRED = ("full_name", "email", "role")
ROLE_WORDS = {
    "faculty": RoleName.teacher.value, "teacher": RoleName.teacher.value,
    "college_admin": RoleName.institution_admin.value, "college admin": RoleName.institution_admin.value,
    "admin": RoleName.institution_admin.value, "institution_admin": RoleName.institution_admin.value,
}


async def _institution(session: AsyncSession, institution_id: int) -> Institution:
    inst = await session.get(Institution, institution_id)
    if inst is None:
        raise AuthError("College not found", 404)
    return inst


def _parse_roles(text: str) -> list[str] | None:
    roles: list[str] = []
    for part in text.replace("|", ";").replace(",", ";").split(";"):
        word = " ".join(part.strip().lower().replace("-", " ").split())
        if not word:
            continue
        role = ROLE_WORDS.get(word) or ROLE_WORDS.get(word.replace(" ", "_"))
        if role is None:
            return None
        if role not in roles:
            roles.append(role)
    return roles or None


async def _roles_in(session, user_id: int, institution_id: int) -> set[str]:
    rows = await session.scalars(
        select(Role.name).join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id, UserRole.institution_id == institution_id)
    )
    return set(rows.all())


async def import_staff(
    session: AsyncSession, *, institution_id: int, actor_id: int, csv_text: str, commit: bool
) -> tuple[dict, list[tuple[str, str]]]:
    """Returns the report and, on commit, (email, raw token) for each new account."""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    columns: dict[str, str] = {}
    for h in reader.fieldnames or []:
        key = STAFF_ALIASES.get((h or "").strip().lower().replace(" ", "_"))
        if key and key not in columns.values():
            columns[h] = key
    missing = [c for c in STAFF_REQUIRED if c not in columns.values()]
    if missing:
        return _report(commit, 0, 0, 0, [{"row": 0, "message": "Missing columns: " + ", ".join(missing)}]), []

    departments: dict[str, Department] = {}
    for d in (await session.scalars(select(Department).where(Department.institution_id == institution_id))).all():
        departments[d.name.strip().upper()] = d
        if d.code:
            departments.setdefault(d.code.strip().upper(), d)

    errors: list[dict] = []
    valid: list[dict] = []
    seen: set[str] = set()
    total = 0
    for idx, raw in enumerate(reader, start=1):
        row = {columns[k]: (v or "").strip() for k, v in raw.items() if k in columns}
        if not any(row.values()):
            continue
        total += 1
        if total > MAX_STAFF_ROWS:
            errors.append({"row": idx, "message": f"Only {MAX_STAFF_ROWS} rows are allowed per file"})
            break
        name = " ".join(row.get("full_name", "").split())
        email = row.get("email", "").lower()
        empty = [c for c in STAFF_REQUIRED if not row.get(c)]
        if empty:
            errors.append({"row": idx, "message": "Missing " + ", ".join(empty)})
            continue
        if len(name) > 255:
            errors.append({"row": idx, "message": "Name is too long"})
            continue
        if not cohort_service._valid_email(email):
            errors.append({"row": idx, "message": f"Invalid email: {email}"})
            continue
        if email in seen:
            errors.append({"row": idx, "message": f"Email {email} appears more than once in the file"})
            continue
        roles = _parse_roles(row["role"])
        if roles is None:
            errors.append({"row": idx, "message": f"Unknown role: {row['role']} (use Faculty or College Admin)"})
            continue
        dept = None
        if row.get("department"):
            dept = departments.get(row["department"].upper())
            if dept is None:
                errors.append({"row": idx, "message": f"Department {row['department']} not found in this college"})
                continue
        user = await provisioning.get_user_by_email(session, email)
        membership = None
        if user is not None:
            if user.is_super_admin:
                errors.append({"row": idx, "message": f"Email {email} belongs to a platform account"})
                continue
            membership = await session.scalar(select(InstitutionMembership).where(
                InstitutionMembership.user_id == user.id, InstitutionMembership.institution_id == institution_id))
            if membership is None:
                errors.append({"row": idx, "message": f"Email {email} belongs to an account outside this college"})
                continue
            if RoleName.student.value in await _roles_in(session, user.id, institution_id):
                errors.append({"row": idx, "message": f"Email {email} belongs to a student of this college"})
                continue
        seen.add(email)
        valid.append({"name": name, "email": email, "roles": roles, "dept": dept, "user": user,
                      "membership": membership})

    created = sum(1 for v in valid if v["user"] is None)
    updated = len(valid) - created
    new_accounts: list[tuple[str, str]] = []
    if commit:
        expires_at = datetime.now(timezone.utc) + SET_PASSWORD_TTL
        # One hash of a discarded secret for all new rows (see provisioning.create_user).
        unusable_hash = hash_password(generate_opaque_token()) if created else None
        for v in valid:
            user, membership = v["user"], v["membership"]
            if user is None:
                user = await provisioning.create_user(
                    session, email=v["email"], full_name=v["name"],
                    password=generate_opaque_token(), status=UserStatus.active.value,
                    password_hash=unusable_hash,
                )
                membership = await provisioning.ensure_membership(
                    session, user.id, institution_id, status=UserStatus.active.value)
                raw = generate_opaque_token()
                session.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(raw), expires_at=expires_at))
                new_accounts.append((v["email"], raw))
            else:
                user.full_name = v["name"]
            for role in v["roles"]:
                await provisioning.grant_role(session, user.id, RoleName(role), institution_id)
            if v["dept"] is not None:
                membership.department_id = v["dept"].id
        await session.flush()
        if valid:
            await record_audit(
                session, "staff.imported", actor_user_id=actor_id, institution_id=institution_id,
                detail={"created": created, "updated": updated, "errors": len(errors), "by_platform": True},
            )
    return _report(commit and bool(valid), total, created, updated, errors, len(valid)), new_accounts


def _report(committed: bool, total: int, created: int, updated: int, errors: list[dict],
            valid: int = 0) -> dict:
    return {"committed": committed, "total_rows": total, "valid_rows": valid, "error_rows": len(errors),
            "created": created, "updated": updated, "errors": errors}


async def import_students(
    session: AsyncSession, *, institution_id: int, actor_id: int, csv_text: str, commit: bool
) -> dict:
    out = await cohort_service.import_students(
        session, institution_id=institution_id, actor_id=actor_id, csv_text=csv_text, commit=commit)
    return {k: out[k] for k in ("committed", "total_rows", "valid_rows", "error_rows", "created",
                                "updated", "errors")}


async def run_import(
    session: AsyncSession, *, institution_id: int, actor_id: int, kind: str, csv_text: str, commit: bool
) -> tuple[Institution, dict, list[tuple[str, str]]]:
    inst = await _institution(session, institution_id)
    if kind == "students":
        return inst, await import_students(session, institution_id=institution_id, actor_id=actor_id,
                                           csv_text=csv_text, commit=commit), []
    report, new_accounts = await import_staff(session, institution_id=institution_id, actor_id=actor_id,
                                              csv_text=csv_text, commit=commit)
    return inst, report, new_accounts
