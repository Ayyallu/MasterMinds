# College AI chatbot: story review and design

> US-61 (switch, sharing, search column), the US-62 exam lock and the US-63 limits with
> "Try it" and the usage report built 2026-12-24.
> Since 2026-12-27 the Super Admin turns the chatbot on per college (off by default).
> Step 3, the student screen (US-60), built the same day. US-64 and US-65 (steps 5 and 6)
> built 2026-12-24 as well. Next: the real model test, then the pilot (step 4).
>
> Status: **step 0 built** 2026-12-24 (answering engine and test set, not yet run
> with a real AI). Students get it only once the Super Admin and then the College Admin turn it on. Covers US-60 to US-65 in
> `specs/masterminds_college_user_stories.md` (Epic M).
> Decisions: ADR-0005 (answers and search), ADR-0006 (exam lock), ADR-0007 (cost).

## 1. Result in short

Build it **inside the existing API and database**. No new service, queue or
vector database. For each question the server checks the exam lock and the
limits, finds the best pages in the material faculty shared, asks the AI to
answer from those pages only, checks the cited pages, then shows the answer.

US-60 to US-63 ship together. US-64 follows. US-65 needs its own document
upload and comes last.

## 2. Story review

The stories are sound, but the review found these gaps. The stories have been
updated for each one.

| # | Severity | Story | Gap | Change |
|---|----------|-------|-----|--------|
| 1 | High | US-62 | Only *sending* a question was locked. A student could collect answers before the exam and read them during it. | Old chats are locked too. |
| 2 | High | US-62 | A student who belongs to two colleges could use the other college's chatbot. | The lock looks at the student's exams in every college. |
| 3 | High | US-63 | With a college's own AI key no rupee cost is known (US-59), so a rupee limit does nothing. | Own-key colleges get a monthly limit in questions. |
| 4 | High | US-63 | The model that writes questions is too expensive for chat (section 8). | A separate, cheaper chat model can be chosen. |
| 5 | Medium | US-62 | Some exams have a window of several days. Everything would be locked for all of it. | Two levels: the exam's course for the whole window, everything during the student's own attempt. |
| 6 | Medium | US-60 | Students may ask in Hindi, Urdu or Spanish while the material is in English. | Answers follow the student's language; search handles the difference. |
| 7 | Medium | US-61 | Syllabus files belong to a **course**, not a section. Sharing one shows it to students of every section of that course. | Stated in the story and on the share button. |
| 8 | Medium | US-61 | A file uploaded to generate questions may contain a question bank. | Faculty confirm the file has no exam questions before sharing. |
| 9 | Medium | US-64 | A correction reached only the student who reported it, so others were still misled. | Faculty can add the correction to the course material. |
| 10 | Low | US-64 | "Without my name" does not hide a student who writes their name in the question. | The report form shows exactly what will be sent. |
| 11 | Low | US-60 | A student in distress would get "not in the course material". | Such messages get a fixed reply with the college's contact details. |

## 3. Requirements

**Functional:** ask and follow up per course; cited answers; on/off per college;
share per document; exam lock; limits and usage; report and correct; delete.

**Quality targets**

| Area | Target |
|------|--------|
| Tenant isolation | Material and chats never cross colleges; tested in both directions |
| Exam safety | No answer and no old chat readable while locked; decided on the server clock |
| Answer time | 95% within 15 seconds, hard stop at 45 seconds |
| Grounding | On a test set of 50 questions: at least 90% of answerable ones get the right page, and at least 95% of unanswerable ones are declined |
| Exams come first | Exam autosave stays under the 300 ms target (US-55) while chat is at its limit |
| Privacy | No name, roll number or email sent to the AI; no chat text in logs, audit or error reports |
| Retention | Chats deleted after 90 days without activity |
| Scale | 20 colleges, 20,000 students (assumption A4); up to 1,000 shared pages per course |

## 4. Architecture

```mermaid
graph TD
    S["Student browser"] --> P["Next.js proxy /api"]
    F["Faculty / College Admin"] --> P
    P --> R["routers/chat.py"]
    subgraph API["Existing FastAPI app"]
        R --> C["chat_service<br/>one question, start to finish"]
        C --> L["chat_lock_service<br/>exam lock"]
        C --> Q["chat_limits<br/>daily limit, budget"]
        C --> T["chat_search<br/>find pages"]
        C --> A["ai/answering<br/>rewrite, answer, check citations"]
        J["Scheduler tick"] --> X["purge old chats,<br/>release stuck questions"]
    end
    L --> DB[("PostgreSQL")]
    Q --> DB
    T --> DB
    C --> DB
    X --> DB
    A --> K["ai_key_service<br/>college key or platform key"]
    K --> AI["NVIDIA / OpenAI / Claude"]
```

Reused as is: key choice (US-59), document text and pages (US-43), budget row
and lock (US-37), rate limiter (US-07), scheduler (US-20), `MathText`.

Not given to the chat code at all: question bank, exams' content, marks and
student records. `chat_search` reads the course's shared documents and published corrections, nothing else.

## 5. What happens to one question

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant D as PostgreSQL
    participant M as AI provider
    B->>A: question + client_id
    A->>D: member, registered, chatbot on, not locked
    A->>D: save as pending, count it, reserve cost
    Note over A,D: commit, database connection released
    A->>M: turn the question into search words
    A->>D: best 6 shared pages
    A->>M: answer from these pages only
    M-->>A: answer, cited pages
    A->>A: check the citations
    A->>D: check the exam lock again
    A->>D: save answer, replace reserved cost with actual
    A-->>B: answer with document and page
```

1. **Save first.** The question is stored before the AI is called. The browser
   sends a `client_id`, so pressing Send twice gives one question and one charge.
2. **No database connection is held while the AI works.** The pool is 5 per
   worker by default, and exams share it.
3. **Second lock check.** An exam may start while the answer is being written.
   The answer is then saved but not shown until the lock ends.
4. **Not found.** If no page matches, or the AI says the pages do not cover it,
   the student sees "I could not find this in the course material".

## 6. Data

```mermaid
erDiagram
    institutions ||--o| chat_settings : has
    chat_threads ||--o{ chat_turns : contains
    chat_turns ||--o| chat_reports : "may have"
    courses ||--o{ chat_threads : about
    documents ||--o{ document_sections : contains
```

| Table | Main columns |
|-------|--------------|
| `chat_settings` (one per college) | `enabled` (default off), `daily_limit` (20), `budget_percent` (30), `monthly_questions` (own-key limit, 2,000), `updated_by` |
| `chat_threads` | `institution_id`, `user_id`, `course_id`, `last_activity_at` |
| `chat_turns` | `thread_id`, `user_id`, `client_id` (unique per student), `question`, `status` (pending / answered / not_found / distress / declined / failed), `answer`, `sources` (title, page), `created_at`. Money is in `chat_charges` |
| `chat_charges` | One question's place in the limits: `user_id`, `course_id`, `day`, `month`, `status` (pending / done / failed), provider, model, `reserved_inr`, `cost_inr`. No text; deleted after 7 days. `chat_turns` (US-60) does not need its own money columns. |
| `chat_usage` | `institution_id`, `month`, `course_id`, `questions`, `cost_inr`. No student. Survives when chats are deleted. |
| `chat_reports` (US-64) | copy of question, answer and sources, `reason`, `correction`, `document_id` (when added to the course material). Reporter id is stored, never returned to staff or audited. Deleted after 180 days. |

Changes to existing tables:
- `documents`: `for_college` (US-65: about the college, not a course).
- `chat_threads`, `chat_charges`, `chat_usage`: no `course_id` means the college itself (US-65).
- `documents`: `shared_with_students` (default false), `shared_at`, `shared_by_user_id`.
- `document_sections`: a stored `search` column (`tsvector`), migration only.
- `ai_monthly_spend`: `chat_spent_inr`, `chat_reserved_inr` (part of the existing totals).
- `ai_provider_keys`: `chat_model` (empty means the same model as question generation).

## 7. API

| Method and path | Who |
|---|---|
| `GET /student/chat?institution_id=` (on/off, courses, questions left, lock) | Student |
| `GET /student/chat/threads`, `GET /student/chat/threads/{id}` | Own chats; refused while locked |
| `POST /student/chat/ask` `{institution_id, course_id, thread_id?, client_id, question}` | Student; question up to 1,000 characters |
| `DELETE /student/chat/threads/{id}` | Own chats |
| `POST /student/chat/turns/{id}/report` | Own chats (US-64) |
| `GET/PUT /institutions/{id}/chat/settings` | College Admin |
| `PUT /institutions/{id}/courses/{cid}/syllabus/{did}/sharing` | College Admin, the course's HoD and faculty |
| `POST /institutions/{id}/courses/{cid}/chat/try` | Same people; not saved, counted against the budget |
| `GET /institutions/{id}/chat/reports`, `POST .../{rid}/correct`, `POST .../{rid}/course-material` | College Admin, the course's HoD and faculty (US-64); about the college: College Admin only (US-81) |
| `GET/POST /institutions/{id}/chat/documents`, `PUT/DELETE .../{did}`, `POST /institutions/{id}/chat/try` | College Admin (US-65) |

Refusals: 404 for anything not yours, 409 with `locked_until` during an exam,
429 for the daily limit, 403 for the monthly limit, 503 when the AI fails or is busy.

## 8. Cost

Assumptions: 8,600 input and 860 output tokens per question (both calls), list
prices, and **₹90 to the dollar (assumed, update before use)**.

| Chat model | About per question | Questions for ₹1,000 |
|---|---|---|
| Claude Opus 5.6 ($4 / $20 per million tokens) | ₹4.60 | 215 |
| Claude Sonnet 5.6 ($2 / $10) | ₹2.30 | 430 |
| Claude Haiku 5.5 ($0.10 / $0.50) | ₹0.12 | 8,500 |

₹1,000 is the default monthly AI budget of a college. With the main model, one
class of 60 students asking four questions each would use all of it. So the
chat model is chosen separately, and the test set in section 10 decides whether
the cheaper model is good enough. NVIDIA and OpenAI models need the same check.

## 9. Failures and security

| Problem | What happens |
|---|---|
| AI times out or fails | Marked failed, reservation released, not counted against the daily limit; "Try again" reuses the same question |
| Server restarts mid-answer | The scheduler marks questions pending for over 5 minutes as failed and releases the money |
| Many students at once | At most 20 AI calls per server process; beyond that "busy, try again" (503). Exams keep their capacity. |
| Chat harms exams or cost | The Super Admin can turn it off per college, and `CHAT_ENABLED=false` for everyone; each College Admin has their own switch |
| Text in a document or question tries to give the AI orders | Both are marked as data. The AI has no tools, no secrets and no other data, so the worst case is a bad answer. |
| AI cites a page it was not given | That citation is dropped; with none left the reply becomes "not found" |
| Answer contains links or HTML | Shown as plain text and math only |
| A document is unshared | Not used for new answers. Old answers keep their text until deleted. |

**Privacy:** questions go to an outside AI company, possibly in another country.
Students see this before their first question. With a college's own key, the
college's contract applies. Ask a lawyer to check this against Indian data
protection law before release.

## 10. Build plan

| Step | Content | Stories |
|---|---|---|
| 0 | Test set (50 questions, synthetic syllabus) and a script that scores search, answers and model choice. **Stop here if the targets in section 3 are missed.** | - |
| 1 | Migration, settings, sharing, "Try it" for faculty | US-61 |
| 2 | Lock and limits, with tests, before any student screen exists | US-62, US-63 |
| 3 | Student chat screen (phone first), usage report, load test with a live exam | US-60 |
| 4 | Pilot with one college and one course | - |
| 5 | Reports and corrections | US-64 |
| 6 | College information | US-65 |

Must have tests: isolation in both directions, the lock (own attempt, extra
time, second college, exam starting mid-answer, old chats), parallel questions
against the last rupee of budget, double send, and no personal data in the AI request.

### Exam saves while the chatbot is full (step 3)

Measured 2026-12-24 on one 4-core machine (load generator included): 2 API
processes, PostgreSQL 16, 300 students in a live exam sending 67 answers a second
(what 1,000 students send at one save per 15 seconds), 60 other students asking
without pause, a simulated AI that takes 6 seconds, 300 pages of material.

| Exam autosave | Median | 95% | 99% | Errors |
|---|---|---|---|---|
| No chat | 13 ms | 15 ms | 18 ms | 0 |
| Chat at its limit | 17 ms | 109 ms | 294 ms | 0 |

Within the 300 ms target. It was a short run (18 seconds each), so repeat it on
the real servers with US-55.

### Running step 0

The test set is `backend/evals/chatbot.json`: 28 pages of synthetic notes and 50
questions (36 answerable, 14 not; 6 are in Hindi, Urdu or Spanish and 3 are
follow-ups). It needs a PostgreSQL database but only uses temporary tables. From `backend/`:

```bash
python -m scripts.eval_chatbot --search-only
```

```bash
python -m scripts.eval_chatbot --provider claude --model claude-haiku-5-5 --input-price 0.10 --output-price 0.50
```

The second command makes up to 100 paid requests and asks for the key at a
hidden prompt. Results with every answer go to `backend/var/evals/` (not committed).

| Date | Test | Right page | Declined | Result |
|---|---|---|---|---|
| 2026-12-24 | Search only, no AI | 75% | - | Misses other languages, follow-ups and everyday wording, as expected |

28 pages is a small library. Repeat the test on a real course before the pilot.

## 11. Risks

| Risk | Likelihood | Response |
|---|---|---|
| Colleges do not want it | Unknown; none has asked | Show US-60 in pilot talks before step 1 |
| Confident wrong answers | Medium | Shared pages only, checked citations, reports (US-64) |
| Students use other AI tools in exams | High | Outside this design; US-18 records leaving the tab |
| Scanned PDFs have no text | Medium | They cannot be shared until uploaded as text; shown on the share button |
| Search text fills the database | Low | About 4 KB more per page measured; watch the database plan's limit |

## 12. Decisions for the owner

1. Is a chatbot wanted by at least one pilot college?
2. Two-level exam lock (recommended), or everything locked for the whole window?
3. Chat's share of the AI budget: 30% proposed.
4. Which chat model, after step 0.
