# ADR-0005: Chatbot answers from shared pages, found with PostgreSQL search

## Status
Accepted (2026-12-24), built in US-60. Applies to US-60, US-61 and US-65.

## Context
Answers must come from a college's own material with the page shown. Material is
already stored as text per page (US-43). Colleges may use NVIDIA, OpenAI or
Claude keys (US-59), so search cannot depend on one provider.

Measured on PostgreSQL 16 in a small container with synthetic text:

| Test | Result |
|---|---|
| Student's full sentence, all words required | Finds nothing |
| Same question as a few search words, any may match | Finds the right page |
| "Explain that with an example" | Finds nothing |
| Hindi word against an English page | Finds nothing; its English word does |
| 1,000 pages (4 documents of 250), stored search column | 17 ms |
| Same, computed at query time | 502 ms |
| Extra space for the stored column | About 4 KB per page |

## Decision
- **Search:** PostgreSQL full-text search with a stored `tsvector`, limited to
  the shared documents of one course. The best 6 pages are used, up to 24,000 characters.
- **Search words come from a short AI call** that turns the question and the last
  few messages into words in the material's language. This handles follow-ups,
  everyday wording and other languages.
- **Small courses:** when all shared text fits in 24,000 characters, send it all
  and skip the search and the extra call.
- **Answer:** one call returning `{found, answer, citations}`. The server keeps
  only citations to pages it sent. No valid citation means "not found".
- **The whole answer is shown at once,** not word by word, because it can only be
  checked when complete.
- It runs inside the existing API. Each step uses its own short database transaction.

## Alternatives considered
- **Vector search (pgvector):** better with paraphrases. But it needs an
  embedding model, which not every key provides, would send a college's material
  to a second company, and means re-indexing when the model changes.
- **Send every document each time:** simple, but too expensive for long material.
- **Separate chatbot service:** isolates load, but adds a second deployment, a
  second set of tenant checks and shared data. A limit on AI calls is enough now.
- **Word by word streaming:** feels faster, but could show an answer that then
  fails the check.

## Consequences
- Positive: works with every provider; no new infrastructure; tenant rules in one place.
- Negative: usually two AI calls per question; a wait of several seconds.
- Full-text search needs PostgreSQL, and most tests use SQLite. Search tests run
  on PostgreSQL in CI (`PG_TEST_DATABASE_URL`); other tests use a stand-in.
- **Change to vector search if** the right page is found for fewer than 90% of
  the test questions. Only `chat_search` would change.
