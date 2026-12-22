"""Client-supplied foreign keys must point at rows of the same college.

Without this a college could link its exam or question to another college's
course, term or topic, show that college's names to its own students, and
block the other college from deleting the row.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Course, GradeLevel, LearningObjective, SyllabusTopic, Term
from app.services.auth_service import AuthError

_LABELS = {
    Course: "course",
    GradeLevel: "year of study",
    Term: "term",
    SyllabusTopic: "topic",
    LearningObjective: "learning objective",
}


async def check_same_college(
    session: AsyncSession, institution_id: int, refs: list[tuple[type, int | None]]
) -> None:
    for model, ref_id in refs:
        if ref_id is None:
            continue
        row = await session.get(model, ref_id)
        if row is None or row.institution_id != institution_id:
            raise AuthError(f"Choose a {_LABELS[model]} of this college", 422)


def question_refs(data) -> list[tuple[type, int | None]]:
    return [
        (Course, data.course_id),
        (SyllabusTopic, data.topic_id),
        (LearningObjective, data.objective_id),
        (GradeLevel, data.grade_level_id),
        (Term, data.term_id),
    ]
