"""US-54: seed a synthetic college for the load test.

Run from backend/ against an EMPTY performance database (never production):

    DATABASE_URL=postgresql+asyncpg://.../masterminds_perf \\
        python -m scripts.seed_loadtest --students 1000 --questions 40

Creates a college (code LOADTEST by default) with N students (roll numbers
LT00001...), one course offering they are all registered in, a 40-question
approved single-answer pool, a College Admin for the staff-report scenario and
an exam that is live now. Every name is synthetic ("Load Student 0001"); no real
personal data. Students share one generated password (one argon2 hash, so a
1,000-student seed takes seconds). The password and ids are written to
loadtest/out/seed.json (git-ignored, mode 600) for the locustfile and the
verification step; the password is never printed.

Safety: refuses unless the database name contains "perf" or "load" (override
with --allow-any-db), refuses when ENVIRONMENT=production, and refuses a college
code that already exists (use a new --code or a fresh database).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.db import SessionLocal
from app.models import (
    Course,
    CourseOffering,
    CourseRegistration,
    Institution,
    InstitutionMembership,
    InstitutionStatus,
    OfferingFaculty,
    Question,
    QuestionOption,
    QuestionStatus,
    QuestionVersion,
    Role,
    RoleName,
    User,
    UserRole,
    UserStatus,
)
from app.schemas import CurrentUser
from app.schemas_exams import DistributionRule, ExamCreate, ScheduleIn
from app.security import hash_password
from app.services import exam_service

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "loadtest" / "out" / "seed.json"


def _check_target(allow_any_db: bool) -> str:
    settings = get_settings()
    if settings.environment.lower() == "production":
        raise SystemExit("Refusing to seed load-test data with ENVIRONMENT=production.")
    db_name = make_url(settings.database_url).database or ""
    if not allow_any_db and not any(word in db_name.lower() for word in ("perf", "load")):
        raise SystemExit(
            f"Refusing to seed database '{db_name}': its name must contain 'perf' or 'load' "
            "(or pass --allow-any-db for a throwaway database)."
        )
    return db_name


async def _role_ids(session) -> dict[str, int]:
    rows = await session.execute(select(Role.name, Role.id))
    return {name: rid for name, rid in rows.all()}


async def seed(args: argparse.Namespace) -> dict:
    code = args.code.strip().upper()
    password = args.password or secrets.token_urlsafe(18)
    shared_hash = hash_password(password)
    now = datetime.now(timezone.utc).replace(microsecond=0)

    async with SessionLocal() as session:
        if await session.scalar(select(Institution.id).where(Institution.code == code)):
            raise SystemExit(f"College code {code} already exists. Use another --code or a fresh database.")
        roles = await _role_ids(session)

        inst = Institution(
            name=f"Load Test College {code}", code=code, status=InstitutionStatus.active.value,
            institution_type="college", time_zone="Asia/Kolkata",
        )
        session.add(inst)
        await session.flush()

        admin = User(
            email=f"loadtest-admin-{code.lower()}@example.com", full_name="Load Test Admin",
            hashed_password=shared_hash, status=UserStatus.active.value,
        )
        session.add(admin)
        await session.flush()
        session.add(InstitutionMembership(user_id=admin.id, institution_id=inst.id, status=UserStatus.active.value))
        session.add(UserRole(user_id=admin.id, role_id=roles[RoleName.institution_admin.value], institution_id=inst.id))

        course = Course(institution_id=inst.id, code="LT101", name="Load Testing Fundamentals")
        session.add(course)
        await session.flush()
        offering = CourseOffering(
            institution_id=inst.id, course_id=course.id, name="LT101 Load test", registration_mode="selected",
        )
        session.add(offering)
        await session.flush()
        session.add(OfferingFaculty(institution_id=inst.id, offering_id=offering.id, user_id=admin.id))

        # Students in batches so a large seed stays light on memory.
        width = max(5, len(str(args.students)))
        student_ids: list[int] = []
        for start in range(1, args.students + 1, 500):
            batch = [
                User(email=None, full_name=f"Load Student {i:0{width}d}", hashed_password=shared_hash,
                     status=UserStatus.active.value)
                for i in range(start, min(args.students, start + 499) + 1)
            ]
            session.add_all(batch)
            await session.flush()
            for offset, user in enumerate(batch):
                roll = f"LT{start + offset:0{width}d}"
                session.add(InstitutionMembership(user_id=user.id, institution_id=inst.id, register_number=roll,
                                                  status=UserStatus.active.value))
                session.add(UserRole(user_id=user.id, role_id=roles[RoleName.student.value], institution_id=inst.id))
                session.add(CourseRegistration(institution_id=inst.id, offering_id=offering.id,
                                               student_user_id=user.id, status="active"))
                student_ids.append(user.id)
            await session.flush()

        for i in range(1, args.questions + 1):
            q = Question(institution_id=inst.id, is_global=False, created_by_user_id=admin.id)
            session.add(q)
            await session.flush()
            v = QuestionVersion(
                question_id=q.id, version_no=1, type="single_mcq", difficulty="medium", marks=1,
                text=f"Load test question {i}: which option is the correct one?", course_id=course.id,
                status=QuestionStatus.approved.value, created_by_user_id=admin.id,
            )
            session.add(v)
            await session.flush()
            session.add_all([
                QuestionOption(question_version_id=v.id, text=f"Option {k + 1}", is_correct=(k == i % 4), order_index=k)
                for k in range(4)
            ])
        await session.flush()

        actor = CurrentUser(id=admin.id, email=admin.email, full_name=admin.full_name, is_super_admin=True,
                            roles=[], institution_ids=[inst.id])
        exam = await exam_service.create_exam(session, inst.id, actor, ExamCreate(
            title=f"Load test exam {now:%Y-%m-%d %H:%M}", course_offering_id=offering.id, exam_type="Quiz",
            weightage=10, duration_minutes=args.minutes, attempt_limit=1, randomize=True,
            distribution=[DistributionRule(type="single_mcq", count=args.questions)],
        ))
        await session.flush()
        await exam_service.submit_for_approval(session, inst.id, exam.id, actor)
        await exam_service.approve(session, inst.id, exam.id, actor)
        await exam_service.schedule(session, inst.id, exam.id, actor, ScheduleIn(
            start_at=now - timedelta(minutes=1), end_at=now + timedelta(hours=args.hours),
        ))
        exam_service.sync_time_status(exam)  # scheduled -> live (start is in the past)
        await session.commit()

        out = {
            "created_at": now.isoformat(),
            "college_code": code,
            "institution_id": inst.id,
            "exam_id": exam.id,
            "exam_status": exam.status,
            "offering_id": offering.id,
            "students": args.students,
            "roll_prefix": "LT",
            "roll_width": width,
            "questions": args.questions,
            "admin_email": admin.email,
            "password": password,
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed a synthetic college for the load test (US-54).")
    parser.add_argument("--students", type=int, default=1000)
    parser.add_argument("--questions", type=int, default=40)
    parser.add_argument("--minutes", type=int, default=30, help="exam duration per attempt")
    parser.add_argument("--hours", type=int, default=3, help="how long the exam window stays open")
    parser.add_argument("--code", default="LOADTEST")
    parser.add_argument("--password", default=None, help="default: a random password written to the out file")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--allow-any-db", action="store_true")
    args = parser.parse_args()
    if not (1 <= args.students <= 100_000) or not (1 <= args.questions <= 200):
        raise SystemExit("Use 1..100000 students and 1..200 questions.")
    db_name = _check_target(args.allow_any_db)
    result = asyncio.run(seed(args))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    print(
        f"Seeded {result['college_code']} in '{db_name}': {result['students']} students, "
        f"{result['questions']} questions, exam {result['exam_id']} ({result['exam_status']}). "
        f"Details (incl. the password) in {args.out}."
    )


if __name__ == "__main__":
    main()
