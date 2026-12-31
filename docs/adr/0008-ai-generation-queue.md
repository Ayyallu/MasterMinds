# ADR-0008: A queue in PostgreSQL for AI question generation

## Status
Accepted and built (2026-12-30), for US-119 and US-120. Extends ADR-0002.

## Context
- `POST .../ai/generate` answers only when the AI has finished. 50 questions are 10 calls to the AI, 4 at a
  time, and each may take up to 120 seconds and be tried 3 times. The page waits all that time.
- When the connection drops, or a proxy gives up, the person sees an error although the work may go on. Only the app
  can pick the job up again; the website cannot.
- When the server restarts (every deployment does), the work is lost and the job stays "running" for up to an hour.
- Nothing limits how many requests run at once. Many faculty before an exam can reach the AI company's limit
  together, and all of them get errors.
- For the global library and the demo AI, a database connection is held during the whole AI call. Each server process
  has at most 15 by default, and exams use the same ones.
- Import of papers (US-111) and mark suggestions (US-113) already run after the answer, in `ai_job_service`, but
  inside the process that got the request. They have no queue and do not survive a restart.
- The server is one Render service with 2 processes. There is no Redis. `generation_jobs` has a status `pending`
  that nothing uses yet, and the scheduler already claims exams with `FOR UPDATE SKIP LOCKED`.

## Decision
Use the table `generation_jobs` as the queue, and let the API processes work it off.

1. **Ask:** the request is checked as today (rights, course, rate limit), its cost is reserved, and the job is saved as
   `pending`. The answer is `202` with the job, at once. A refusal for budget or rights still comes at once.
2. **What is stored:** the checked request (`request`, JSON) with ids of course, outcomes and syllabus sections. Never
   the prompt, the syllabus text or a key. They are read again when the job starts.
3. **Which key:** college or platform is fixed when asking, because the budget depends on it. The key itself is read
   at the start. If it is gone, the job fails with that reason and the money is released.
4. **Work:** a loop in each process claims the next job with `SKIP LOCKED`. At most 2 jobs run per process and 2 per
   college. The next job is the oldest one of the college with the fewest running jobs, so one college cannot block
   the others. No database connection is held while the AI works.
5. **Progress:** after each AI call the job saves how many questions arrived, the tokens used, and a sign of life
   (`heartbeat_at`).
6. **Saving questions:** all at the end in one transaction with the settlement, as today. A job that starts again
   can therefore never leave questions twice.
7. **Restart:** a running job without a sign of life for 2 minutes goes back to the queue once. The second time it
   fails. On a normal shutdown its jobs go back at once. Tokens already used are charged.
8. **Status:** the page asks every 5 seconds while a job is open. No WebSocket.
9. **States:** `pending` -> `running` -> `completed` or `failed`; new: `cancelled`.

## Options considered

| | A. PostgreSQL table, worked by the API (chosen) | B. Redis with Celery or similar | C. Background task as in US-111 | D. A hosted workflow service |
|---|---|---|---|---|
| Survives a restart | Yes | Yes | No | Yes |
| Limits and fair order | Yes, in SQL | Limits yes, fair order by hand | No | Depends on the service |
| Budget and queue in one transaction | Yes | No, two systems | Yes | No |
| New things to run | None | Redis and a worker service | None | Another service and its keys |
| Work to build | Medium | High | Low | High |
| Suits | Up to thousands of jobs a day | Far more | A few jobs | Long pipelines |

- **B** is the usual choice for large systems. Here it adds two services to pay for and watch, for a load that one
  table carries easily. A budget reserved in PostgreSQL and a job in Redis can also disagree after a crash.
- **C** is the fastest to build, and fixes the waiting page. It does not queue: many requests still start together,
  and a deployment still loses them.
- **D** has the drawbacks of B, and the questions and budgets would have to travel to another service.

## Consequences
- Easier: closing the page, a lost connection or a deployment no longer loses a request; the AI company's limits
  are respected; the scheduler's hour-long wait for lost jobs goes away for questions.
- Harder: website and server must be released together, because the answer now comes before the questions. Current app
  builds already wait for `pending` and `running` jobs of a college; the global library in the app must be checked,
  because it has no job endpoint.
- The AI work shares the processes with live exams. It mostly waits for the network, so little is expected, but it must
  be measured with the load test. If it matters, the same loop can run in a service of its own without other changes.
- If the Render plan lets the service sleep without traffic, waiting jobs rest too. They go on when it wakes.
- Look at this again when more than about 20 jobs wait at busy times, or when paper import and marking should queue as
  well. They can move to the same loop later (`kind` already tells them apart).

## As built
- Migration `0049_generation_queue`: `request`, `done_count`, `restarts`, `worker`, `started_at`, `heartbeat_at`,
  `cancel_requested`, `seen_at` and an index for open jobs. It changes no rows: jobs that run while it is released finish
  in the old process, or are released after an hour as before.
- Code: `backend/app/services/generation_queue.py` (asking, choosing the next job, sign of life, cancel, try again) and
  `generation_service.py` (cost, calls to the AI, storing).
- Settings: `AI_QUEUE_WORKERS` (2 per process, 0 = none). Two per college, 5 unfinished requests per person and
  30 minutes per job are constants in the code.
- `seen_at` is for the note "AI requests finished" on the home screen; it goes when the person opens the list.
- Not measured with a real AI company and its limits.

## Addition (US-136, 2026-12-31)

A request for whole chapters is worked on part by part and stores its questions after each part, in one transaction with how far it is (`params["parts"]`). A restart goes on with the next part, so the rule "a job never leaves its questions twice" still holds.
