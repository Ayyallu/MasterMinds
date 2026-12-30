"""US-54: exam-peak load test.

Students sign in with roll number + college code, open their exam list, start
the seeded exam (the start burst is set by --users/--spawn-rate), autosave an
answer every 15 seconds for LT_AUTOSAVE_MINUTES (default 20), then submit once
and stop. A few College Admins load the exam report and the dashboard.

Every acknowledged autosave and every submit is appended to JSONL files in the
run directory so `python -m scripts.verify_loadtest` can prove no acknowledged
answer was lost and every attempt was submitted exactly once.

Environment:
  LT_SEED              seed file from scripts.seed_loadtest (default out/seed.json)
  LT_RUN_DIR           where logs go (default out/run-<UTC time>); pass the same
                       value to every worker of a distributed run
  LT_AUTOSAVE_MINUTES  autosave phase per student (default 20)
  LT_AUTOSAVE_SECONDS  pause between autosaves (default 15)
  LT_STAFF             College Admin users running reports (default 2)
  LT_WORKER_INDEX / LT_WORKERS
                       for a distributed run: worker i of N takes roll numbers
                       i+1, i+1+N, ... so no two workers use the same student
"""
from __future__ import annotations

import itertools
import json
import os
import random
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from locust import HttpUser, between, constant, events, task
from locust.exception import StopUser

HERE = Path(__file__).resolve().parent
SEED = json.loads(Path(os.getenv("LT_SEED", HERE / "out" / "seed.json")).read_text(encoding="utf-8"))
RUN_DIR = Path(os.getenv("LT_RUN_DIR", HERE / "out" / f"run-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"))
AUTOSAVE_MINUTES = float(os.getenv("LT_AUTOSAVE_MINUTES", "20"))
AUTOSAVE_SECONDS = float(os.getenv("LT_AUTOSAVE_SECONDS", "15"))
STAFF = int(os.getenv("LT_STAFF", "2"))
WORKER_INDEX = int(os.getenv("LT_WORKER_INDEX", "0"))
WORKERS = int(os.getenv("LT_WORKERS", "1"))

_rolls = itertools.count(WORKER_INDEX + 1, WORKERS)
_lock = threading.Lock()
_files: dict[str, object] = {}


def _log(kind: str, record: dict) -> None:
    """Append one JSON line to <run>/<kind>-<pid>.jsonl (flushed at once)."""
    with _lock:
        fh = _files.get(kind)
        if fh is None:
            RUN_DIR.mkdir(parents=True, exist_ok=True)
            fh = open(RUN_DIR / f"{kind}-{os.getpid()}.jsonl", "a", encoding="utf-8")  # noqa: SIM115
            _files[kind] = fh
        fh.write(json.dumps(record) + "\n")
        fh.flush()


@events.test_stop.add_listener
def _close_logs(**_kwargs) -> None:
    with _lock:
        for fh in _files.values():
            fh.close()
        _files.clear()


def _why(r) -> str:
    """Status plus, for a connection failure (status 0), the client error."""
    return f"{r.status_code} {type(r.error).__name__}: {str(r.error)[:80]}" if r.status_code == 0 else str(r.status_code)


#: Like the browser's save queue (US-19), a request that never reached the
#: server (status 0) is retried; saves and submits are idempotent server-side.
CONNECTION_RETRIES = 3


def _roll(n: int) -> str:
    return f"{SEED['roll_prefix']}{n:0{SEED['roll_width']}d}"


class Student(HttpUser):
    weight = 100
    wait_time = constant(AUTOSAVE_SECONDS)

    def on_start(self) -> None:
        n = next(_rolls)
        if n > SEED["students"]:
            raise StopUser()  # more simulated users than seeded students
        self.roll = _roll(n)
        with self.client.post(
            "/auth/login",
            json={"institution_code": SEED["college_code"], "register_number": self.roll, "password": SEED["password"]},
            name="POST /auth/login (student)",
            catch_response=True,
        ) as r:
            if r.status_code != 200:
                r.failure(f"login {_why(r)}")
                raise StopUser()
            token = r.json()["access_token"]
        self.client.headers["Authorization"] = f"Bearer {token}"
        self.client.get("/student/exams", name="GET /student/exams")
        with self.client.post(
            f"/exams/{SEED['exam_id']}/attempts/start", name="POST /exams/{id}/attempts/start", catch_response=True
        ) as r:
            if r.status_code != 200:
                r.failure(f"start {_why(r)}")
                raise StopUser()
            attempt = r.json()
        self.attempt_id = attempt["id"]
        self.questions = [(q["question_version_id"], [o["id"] for o in q["options"]]) for q in attempt["questions"]]
        _log("starts", {"roll": self.roll, "attempt_id": self.attempt_id, "questions": len(self.questions)})
        self.stop_at = time.monotonic() + AUTOSAVE_MINUTES * 60
        self.submitted = False
        self.signal_at = time.monotonic() + random.uniform(0, 5)

    @task
    def autosave(self) -> None:
        if time.monotonic() >= self.stop_at:
            self.submit()
            return
        if time.monotonic() >= self.signal_at:  # US-112: like the exam screen, every 30 seconds
            self.signal_at = time.monotonic() + 30
            self.client.post(f"/attempts/{self.attempt_id}/signal", name="POST /attempts/{id}/signal")
        qid, options = random.choice(self.questions)
        body = {"selected_option_ids": [random.choice(options)]}
        for attempt in range(CONNECTION_RETRIES + 1):
            with self.client.put(
                f"/attempts/{self.attempt_id}/answers/{qid}", json=body,
                name="PUT /attempts/{id}/answers/{qid}", catch_response=True,
            ) as r:
                if r.status_code == 200:
                    _log("acks", {"attempt_id": self.attempt_id, "qid": qid, "answer": body,
                                  "answer_version": r.json()["answer_version"]})
                    return
                r.failure(f"autosave {_why(r)}")
                if r.status_code != 0:
                    return
            time.sleep(1 + attempt)

    def submit(self) -> None:
        if self.submitted:
            raise StopUser()
        for attempt in range(CONNECTION_RETRIES + 1):
            with self.client.post(
                f"/attempts/{self.attempt_id}/submit", name="POST /attempts/{id}/submit", catch_response=True,
            ) as r:
                ok = r.status_code == 200
                _log("submits", {"attempt_id": self.attempt_id, "status_code": r.status_code,
                                 "status": r.json().get("status") if ok else None})
                if not ok:
                    r.failure(f"submit {_why(r)}")
            if r.status_code != 0:
                break
            time.sleep(1 + attempt)
        self.submitted = True
        raise StopUser()


class CollegeAdmin(HttpUser):
    fixed_count = STAFF
    wait_time = between(20, 40)

    def on_start(self) -> None:
        r = self.client.post("/auth/login", json={"email": SEED["admin_email"], "password": SEED["password"]},
                             name="POST /auth/login (staff)")
        if r.status_code != 200:
            raise StopUser()
        self.client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    @task(3)
    def report(self) -> None:
        self.client.get(f"/institutions/{SEED['institution_id']}/exams/{SEED['exam_id']}/report",
                        name="GET /institutions/{id}/exams/{id}/report")

    @task(3)
    def live(self) -> None:
        self.client.get(
            f"/institutions/{SEED['institution_id']}/exams/{SEED['exam_id']}/live",
            name="GET /institutions/{id}/exams/{eid}/live",
        )

    @task(1)
    def dashboard(self) -> None:
        self.client.get(f"/institutions/{SEED['institution_id']}/dashboard", name="GET /institutions/{id}/dashboard")
