"""US-54: prove a load-test run lost no acknowledged answer and submitted every
attempt exactly once.

Run from backend/ against the same database as the run:

    python -m scripts.verify_loadtest --run-dir ../loadtest/out/run-...

Checks, using the JSONL logs written by loadtest/locustfile.py:
  * every (attempt, question) the tool saw acknowledged is stored, with the
    answer of the last acknowledgement (highest answer_version) and a stored
    answer_version at least that high;
  * every attempt the tool started is submitted (status submitted, submitted_at
    set), each student has exactly one attempt on the exam, and the tool saw at
    most one successful submit per attempt;
  * no attempt of the exam is left in progress.
Prints counts only (no names). Exit code 1 when anything is wrong.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path

from sqlalchemy import select

from app.db import SessionLocal
from app.models import AttemptAnswer, ExamAttempt

DEFAULT_SEED = Path(__file__).resolve().parents[2] / "loadtest" / "out" / "seed.json"


def _read(run_dir: Path, kind: str) -> list[dict]:
    out: list[dict] = []
    for path in sorted(run_dir.glob(f"{kind}-*.jsonl")):
        out.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    return out


async def verify(seed: dict, run_dir: Path) -> list[str]:
    starts, acks, submits = _read(run_dir, "starts"), _read(run_dir, "acks"), _read(run_dir, "submits")
    problems: list[str] = []
    started = {s["attempt_id"] for s in starts}

    last: dict[tuple[int, int], dict] = {}
    for a in acks:
        key = (a["attempt_id"], a["qid"])
        if key not in last or a["answer_version"] > last[key]["answer_version"]:
            last[key] = a

    async with SessionLocal() as session:
        stored = {
            (r.attempt_id, r.question_version_id): r
            for r in (
                await session.execute(select(AttemptAnswer).where(AttemptAnswer.attempt_id.in_(started or {0})))
            ).scalars()
        }
        attempts = list(
            (await session.execute(select(ExamAttempt).where(ExamAttempt.exam_id == seed["exam_id"]))).scalars()
        )
        per_student = Counter(a.student_user_id for a in attempts)

    lost = mismatched = 0
    for key, ack in last.items():
        row = stored.get(key)
        if row is None:
            lost += 1
        elif row.answer != ack["answer"] or row.answer_version < ack["answer_version"]:
            mismatched += 1
    if lost:
        problems.append(f"{lost} acknowledged answers are missing from the database")
    if mismatched:
        problems.append(f"{mismatched} stored answers differ from the last acknowledged answer")

    by_id = {a.id: a for a in attempts}
    not_submitted = [aid for aid in started if aid not in by_id or by_id[aid].status != "submitted"
                     or by_id[aid].submitted_at is None]
    if not_submitted:
        problems.append(f"{len(not_submitted)} started attempts are not submitted")
    in_progress = sum(1 for a in attempts if a.status == "in_progress")
    if in_progress:
        problems.append(f"{in_progress} attempts of the exam are still in progress")
    dup_students = sum(1 for n in per_student.values() if n > 1)
    if dup_students:
        problems.append(f"{dup_students} students have more than one attempt")
    ok_submits = Counter(s["attempt_id"] for s in submits if s["status_code"] == 200)
    if any(n > 1 for n in ok_submits.values()):
        problems.append("an attempt was acknowledged as submitted more than once by the tool")
    missing_submit_log = started - set(ok_submits)
    print(
        f"started attempts: {len(started)}, acknowledged saves: {len(acks)} "
        f"({len(last)} distinct answers), stored answers: {len(stored)}, submits seen: {sum(ok_submits.values())}, "
        f"attempts on exam: {len(attempts)}"
    )
    if missing_submit_log:
        print(f"note: {len(missing_submit_log)} attempts had no successful submit in the logs "
              "(run stopped early or the deadline submitted them); they are checked in the database above")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify a load-test run (US-54).")
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--seed", type=Path, default=DEFAULT_SEED)
    args = parser.parse_args()
    seed = json.loads(args.seed.read_text(encoding="utf-8"))
    problems = asyncio.run(verify(seed, args.run_dir))
    if problems:
        for p in problems:
            print(f"FAIL: {p}")
        raise SystemExit(1)
    print("OK: every acknowledged answer is stored and every attempt was submitted exactly once")


if __name__ == "__main__":
    main()
