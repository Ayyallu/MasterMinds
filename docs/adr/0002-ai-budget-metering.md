# ADR-0002: AI cost limits per college

## Status
Accepted (2026-12-19). US-36 and US-37 implemented; US-38 and US-39 to follow.
Estimates use the model's recent average tokens per question (not per question type).

## Context
`GenerationJob.usage` stores token counts, but nothing converts them to money
or limits them per college. The only control is 10 requests per user per hour
(`ai_generation_max_per_window`). There is no billing, so the platform pays the
provider.

## Decision
- **Monthly budget in ₹ per college** (assumption A3). A platform default
  applies to new colleges; the Super Admin can override it or add a top-up.
  A separate platform budget covers global-library generation.
- **Price table per model** (₹ per million input and output tokens), stored in
  the database and edited by the Super Admin, so price changes need no deploy.
- **Reserve, then settle:**
  - Before calling the provider, estimate the cost (count × average tokens for
    that question type and model).
  - In one transaction, under a row lock on the college's budget row for the
    current month (`SELECT … FOR UPDATE`), check
    `spent + reserved + estimate ≤ limit + top-ups` and insert a reservation.
  - When the job ends, replace the reservation with the actual cost. If the
    job fails, release it.
  - Stale reservations older than 1 hour are released by the scheduler (US-20).
- Months follow the **college's time zone**.
- Thresholds: an 80% warning by email, sent once per month per college, and a
  hard stop at 100%.

## Alternatives considered
- **Count questions instead of rupees:** simple, but blind to model price and
  prompt size; long syllabus-grounded prompts (US-43) would be under-counted.
- **Tokens only:** precise, but not meaningful to college admins.
- **Check after the call only:** cannot stop two parallel requests from
  overspending.

## Consequences
- Positive:
  - Predictable cost per college.
  - Parallel-safe, using the same locking pattern as US-07 and US-20.
- Negative:
  - Estimates can be wrong, so a job can overshoot by up to one request's
    error. This is accepted; actual cost is always recorded.
- Requires the AI provider to report token usage; NVIDIA NIM does. The mock
  provider reports zero.
