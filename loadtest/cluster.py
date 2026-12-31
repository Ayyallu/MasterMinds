"""US-55: a rehearsal of the load test with several API instances behind a load
balancer, all on this computer.

Run it with the backend's Python, against an empty database made for this, whose
name contains `perf` or `load`:

    DATABASE_URL=... backend/.venv/bin/python loadtest/cluster.py --locust .venv-load/bin/locust

It upgrades and seeds the database, starts the instances and a small round-robin
balancer, runs Locust, and then checks what only shows with several instances:
requests reached each one, a sign-in at one works at the others, wrong passwords
are counted together, and an exam that ends is closed once. The numbers of one
computer say nothing about a server; the real run needs servers like production's.
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
sys.path[:0] = [str(BACKEND), str(HERE)]

import httpx  # noqa: E402
from sqlalchemy import func, select, text, update  # noqa: E402

import report  # noqa: E402

FIRST_PORT, BALANCER_PORT = 8121, 8120


async def balance(ports: list[int]) -> asyncio.Server:
    """Gives every new connection to the next instance."""
    turn = itertools.cycle(ports)

    async def copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while data := await reader.read(65536):
                writer.write(data)
                await writer.drain()
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            writer.close()

    async def connected(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            up_reader, up_writer = await asyncio.open_connection("127.0.0.1", next(turn))
        except OSError:
            writer.close()
            return
        await asyncio.gather(copy(reader, up_writer), copy(up_reader, writer))

    return await asyncio.start_server(connected, "127.0.0.1", BALANCER_PORT, backlog=2048)


async def ready(port: int) -> None:
    async with httpx.AsyncClient() as client:
        for _ in range(120):
            try:
                if (await client.get(f"http://127.0.0.1:{port}/health")).status_code == 200:
                    return
            except httpx.TransportError:
                pass
            await asyncio.sleep(0.5)
    raise SystemExit(f"The instance on port {port} did not start; see its log in the run directory")


async def served(port: int, token: str) -> int:
    """How many requests of the test this instance has answered."""
    async with httpx.AsyncClient() as client:
        r = await client.get(f"http://127.0.0.1:{port}/internal/metrics", headers={"Authorization": f"Bearer {token}"})
        r.raise_for_status()
    return sum(int(float(n)) for route, n in re.findall(
        r'^mm_http_requests_total\{method="\w+",route="([^"]*)",[^}]*\} (\S+)', r.text, re.M)
        if route not in ("/health", "/internal/metrics"))


async def together(ports: list[int], seed: dict, session_factory) -> list[str]:
    """The checks that need more than one instance."""
    from app.config import get_settings
    from app.models import AuditEvent, Exam, ExamAttempt

    wrong: list[str] = []
    urls = [f"http://127.0.0.1:{p}" for p in ports]
    who = {"institution_code": seed["college_code"], "password": seed["password"]}
    async with httpx.AsyncClient(timeout=60) as client:
        # A session made at one instance is renewed at the next, and works at all.
        got = (await client.post(f"{urls[0]}/auth/login", json={**who, "register_number": _roll(seed, 1)})).json()
        for url in urls[1:] + urls[:1]:
            got = (await client.post(f"{url}/auth/refresh", json={"refresh_token": got["refresh_token"]})).json()
            for other in urls:
                r = await client.get(f"{other}/auth/me", headers={"Authorization": f"Bearer {got['access_token']}"})
                if r.status_code != 200:
                    wrong.append("a session does not work at every instance")

        # Wrong passwords are counted together, also when they come at once.
        allowed = get_settings().login_max_attempts
        bad = {**who, "register_number": _roll(seed, 2), "password": "not the password"}
        codes = [r.status_code for r in await asyncio.gather(*(
            client.post(f"{urls[i % len(urls)]}/auth/login", json=bad) for i in range(allowed * 3)))]
        print(f"wrong passwords: {codes.count(401)} tried, {codes.count(429)} refused (limit {allowed})")
        if codes.count(401) != allowed or codes.count(429) != allowed * 2:
            wrong.append(f"the limit of {allowed} wrong passwords does not hold: {codes}")

        # One more student is still writing when the exam ends on the clock.
        async with session_factory() as s:
            taken = await s.scalar(select(func.count(ExamAttempt.id)).where(ExamAttempt.exam_id == seed["exam_id"]))
        if taken < seed["students"]:
            r = await client.post(f"{urls[0]}/auth/login", json={**who, "register_number": _roll(seed, seed["students"])})
            head = {"Authorization": f"Bearer {r.json()['access_token']}"}
            r = await client.post(f"{urls[0]}/exams/{seed['exam_id']}/attempts/start", headers=head)
            if r.status_code != 200:
                wrong.append(f"the last student could not start ({r.status_code})")
    async with session_factory() as s:
        await s.execute(update(Exam).where(Exam.id == seed["exam_id"]).values(end_at=func.now()))
        # A student's own time never ends after the exam; later means extra time.
        await s.execute(update(ExamAttempt).where(
            ExamAttempt.exam_id == seed["exam_id"], ExamAttempt.status == "in_progress").values(deadline_at=func.now()))
        await s.commit()
    await asyncio.sleep(12)  # every instance has looked for exams to close at least twice
    async with session_factory() as s:
        closes = await s.scalar(select(func.count(AuditEvent.id)).where(
            AuditEvent.event_type == "exam.closed", AuditEvent.institution_id == seed["institution_id"]))
        left = await s.scalar(select(func.count(ExamAttempt.id)).where(
            ExamAttempt.exam_id == seed["exam_id"], ExamAttempt.status == "in_progress"))
    print(f"exam closed {closes} time(s), {left} attempts left open")
    if closes != 1 or left:
        wrong.append(f"the exam was closed {closes} times with {left} attempts left open")
    return wrong


def _roll(seed: dict, n: int) -> str:
    return f"{seed['roll_prefix']}{n:0{seed['roll_width']}d}"


async def busiest(session_factory, stop: asyncio.Event) -> int:
    """The most database connections seen at once."""
    most = 0
    while not stop.is_set():
        async with session_factory() as s:
            most = max(most, await s.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")))
        await asyncio.sleep(1)
    return most


async def run(args: argparse.Namespace) -> int:
    from app.db import SessionLocal

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    seed_file = out / "seed.json"
    token = secrets.token_urlsafe(32)
    env = {**os.environ, "METRICS_TOKEN": token, "SCHEDULER_INTERVAL_SECONDS": "5",
           "DB_POOL_SIZE": str(args.pool), "JWT_SECRET": secrets.token_urlsafe(48)}
    ports = [FIRST_PORT + i for i in range(args.instances)]
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True,
                   stderr=subprocess.DEVNULL)
    # One student more than Locust uses: for the checks at the end.
    subprocess.run([sys.executable, "-m", "scripts.seed_loadtest", "--students", str(args.students + 1),
                    "--code", f"LOAD{int(time.time())}", "--out", str(seed_file)], cwd=BACKEND, env=env, check=True)
    seed = json.loads(seed_file.read_text(encoding="utf-8"))

    apis: list[subprocess.Popen] = []
    server = None
    try:
        for port in ports:
            log = (out / f"api-{port}.log").open("w")
            apis.append(subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--no-access-log",
                 "--timeout-keep-alive", "75"], cwd=BACKEND, env=env, stdout=log, stderr=log))
        await asyncio.gather(*(ready(p) for p in ports))
        server = await balance(ports)
        stop = asyncio.Event()
        watching = asyncio.create_task(busiest(SessionLocal, stop))
        seconds = int(args.students / args.per_second + args.minutes * 60 + 20)
        locust = await asyncio.create_subprocess_exec(
            args.locust, "-f", str(HERE / "locustfile.py"), "--headless", "-H", f"http://127.0.0.1:{BALANCER_PORT}",
            "-u", str(args.students + 1), "-r", str(args.per_second), "-t", f"{seconds}s", "--stop-timeout", "60",
            "--csv", str(out / "report"), "--only-summary", stdout=(out / "locust.log").open("w"), stderr=subprocess.STDOUT,
            env={**os.environ, "LT_SEED": str(seed_file), "LT_RUN_DIR": str(out), "LT_STAFF": "1",
                 "LT_AUTOSAVE_MINUTES": str(args.minutes), "LT_AUTOSAVE_SECONDS": str(args.autosave)})
        await locust.wait()
        stop.set()
        most = await watching
        counts = [await served(p, token) for p in ports]
        verified = subprocess.run([sys.executable, "-m", "scripts.verify_loadtest", "--run-dir", str(out),
                                   "--seed", str(seed_file)], cwd=BACKEND, env=env).returncode
        wrong = await together(ports, seed, SessionLocal)
        async with SessionLocal() as s:
            limit = int(await s.scalar(text("SHOW max_connections")))
    finally:
        if server:
            server.close()
        for api in apis:
            api.terminate()
        for api in apis:
            api.wait(timeout=30)

    if verified:
        wrong.append("scripts.verify_loadtest found a problem")
    if min(counts) < sum(counts) / len(counts) / 2:
        wrong.append("the requests did not reach the instances evenly")
    if most >= limit * 0.8:
        wrong.append("the database connections were over 80% of the limit")
    print(f"requests per instance: {counts}; most database connections: {most} of {limit}\n")
    print(report.summarize(out / "report_stats.csv"))
    slow = report.problems(out / "report_stats.csv")
    print("\nSeveral instances: " + ("; ".join(wrong) or "all checks passed"))
    print("Speed on this computer: " + ("; ".join(slow) or "within the criteria"))
    return 1 if wrong else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--instances", type=int, default=2)
    parser.add_argument("--students", type=int, default=100)
    parser.add_argument("--per-second", type=float, default=4, help="students who sign in per second")
    parser.add_argument("--minutes", type=float, default=1, help="how long each student writes")
    parser.add_argument("--autosave", type=float, default=5, help="seconds between two answers")
    parser.add_argument("--pool", type=int, default=20, help="database connections per instance")
    parser.add_argument("--locust", default="locust", help="the locust program")
    parser.add_argument("--out", type=Path, default=HERE / "out" / f"cluster-{int(time.time())}")
    args = parser.parse_args()
    if args.instances < 2:
        parser.error("--instances must be 2 or more")
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
