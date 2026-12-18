# ADR-0004: Load-testing tool and environment

## Status
Proposed (2026-12-18). Stories US-54 to US-56.

## Context
There is no capacity target or load test. Staging runs one free Render instance
(database pool 5) on Neon. The app is designed to be safe with several
instances:
- shared rate limits in Postgres (US-07);
- a scheduler that claims each exam with `SKIP LOCKED` (US-20);
- cookie-based sessions (US-06).

None of this has been proven under load. Target from assumption A4: 1,000
students starting within 60 seconds.

## Decision
- **Tool: Locust.** It is Python like the backend; scenarios reuse the real
  API flow (login → start → autosave → submit); distributed workers can be
  added if one machine cannot generate enough load. Scripts live in `loadtest/`.
- **Environment: separate "perf" stack** with:
  - its own Render service at 2+ instances behind Render's load balancer;
  - its own Neon branch or project at a compute size like production;
  - synthetic seed data only.

  Never staging or production.
- Load is generated from outside Render, from a cloud VM or a GitHub Actions
  runner, close to the Render region.
- **Pass criteria:**
  - p95 under 300 ms for autosave and under 1 s for start and submit;
  - errors below 0.1%;
  - database connections under 80% of the limit;
  - zero lost answers, verified against the database after each run.
- Observability (US-56) comes first, or at least alongside, so failures can be
  explained.

## Alternatives considered
- **k6:** faster per machine and good reports, but scenarios in JavaScript
  duplicate the Python test helpers.
- **JMeter:** heavy, and its XML test plans are hard to review in pull requests.
- **Testing on the free staging stack:** that would only measure the limits of
  the free plan.

## Consequences
- Positive: real numbers for the instance size and database plan before
  colleges run large exams, and proof that running several instances is safe.
- Negative: a perf environment costs money while it runs, so tear it down
  after each test cycle. Costs are estimated only once the plan and region are
  chosen.
