"""Item analysis and CO attainment for one exam (gap #4, 2026-12-22).

Built only from stored data: each student's best scored attempt
(`attempt_scores.breakdown` per question), their selected options
(`attempt_answers`) and the pinned question versions with their CO and
Bloom's tags. Nothing is written. Staff only: option rows say which option is
correct, so this must never be served to students.

Measures (classical test theory):
- facility = share of students who got the question right (0..1);
- discrimination = facility in the top 27% minus the bottom 27% by total
  score, or the thirds in a class of fewer than MIN_FOR_LOW (at least
  MIN_FOR_DISCRIMINATION students);
- CO / Bloom's attainment = per student, marks earned on that CO's questions
  over the marks available; `attainment_percent` is the share of students at or
  above the target percent (default 60).
"""
from __future__ import annotations

import csv
import io
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    DESCRIPTIVE_TYPES,
    AttemptAnswer,
    AttemptScore,
    Exam,
    ExamQuestion,
    ExamStatus,
    QuestionOption,
    QuestionVersion,
)
from app.services.auth_service import AuthError
from app.services.question_service import topics_from_key
from app.services.outcome_service import BLOOM_LABELS, BLOOM_ORDER, _code_key, codes_for, list_outcomes

HELD = {ExamStatus.closed.value, ExamStatus.results_pending.value,
        ExamStatus.published.value, ExamStatus.archived.value}
GROUP_SHARE = 0.27
MIN_FOR_DISCRIMINATION = 5  # US-10
# Below this the groups have only two or three students: a question where the
# weaker ones did better is still marked, "low" would say too much.
MIN_FOR_LOW = 10
TOO_HARD, TOO_EASY, LOW_DISCRIMINATION = 0.30, 0.90, 0.20
NOT_HELD = "Item analysis is available once the exam has closed"


def _r(value: float, places: str = "0.01") -> float:
    return float(Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP))


def _flags(facility: float | None, discrimination: float | None, *, students: int) -> list[str]:
    flags = []
    if facility is not None:
        if facility < TOO_HARD:
            flags.append("too_hard")
        elif facility > TOO_EASY:
            flags.append("too_easy")
    if discrimination is not None:
        if discrimination < 0:
            flags.append("negative_discrimination")
        elif discrimination < LOW_DISCRIMINATION and students >= MIN_FOR_LOW:
            flags.append("low_discrimination")
    return flags


async def _best_scores(session: AsyncSession, exam_id: int) -> list[AttemptScore]:
    """One score per student: the highest awarded, the latest attempt on a tie."""
    rows = (await session.execute(
        select(AttemptScore).where(AttemptScore.exam_id == exam_id).order_by(AttemptScore.attempt_id)
    )).scalars().all()
    best: dict[int, AttemptScore] = {}
    for s in rows:
        cur = best.get(s.student_user_id)
        if cur is None or s.awarded_marks >= cur.awarded_marks:
            best[s.student_user_id] = s
    return list(best.values())


async def exam_analysis(session: AsyncSession, institution_id: int, exam: Exam, target: int = 60) -> dict:
    if exam.institution_id != institution_id:
        raise AuthError("Exam not found", 404)
    if exam.status not in HELD:
        raise AuthError(NOT_HELD, 409)

    pinned = (await session.execute(
        select(ExamQuestion.question_version_id, QuestionVersion)
        .join(QuestionVersion, QuestionVersion.id == ExamQuestion.question_version_id)
        .where(ExamQuestion.exam_id == exam.id)
        .order_by(ExamQuestion.order_index, ExamQuestion.id)
    )).all()
    versions = {vid: v for vid, v in pinned}
    order = [vid for vid, _ in pinned]

    scores = await _best_scores(session, exam.id)
    n = len(scores)
    lines: dict[int, dict[int, dict]] = {}  # student -> version -> breakdown line
    for s in scores:
        lines[s.student_user_id] = {b["version_id"]: b for b in (s.breakdown or [])}

    # Upper / lower groups by total awarded marks (ties broken by student id for stability).
    ranked = sorted(scores, key=lambda s: (-s.awarded_marks, s.student_user_id))
    group = round(n * (GROUP_SHARE if n >= MIN_FOR_LOW else 1 / 3)) if n >= MIN_FOR_DISCRIMINATION else 0
    upper = {s.student_user_id for s in ranked[:group]}
    lower = {s.student_user_id for s in ranked[-group:]} if group else set()

    # Selected options of the analysed attempts.
    attempt_ids = [s.attempt_id for s in scores]
    chosen: dict[tuple[int, int], set[int]] = {}
    if attempt_ids:
        by_attempt = {s.attempt_id: s.student_user_id for s in scores}
        for a in (await session.execute(
            select(AttemptAnswer).where(AttemptAnswer.attempt_id.in_(attempt_ids))
        )).scalars().all():
            ids = (a.answer or {}).get("selected_option_ids") or []
            chosen[(by_attempt[a.attempt_id], a.question_version_id)] = {int(i) for i in ids}
    options: dict[int, list[QuestionOption]] = {}
    if order:
        for o in (await session.execute(
            select(QuestionOption).where(QuestionOption.question_version_id.in_(order)).order_by(QuestionOption.id)
        )).scalars().all():
            options.setdefault(o.question_version_id, []).append(o)

    codes = await codes_for(session, [v.co_id for v in versions.values()])
    items = []
    for no, vid in enumerate(order, start=1):
        v = versions[vid]
        if v.type in DESCRIPTIVE_TYPES:
            continue  # US-11: marked by hand; their marks still count for attainment
        seen = [(sid, ln[vid]) for sid, ln in lines.items() if vid in ln]
        k = len(seen)
        correct = sum(1 for _, b in seen if b.get("correct"))
        answered = sum(1 for _, b in seen if b.get("answered"))
        facility = correct / k if k else None
        disc = None
        if group:
            up = sum(1 for sid, b in seen if sid in upper and b.get("correct"))
            lo = sum(1 for sid, b in seen if sid in lower and b.get("correct"))
            disc = (up - lo) / group
        opts = []
        for o in options.get(vid, []):
            picked = sum(1 for sid, _ in seen if o.id in chosen.get((sid, vid), set()))
            opts.append({"option_id": o.id, "text": o.text, "is_correct": bool(o.is_correct),
                         "chosen": picked, "percent": _r(picked * 100 / k, "0.1") if k else 0.0})
        flags = _flags(facility, disc, students=n)
        if v.type != "numerical" and k >= MIN_FOR_LOW and any(
            not o["is_correct"] and o["chosen"] == 0 for o in opts
        ):
            flags.append("unused_distractor")
        co = codes.get(v.co_id) if v.co_id else None
        items.append({
            "no": no, "version_id": vid, "question_id": v.question_id, "type": v.type, "text": v.text,
            "marks": v.marks, "co_id": v.co_id, "co_code": co.code if co else None,
            "bloom_level": v.bloom_level, "students": k, "answered": answered, "correct": correct,
            "omitted": k - answered,
            "facility": _r(facility) if facility is not None else None,
            "discrimination": _r(disc) if disc is not None else None,
            "flags": flags, "options": opts,
        })

    # Attainment per CO, per Bloom's level and per topic.
    def attainment(keys_of) -> dict:
        groups: dict = {}
        for vid in order:
            for key in keys_of(versions[vid]):
                groups.setdefault(key, []).append(vid)
        out = {}
        for key, vids in groups.items():
            reached = 0
            per_student = []
            for s in scores:
                ln = lines[s.student_user_id]
                avail = sum(ln[v]["marks"] for v in vids if v in ln)
                got = sum(max(0, ln[v]["awarded"]) for v in vids if v in ln)
                if avail:
                    pct = got * 100 / avail
                    per_student.append(pct)
                    reached += pct >= target
            out[key] = {
                "questions": len(vids),
                "marks": sum(versions[v].marks for v in vids),
                "students": len(per_student),
                "average_percent": _r(sum(per_student) / len(per_student), "0.1") if per_student else None,
                "students_at_target": reached,
                "attainment_percent": _r(reached * 100 / len(per_student), "0.1") if per_student else None,
            }
        return out

    co_stats = attainment(lambda v: [v.co_id])
    course_cos = await list_outcomes(session, institution_id, exam.course_id) if exam.course_id else []
    by_co = []
    for o in course_cos:
        row = co_stats.pop(o.id, None) or {"questions": 0, "marks": 0, "students": 0, "average_percent": None,
                                          "students_at_target": 0, "attainment_percent": None}
        by_co.append({"co_id": o.id, "code": o.code, "description": o.description, **row})
    for key, row in co_stats.items():  # tagged with a CO no longer on the course, or untagged
        o = codes.get(key) if key is not None else None
        by_co.append({"co_id": key, "code": o.code if o else None,
                      "description": o.description if o else "Not tagged with a course outcome", **row})
    by_co.sort(key=lambda r: (r["co_id"] is None, _code_key(r["code"] or "")))

    bloom_stats = attainment(lambda v: [v.bloom_level if v.bloom_level in BLOOM_LABELS else None])
    by_bloom = [{"level": b, "label": BLOOM_LABELS[b], **bloom_stats[b]} for b in BLOOM_ORDER if b in bloom_stats]
    if None in bloom_stats:
        by_bloom.append({"level": None, "label": "Not tagged", **bloom_stats[None]})

    # US-10: weakest topic first; a question with two topics counts in both.
    topic_stats = attainment(lambda v: topics_from_key(v.topics_key) or [None])
    by_topic = [{"topic": t, **row} for t, row in sorted(
        topic_stats.items(),
        key=lambda r: (r[0] is None, r[1]["average_percent"] is None, r[1]["average_percent"] or 0, r[0] or ""),
    )]

    totals = [s.awarded_marks * 100 / s.total_marks for s in scores if s.total_marks]
    return {
        "exam_id": exam.id,
        "exam_title": exam.title,
        "students": n,
        "target_percent": target,
        "average_percent": _r(sum(totals) / len(totals), "0.1") if totals else None,
        "discrimination_available": bool(group),
        "min_students_for_discrimination": MIN_FOR_DISCRIMINATION,
        "thresholds": {"too_hard": TOO_HARD, "too_easy": TOO_EASY, "low_discrimination": LOW_DISCRIMINATION},
        "items": items,
        "by_co": by_co,
        "by_bloom": by_bloom,
        "by_topic": by_topic,
    }


def analysis_to_csv(report: dict) -> str:
    from app.services.audit_service import _cell

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["no", "question", "type", "co", "bloom_level", "marks", "students", "answered", "correct",
                "facility", "discrimination", "flags"])
    for it in report["items"]:
        w.writerow([it["no"], _cell(" ".join(it["text"].split())[:200]), it["type"], _cell(it["co_code"] or ""),
                    it["bloom_level"] or "", it["marks"], it["students"], it["answered"], it["correct"],
                    "" if it["facility"] is None else it["facility"],
                    "" if it["discrimination"] is None else it["discrimination"], ";".join(it["flags"])])
    w.writerow([])
    w.writerow(["co", "description", "questions", "marks", "students", "average_percent",
                f"students_at_{report['target_percent']}_percent", "attainment_percent"])
    for r in report["by_co"]:
        w.writerow([_cell(r["code"] or "not tagged"), _cell(r["description"] or ""), r["questions"], r["marks"],
                    r["students"], "" if r["average_percent"] is None else r["average_percent"],
                    r["students_at_target"], "" if r["attainment_percent"] is None else r["attainment_percent"]])
    w.writerow([])
    w.writerow(["topic", "questions", "marks", "students", "average_percent",
                f"students_at_{report['target_percent']}_percent", "attainment_percent"])
    for r in report["by_topic"]:
        w.writerow([_cell(r["topic"] or "no topic"), r["questions"], r["marks"], r["students"],
                    "" if r["average_percent"] is None else r["average_percent"], r["students_at_target"],
                    "" if r["attainment_percent"] is None else r["attainment_percent"]])
    return buf.getvalue()
