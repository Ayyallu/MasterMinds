# Exam-peak load test (US-54)

Simulates one college sitting an exam at the same time: students sign in with a
roll number, open their exam list, start the exam, autosave an answer every 15
seconds, then submit. Two College Admins load the exam report and the dashboard
while it runs. Afterwards `verify_loadtest` checks the database: every answer
the API acknowledged is stored, and every started attempt was submitted exactly
once.

Never run this against production or a database with real data. The seed
script refuses `ENVIRONMENT=production` and any database whose name does not
contain `perf` or `load` (override with `--allow-any-db` only for a throwaway
database).

## 1. Install

```bash
python -m venv .venv-load
```

```bash
.venv-load/bin/pip install -r loadtest/requirements.txt
```

The API and seed script use the backend's own virtualenv (`backend/.venv`).

## 2. Database and API

Create an empty Postgres database named e.g. `masterminds_perf`, then from `backend/`:

```bash
DATABASE_URL=postgresql+asyncpg://USER:PASS@HOST/masterminds_perf alembic upgrade head
```

Start the API the way it runs in staging (several workers, pool sized for them):

```bash
DATABASE_URL=postgresql+asyncpg://USER:PASS@HOST/masterminds_perf DB_POOL_SIZE=20 uvicorn app.main:app --host 0.0.0.0 --port 8010 --workers 4
```

Keep the load generator on a different machine from the API when you want
numbers that mean something; on one box they compete for CPU.

## 3. Seed

From `backend/`:

```bash
DATABASE_URL=postgresql+asyncpg://USER:PASS@HOST/masterminds_perf python -m scripts.seed_loadtest --students 1000 --out ../loadtest/out/seed.json
```

This creates a college (`LOADTEST`), 1,000 students (`LT00001` ...), one
course offering they are registered in, 40 approved questions and a live exam
lasting `--minutes` (default 30). The shared synthetic password is written only
to the seed file (mode 600), never printed. Use `--code` for a second run in the
same database.

## 4. Run

The full scenario: 1,000 students start within a minute, autosave every 15 s
for 20 minutes, then submit.

```bash
cd loadtest
LT_SEED=out/seed.json LT_RUN_DIR=out/run-full locust -f locustfile.py --headless -H http://API_HOST:8010 -u 1002 -r 17 -t 25m --stop-timeout 60 --csv out/run-full/report --html out/run-full/report.html
```

`-u` is students + `LT_STAFF` (default 2). `--stop-timeout` lets users finish
their submit when `-t` runs out; make `-t` longer than the autosave phase plus
the ramp-up so every student submits before the stop.

Environment variables: `LT_AUTOSAVE_MINUTES` (20), `LT_AUTOSAVE_SECONDS` (15),
`LT_STAFF` (2). A short smoke run:

```bash
LT_SEED=out/seed.json LT_RUN_DIR=out/run-smoke LT_AUTOSAVE_MINUTES=1 LT_AUTOSAVE_SECONDS=5 LT_STAFF=1 locust -f locustfile.py --headless -H http://127.0.0.1:8010 -u 121 -r 4 -t 150s --stop-timeout 60 --csv out/run-smoke/report
```

Distributed: run one Locust process per load machine with the same
`LT_RUN_DIR` (shared or copied together afterwards) and `LT_WORKER_INDEX=0..N-1`,
`LT_WORKERS=N`; each worker then takes a disjoint set of roll numbers, so give
each `-u` students/N.

Like the browser's save queue, a request that never reached the server
(connection reset, status 0) is retried up to 3 times; autosave and submit are
idempotent on the server. Every try still counts as a failure in Locust's
statistics.

## 5. Verify and report

From `backend/`:

```bash
DATABASE_URL=postgresql+asyncpg://USER:PASS@HOST/masterminds_perf python -m scripts.verify_loadtest --run-dir ../loadtest/out/run-full --seed ../loadtest/out/seed.json
```

It prints counts only and exits 1 when an acknowledged answer is missing or
older than acknowledged, an attempt is still in progress, a student has two
attempts, or a submit was acknowledged twice.

Latency table (markdown) for the baseline document:

```bash
python loadtest/report.py loadtest/out/run-full/report_stats.csv
```

With `--check` it also compares the run with the pass criteria of US-55 (p95
under 300 ms for autosave, under 1 s for start and submit, fewer than 0.1%
errors) and exits 1 when one is missed.

Record results in `docs/LOADTEST_BASELINE.md`. Drop the perf database afterwards.

## 6. Several API instances (US-55)

`cluster.py` rehearses this on one computer. It upgrades and seeds the
database, starts the instances and a small round-robin balancer, runs the
scenario, and then checks that requests reached every instance, that a session
and the sign-in limit are shared, that an exam which ends is closed once, and
that database connections stayed under 80% of the limit:

```bash
DATABASE_URL=postgresql+asyncpg://USER:PASS@HOST/masterminds_perf backend/.venv/bin/python loadtest/cluster.py --locust .venv-load/bin/locust --instances 2 --students 100
```

It exits 1 when one of these checks fails. The speed of one computer that also
runs the database and the students is only printed.

The real run needs servers like production's: two or more API instances behind
the platform's load balancer, a database of their own that is dropped
afterwards, and Locust on another machine. Then sections 3 to 5 apply with
`-H` set to the balancer's address, and `report.py --check` decides. The
capacity plan (instances, sizes and monthly cost for 1,000 and 5,000 students)
is written from such a run, never from the rehearsal.
