# Load test baseline (US-54)

How to run: `loadtest/README.md`. All runs below are **local smoke runs** on a
single 4-core container where Locust, the API (uvicorn, 2 workers,
`DB_POOL_SIZE=20`, overflow 10) and PostgreSQL shared the CPU. They show where
the system bends first; they are not a capacity figure for staging. The full
1,000-student run belongs on staging-sized infrastructure with the load
generator on a separate machine.

## Run A: 300 students, start burst of 30/s

Autosave every 5 s for 1 minute.

| Endpoint | Requests | Req/s | p50 ms | p95 ms | p99 ms | Errors | Error rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| GET /institutions/{id}/dashboard | 3 | 0.0 | 48 | 8270 | 8270 | 0 | 0.00% |
| GET /institutions/{id}/exams/{id}/report | 7 | 0.0 | 4900 | 9697 | 9697 | 0 | 0.00% |
| GET /student/exams | 196 | 1.3 | 5600 | 30000 | 30000 | 25 | 12.76% |
| POST /attempts/{id}/submit | 165 | 1.1 | 120 | 230 | 290 | 12 | 7.27% |
| POST /auth/login (staff) | 2 | 0.0 | 3300 | 3300 | 3300 | 0 | 0.00% |
| POST /auth/login (student) | 300 | 2.0 | 34000 | 63000 | 64000 | 104 | 34.67% |
| POST /exams/{id}/attempts/start | 196 | 1.3 | 6000 | 31000 | 33000 | 31 | 15.82% |
| PUT /attempts/{id}/answers/{qid} | 1806 | 12.2 | 21 | 2300 | 25000 | 45 | 2.49% |

The sign-in burst saturated the box: argon2 verification (CPU-bound, about
0.3 s each here) ran on the event loop while requests held pooled DB
connections, so the pool (30) ran out and requests failed with
`QueuePool limit ... connection timed out`. Verification reported attempts that
never got their submit through; that run predates the connection retries.

## Run B: 120 students, start burst of 4/s

Autosave every 5 s for 1 minute, with connection retries.

| Endpoint | Requests | Req/s | p50 ms | p95 ms | p99 ms | Errors | Error rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| GET /institutions/{id}/dashboard | 1 | 0.0 | 37 | 37 | 37 | 0 | 0.00% |
| GET /institutions/{id}/exams/{id}/report | 4 | 0.0 | 37 | 45 | 45 | 0 | 0.00% |
| GET /student/exams | 120 | 1.0 | 28 | 37 | 42 | 0 | 0.00% |
| POST /attempts/{id}/submit | 121 | 1.0 | 110 | 190 | 220 | 1 | 0.83% |
| POST /auth/login (staff) | 1 | 0.0 | 393 | 393 | 393 | 0 | 0.00% |
| POST /auth/login (student) | 120 | 1.0 | 300 | 370 | 390 | 0 | 0.00% |
| POST /exams/{id}/attempts/start | 120 | 1.0 | 220 | 350 | 420 | 0 | 0.00% |
| PUT /attempts/{id}/answers/{qid} | 1483 | 11.9 | 20 | 39 | 59 | 43 | 2.90% |

Verify: OK (120 attempts, 1,440 acknowledged saves, 1,266 distinct answers all
stored, 120 submitted exactly once). The 44 errors are all connection resets
or "remote end closed connection" (status 0) on reused keep-alive connections;
each was retried and succeeded, so no answer or submit was lost.

## Findings and recommendations

Not changed in US-54; each needs its own story and a re-run.

1. **Sign-in burst is the bottleneck.** Move argon2 verification off the event
   loop (`run_in_executor`) and do it without holding a DB connection, or
   stagger exam starts. Size the pool per worker so that
   workers x (pool + overflow) stays under the Postgres/Neon connection limit.
2. **N+1 queries** in `attempt_service.build_output` (per question version and
   options) and in `/student/exams` (per exam). Batch-load them; start and the
   exam list were the slowest student calls after sign-in. (Fixed 2026-12-31,
   `docs/CODE_REVIEW_2026-12-31.md`; not measured again under load.)
3. **Keep-alive resets.** About 3% of autosaves on reused connections were
   reset by the server. The browser queue (US-19) already retries these; check
   whether uvicorn's `--timeout-keep-alive` (default 5 s) or the platform proxy
   timeout should be raised above the 15 s autosave interval.
4. **Autosave itself is cheap** (p50 about 20 ms, p95 under 60 ms when the box is
   not saturated), so 1,000 students x 1 save / 15 s (about 67 req/s) should be
   well within reach once sign-in is fixed.

## AI requests during an exam (US-119, 2026-12-30)

200 students in a live exam, once without and once with 4 AI requests running all the time (a demo AI that waits
5 seconds per call, 50 questions per request). API with 2 processes, PostgreSQL and Locust on one 4-core machine, so
only the difference counts, not the numbers themselves.

| | p50 / p95 without | p50 / p95 with AI requests |
|---|---|---|
| Save an answer | 10 / 1100 ms | 12 / 1100 ms |
| Submit | 47 / 100 ms | 57 / 110 ms |
| Start the exam | 1900 / 3100 ms | 2000 / 3000 ms |
| Exam list | 910 / 2100 ms | 930 / 2200 ms |

In both runs every acknowledged answer was stored and every attempt submitted exactly once. The only errors were the
connection resets of finding 3. An AI request was accepted within 0.15 seconds. Not tried with a real AI company.

## Several API instances: rehearsal on one computer (US-55, 2026-12-31)

`loadtest/cluster.py` with 3 API instances (one process each, 10 database connections) behind a round-robin balancer,
100 students arriving 4 per second, an answer every 5 seconds for 30 seconds. API, PostgreSQL, balancer and Locust ran
on one 4-core machine, so this shows that several instances work together, **not** how fast a server would be. It is not
the 1,000-student run of the story.

| Check | Result |
|---|---|
| Requests per instance | 367, 374, 363 |
| Acknowledged answers | 600 saves, all stored; 100 attempts, each submitted exactly once |
| Session renewed at one instance | Works at the others |
| 15 wrong passwords at once, spread over the instances | 5 tried, 10 refused, as with one instance |
| Exam ended on the clock with a student still writing | Closed once, attempt submitted |
| Most database connections | 17 of 100 |

| Endpoint | Requests | p50 ms | p95 ms | p99 ms | Errors |
|---|---:|---:|---:|---:|---:|
| Student sign-in | 100 | 240 | 290 | 810 | 0 |
| Exam list | 100 | 29 | 64 | 306 | 0 |
| Start the exam | 100 | 43 | 100 | 218 | 0 |
| Save an answer | 600 | 19 | 43 | 62 | 0 |
| Submit | 100 | 29 | 42 | 68 | 0 |

No request failed, 1,104 in total. The connection resets of finding 3 did not appear; the instances ran with
`--timeout-keep-alive 75`.

**Still open, needs the owner's servers:** the run with 1,000 students against 2 or more instances behind the real load
balancer with a database of its own, and from it the instance count, sizes and monthly cost for 1,000 and 5,000 students.
