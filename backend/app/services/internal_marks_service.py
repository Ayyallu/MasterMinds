"""US-35: internal assessment marks per course offering from weighted exams.

For each counted exam a student's contribution is
    awarded / exam total x weightage   (rounded half-up to 2 decimals)
and the internal total is the sum of contributions, out of the sum of the
counted exams' weightages. Counted exams belong to the offering, have an exam
type and a weightage above 0, and have been held (closed, results pending,
published or archived). A student with no submitted attempt is "Absent"
(0, sheet marked incomplete); a submitted attempt not scored yet is "Not
scored" (0, incomplete). With several attempts the best scored one counts.
"""
from __future__ import annotations

import csv
import io
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AttemptScore,
    AttemptStatus,
    Course,
    CourseOffering,
    CourseRegistration,
    Exam,
    ExamAttempt,
    ExamStatus,
    InstitutionMembership,
    RoleName,
    User,
)
from app.schemas import CurrentUser
from app.schemas_exams import PRACTICE
from app.services.audit_service import _cell
from app.services.auth_service import AuthError
from app.services.exam_audience import faculty_teaches

HELD = {ExamStatus.closed.value, ExamStatus.results_pending.value,
        ExamStatus.published.value, ExamStatus.archived.value}
DONE = {AttemptStatus.submitted.value, AttemptStatus.expired.value}
CENT = Decimal("0.01")


def _q(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


async def _offering_for(
    session: AsyncSession, institution_id: int, offering_id: int, current: CurrentUser
) -> tuple[CourseOffering, Course]:
    off = await session.get(CourseOffering, offering_id)
    if off is None or off.institution_id != institution_id:
        raise AuthError("Course offering not found", 404)
    course = await session.get(Course, off.course_id)
    if current.is_super_admin or RoleName.institution_admin.value in current.roles:
        return off, course
    if await faculty_teaches(session, institution_id, current.id, off.id, None):
        return off, course
    if course is not None and course.department_id in set(current.hod_department_ids):
        return off, course
    # Same answer as an unknown offering, so faculty cannot probe other courses.
    raise AuthError("Course offering not found", 404)


async def internal_marks(
    session: AsyncSession, institution_id: int, offering_id: int, current: CurrentUser
) -> dict:
    off, course = await _offering_for(session, institution_id, offering_id, current)
    exams = (await session.scalars(
        select(Exam).where(Exam.institution_id == institution_id, Exam.course_offering_id == off.id,
                           Exam.status != ExamStatus.cancelled.value)
        .order_by(Exam.start_at.is_(None), Exam.start_at, Exam.id)
    )).all()
    counted: list[Exam] = []
    not_counted: list[dict] = []
    for e in exams:
        out_of = int((e.frozen_snapshot or {}).get("total_marks") or 0)
        weight = Decimal(str(e.weightage)) if e.weightage is not None else Decimal(0)
        if e.exam_type == PRACTICE:
            reason = "Practice tests never count"
        elif not e.exam_type or weight <= 0:
            reason = "No exam type or weightage"
        elif e.status not in HELD:
            reason = "Not held yet"
        elif out_of <= 0:
            reason = "No marks to count"
        else:
            counted.append(e)
            continue
        not_counted.append({"exam_id": e.id, "title": e.title, "exam_type": e.exam_type,
                            "status": e.status, "reason": reason})

    students = (await session.execute(
        select(User.id, User.full_name, InstitutionMembership.register_number)
        .join(CourseRegistration, CourseRegistration.student_user_id == User.id)
        .outerjoin(InstitutionMembership, (InstitutionMembership.user_id == User.id)
                   & (InstitutionMembership.institution_id == institution_id))
        .where(CourseRegistration.offering_id == off.id, CourseRegistration.status == "active")
        .order_by(InstitutionMembership.register_number, User.full_name)
    )).all()

    exam_ids = [e.id for e in counted]
    attempts: dict[tuple[int, int], list[ExamAttempt]] = {}
    scores: dict[int, AttemptScore] = {}
    if exam_ids:
        for a in (await session.scalars(select(ExamAttempt).where(ExamAttempt.exam_id.in_(exam_ids)))).all():
            attempts.setdefault((a.exam_id, a.student_user_id), []).append(a)
        for s in (await session.scalars(select(AttemptScore).where(AttemptScore.exam_id.in_(exam_ids)))).all():
            scores[s.attempt_id] = s

    columns = [{
        "exam_id": e.id, "title": e.title, "exam_type": e.exam_type,
        "weightage": str(_q(Decimal(str(e.weightage)))),
        "out_of": int(e.frozen_snapshot["total_marks"]), "status": e.status,
    } for e in counted]
    maximum = sum((Decimal(c["weightage"]) for c in columns), Decimal(0))

    rows = []
    for uid, name, roll in students:
        cells = []
        total = Decimal(0)
        complete = True
        for e, col in zip(counted, columns):
            done = [a for a in attempts.get((e.id, uid), []) if a.status in DONE]
            scored = [scores[a.id] for a in done if a.id in scores]
            if scored:
                best = max(s.awarded_marks for s in scored)
                weighted = _q(Decimal(best) / Decimal(col["out_of"]) * Decimal(col["weightage"]))
                cells.append({"exam_id": e.id, "state": "scored", "marks": best, "weighted": str(weighted)})
                total += weighted
            else:
                complete = False
                cells.append({"exam_id": e.id, "state": "not_scored" if done else "absent",
                              "marks": None, "weighted": "0.00"})
        rows.append({"student_user_id": uid, "roll_number": roll, "full_name": name, "exams": cells,
                     "internal_total": str(_q(total)), "complete": complete})

    return {
        "offering_id": off.id, "offering_name": off.name,
        "course_code": course.code if course else None, "course_name": course.name if course else None,
        "internal_max": str(_q(maximum)), "exams": columns, "not_counted": not_counted, "rows": rows,
    }


STATE_LABEL = {"absent": "Absent", "not_scored": "Not scored"}


def to_csv(sheet: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    header = ["roll_number", "full_name"]
    for c in sheet["exams"]:
        label = f"{c['exam_type']} {c['title']}"
        header += [f"{label} (out of {c['out_of']})", f"{label} weighted (out of {c['weightage']})"]
    header += [f"internal_total (out of {sheet['internal_max']})", "complete"]
    w.writerow([_cell(h) for h in header])
    for r in sheet["rows"]:
        line = [_cell(r["roll_number"] or ""), _cell(r["full_name"])]
        for cell in r["exams"]:
            line += [cell["marks"] if cell["state"] == "scored" else STATE_LABEL[cell["state"]], cell["weighted"]]
        line += [r["internal_total"], "yes" if r["complete"] else "no"]
        w.writerow(line)
    return buf.getvalue()
