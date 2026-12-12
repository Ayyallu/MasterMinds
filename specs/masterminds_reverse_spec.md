# Reverse-Engineered Specification: MasterMinds (Online Exam SaaS)

> Mined from branch `feature/arun-v1` at commit `797b9de` (2026-12-12).
> Every observation cites code. **[FACT]** means the code shows it directly. **[INFERRED]** means a reasonable reading that the code does not state outright.
> Section 7, **Gap register**, is the input for writing user stories.

## 1. Overview

MasterMinds is a multi-tenant online examination platform for schools and colleges. Its roles are:

- A **Super Admin** onboards institutions.
- **Institution Admins** run the academic structure, people, question approval, exam approval and result release.
- **Teachers** author questions and exams for the class groups they are assigned.
- **Students** take exams and see their released results.
- A **Central Academic Reviewer** curates a cross-institution global question library.

AI question generation runs before exams only (mock provider by default, or NVIDIA NIM), and every generated question passes human review.

## 2. Architecture

### Technology stack
- **Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2 async (asyncpg), Alembic (10 migrations, `0001` → `0010_library_reuse`), argon2 password hashing, PyJWT, TOTP.
- **Frontend:** Next.js 15 App Router with TypeScript and client-rendered pages. Tokens are kept in `localStorage` (`frontend/lib/session.ts`). KaTeX renders math.
- **Data:** PostgreSQL in production; SQLite (aiosqlite) in tests.
- **Hosting (staging):** Cloudflare Workers via OpenNext (frontend), Render (API), Neon (Postgres).

### Module structure
```
backend/app/
  main.py            app factory, CORS, lifespan (drains DB pool), router wiring
  config.py          Settings (env-driven); is_development; secret validation
  dependencies.py    get_current_user, role guards, enforce_tenant_scope
  rate_limit.py      in-process sliding-window limiter
  security.py        argon2, JWT, TOTP helpers
  models.py          ~30 tables (identity, academic, questions, exams, attempts, scoring, AI, audit)
  ai/                provider interface: base.py, mock, nvidia.py
  routers/           auth, institutions, academic, people, teacher_assignments,
                     questions, ai, library, exams, attempts, scoring
  services/          one service per domain (auth, admin, provisioning, academic,
                     roster, people, question, document, generation, library,
                     exam, attempt, scoring)
frontend/app/
  /, /forgot-password, /reset-password, /invite, /register-institution
  /admin/{academic,ai,exams,global,institutions,people,questions,registrations,reports,results,settings}
  /student, /student/register, /student/attempts/[id], /student/results/[id]
```

### Request flow
```
Browser (Next.js page) ──fetch + Bearer JWT──▶ FastAPI router
   │                                             │ Depends(get_current_user)
   │                                             │ role guard / enforce_tenant_scope
   │                                             ▼
   │                                        Service (business rules, state machine)
   │                                             │ AsyncSession (SQLAlchemy 2)
   │                                             ▼
   │                                        PostgreSQL
   │                                             │ (pre-exam only)
   └─────────────────────────────────────────── AI provider (mock | NVIDIA NIM)
```

## 3. Observed functional requirements (EARS)

### 3.1 Identity and sessions (`routers/auth.py`, `services/auth_service.py`)
- **OBS-AUTH-001** [FACT] When a user submits valid credentials (an email for staff, or an institution code plus register number for students), the system shall issue a 15-minute JWT access token and a 7-day opaque refresh token. (`config.py:43-44`, `auth.py:39`)
- **OBS-AUTH-002** [FACT] When a refresh token is used, the system shall rotate it. When a refresh token that was already rotated is replayed, the system shall revoke the whole token family. (`auth_service.py:244-330`)
- **OBS-AUTH-003** [FACT] When login attempts for a key exceed 5 in 300 seconds, the system shall reject further attempts. (`config.py:48-49`, `auth.py:49`)
- **OBS-AUTH-004** [FACT] When a user asks for a password reset, the system shall create a 30-minute reset token. Only in development shall it return that token in the response, because email delivery is stubbed. (`auth.py:112-129`)
- **OBS-AUTH-005** [FACT] When a user changes or resets their password, the system shall revoke all of that user's refresh tokens. (`auth_service.py:316,325`)
- **OBS-AUTH-006** [FACT] Where MFA is enabled on an account, the system shall require a TOTP code at login. (`auth_service.py:177`)
- **OBS-AUTH-007** [FACT] When logout is called with `all_sessions=true`, the system shall revoke every refresh token of the user. (`auth.py:96-104`)
- **OBS-AUTH-008** [FACT] While an institution is disabled, its members shall be refused login, refresh and API access. (CLAUDE.md QA hardening; `dependencies.py`)

### 3.2 Tenancy and roles (`dependencies.py`)
- **OBS-TEN-001** [FACT] The system shall derive a user's institution scope on the server and shall reject requests for any institution outside it. (`enforce_tenant_scope`)
- **OBS-TEN-002** [FACT] A Super Admin shall pass the Central Academic Reviewer guard. (`dependencies.py:87-99`)

### 3.3 Institution onboarding (`routers/institutions.py`)
- **OBS-INST-001** [FACT] When a public visitor submits a registration, the system shall store it as `pending` for Super Admin review. (`institutions.py:36`)
- **OBS-INST-002** [FACT] When a Super Admin approves a registration or creates an institution directly, the system shall provision the first Institution Admin and return a temporary password once. (`institutions.py:79-115,188`)
- **OBS-INST-003** [FACT] The system shall accept institution logos only as PNG, JPEG or WebP up to 1 MB, verified by magic bytes, and shall serve a logo only to that institution's members or to a Super Admin. (`institutions.py:243-291`)

### 3.4 Academic structure and people (`academic.py`, `people.py`, `roster_service.py`)
- **OBS-ACAD-001** [FACT] An Institution Admin shall be able to create, list, update and delete academic years, terms, grade levels, departments, courses and class groups. The system shall refuse to delete a row that is still referenced. (`academic.py:59-300`)
- **OBS-ACAD-002** [FACT] When an invitation is created, the system shall give it a 14-day expiry and return its token once. When an expired invitation is accepted, the system shall mark it `expired` and refuse it. (`academic_service.py:245-291`)
- **OBS-ACAD-003** [FACT] When a student self-registers, the system shall create a `pending` membership that an admin must approve or reject. (`academic.py:152`, `people.py:43`)
- **OBS-ACAD-004** [FACT] When a student is transferred, the system shall close the old enrollment and open a new one, keeping the history. (`academic.py:203`)
- **OBS-ACAD-005** [FACT] When a roster CSV is imported, the system shall validate it first (preview) and commit only on a second call. (`academic.py:220`, `roster_service.py`)
- **OBS-ACAD-006** [FACT] When an admin issues an access link, the system shall create a 7-day password-set token for an active member of that institution only. (`people.py:57`, `people_service.py`)

### 3.5 Question bank (`questions.py`, `question_service.py`)
- **OBS-QB-001** [FACT] The system shall support exactly four question types: single MCQ, multi MCQ, true/false and numerical. (`models.py:493-497`)
- **OBS-QB-002** [FACT] When a question is edited, the system shall create a new immutable version that inherits its classification fields. (`questions.py:91`)
- **OBS-QB-003** [FACT] Question versions shall move from draft to in_review to approved or rejected, and only an Institution Admin shall review them. (`questions.py:109-126`)
- **OBS-QB-004** [FACT] Search shall be capped at `MAX_SEARCH_ROWS`. (`question_service.py:291,334`)
- **OBS-QB-005** [FACT] The system shall never serialize answer keys to students. (`question_service.serialize(include_keys=False)`)
- **OBS-QB-006** [FACT] The system shall accept private document uploads up to 10 MiB with a validated type, and shall allow authorized download. (`questions.py:180-203`, `config.py:67-68`)

### 3.6 AI generation and global library (`ai.py`, `library.py`)
- **OBS-AI-001** [FACT] When staff request generation, the system shall validate and deduplicate the candidates and store them as `in_review`. (`generation_service.py`)
- **OBS-AI-002** [FACT] Generation shall be rate limited per user (10 per hour) and capped at a pool size of 50. (`config.py:60-64`, `ai.py:45`)
- **OBS-AI-003** [FACT] When an Institution Admin shares an approved AI-generated question, the system shall create an anonymous detached copy in the global library as `in_review`. A Central Reviewer must approve that copy. (`library.py:33`)
- **OBS-AI-004** [FACT] Only global questions an institution has adopted shall be eligible for that institution's exam pools. (`exam_service._eligible_versions`)

### 3.7 Exams (`exams.py`, `exam_service.py`)
- **OBS-EX-001** [FACT] The system shall enforce the transitions in `ALLOWED_TRANSITIONS`: draft → awaiting_approval → approved → scheduled → live → closed → results_pending → published → archived, with cancelled reachable from draft, awaiting_approval, approved and scheduled. (`exam_service.py:28-49`)
- **OBS-EX-002** [FACT] When an Institution Admin approves an exam, the system shall select a pool of approved questions, check that it is sufficient, block approval on a shortfall with a readable message, and freeze the configuration. (`exam_service.py:329`)
- **OBS-EX-003** [FACT] While an exam is scheduled and the clock passes `start_at`, the system shall treat it as live. After `end_at` it shall treat it as closed. The status is synced whenever an exam is read. (`exam_service.py:124`)
- **OBS-EX-004** [FACT] When an admin closes an exam, the system shall auto-submit attempts still in progress. (`exam_service.py:184`)
- **OBS-EX-005** [FACT] A teacher shall author exams only for class groups they are assigned, and shall not approve, schedule or publish. (`exam_service.py:71`)
- **OBS-EX-006** [FACT] An exam shall target at most one class group. (`models.py:781`)

### 3.8 Attempts (`attempts.py`, `attempt_service.py`)
- **OBS-AT-001** [FACT] When an eligible student (active membership plus enrollment in the exam's class group) starts an exam within its window, the system shall create or resume an attempt with an immutable snapshot, shuffled per student when `randomize` is set. (`attempt_service.py:37-176`)
- **OBS-AT-002** [FACT] The system shall set the attempt deadline to start time plus duration, capped at the exam's `end_at`, and shall auto-submit an expired attempt on its next request. (`attempt_service.py:109`)
- **OBS-AT-003** [FACT] Autosave shall be idempotent per question and shall lock the attempt row. Submit shall be idempotent. Start shall take an advisory lock. (`attempt_service.py:177-288`)
- **OBS-AT-004** [FACT] When an autosave fails, the student UI shall show "Save failed". (`student/attempts/[attemptId]/page.tsx:178-179,288`)

### 3.9 Scoring and results (`scoring.py`, `scoring_service.py`)
- **OBS-SC-001** [FACT] The system shall score deterministically from the frozen snapshot: exact match for single and true/false, all-or-nothing for multi, absolute tolerance for numerical. Negative marking applies only when enabled, and the score is floored at 0. (`scoring_service.py:37-155`)
- **OBS-SC-002** [FACT] The system shall allow publishing results only when the exam is closed or results_pending. After publishing, it shall refuse re-scoring. (`scoring_service.py:193-213`)
- **OBS-SC-003** [FACT] When a score is corrected, the system shall require a reason, keep the result within 0 to total, and append to the score history. (`scoring_service.py:221`)
- **OBS-SC-004** [FACT] Students shall see only their own per-question outcome (never the correct answers) and only after publishing. (`scoring_service.py:266-273`)
- **OBS-SC-005** [FACT] Reports shall be scoped by role (admin all, teacher assigned classes, Super Admin audited) and exportable as CSV. (`scoring.py:104-167`)

## 4. Non-functional observations

### Security
- argon2 password hashing; the minimum password length is 8 with no other rules. (`schemas.py:52,57`)
- JWT HS256. The app refuses to start outside development with the default secret. (`config.py`)
- CORS allows one explicit origin. (`main.py:63`)
- **No security headers** (CSP, HSTS, X-Frame-Options) on the API or the frontend. Nothing was found in `main.py`, `next.config.*` or a middleware file.
- Access and refresh tokens live in `localStorage`, so they are exposed to XSS. KaTeX runs with `trust:false`, which limits one XSS vector. [INFERRED risk]
- Audit events are written to `audit_events` (`models.py:1038`), but **no endpoint reads them**.

### Performance and scale
- The rate limiter is an **in-process dict** (`rate_limit.py:15`). Limits reset on restart and are not shared across instances.
- AI generation is **synchronous** inside the request (5 questions per call, 4 calls concurrently). There is no job queue.
- **List endpoints have no pagination** (`list_members`, `list_exams`); only question search is capped.
- Exam status changes on read (`sync_time_status`), not on a schedule, so nothing happens at `end_at` until someone reads the exam.

### Error handling
| Code | Condition |
|------|-----------|
| 401 | Missing or invalid token; the frontend clears tokens only on 401 |
| 403 | Wrong role or tenant |
| 404 | Resource missing or outside the tenant |
| 409 | Illegal transition, in-use delete, duplicate assignment, pool shortfall, publish before close |
| 422 | Pydantic validation (for example an unknown time zone) |
| 503 | AI provider selected but not configured |

## 5. Inferred acceptance criteria (samples)

- **AC-001 Publish gate.** Given an exam that is live, when an admin publishes results, then the system returns 409 and students still see nothing.
- **AC-002 Replay detection.** Given a refresh token that was already rotated, when it is replayed, then every token in its family is revoked and the next refresh returns 401.
- **AC-003 Deadline.** Given an attempt whose deadline has passed, when the student calls any attempt endpoint, then the attempt is submitted with the answers already saved.
- **AC-004 Tenant isolation.** Given a teacher of institution A, when they request any `/institutions/B/...` resource, then the system returns 403 or 404.
- **AC-005 Sufficiency.** Given a blueprint that needs 5 hard numerical questions while only 2 are approved, when an admin approves the exam, then approval is refused with "needs 5, only 2 approved".

## 6. Uncertainties and questions

- [ ] **`result_release_rule = after_close`** is stored but **never read**. Should results publish automatically at close?
- [ ] **`late_entry_minutes`** is stored but **never enforced**: students can start at any time inside the window. What was it meant to do?
- [ ] **cancelled and archived** are legal transitions, but **no endpoint performs them**. Are cancellation and archiving wanted?
- [ ] Is MFA meant to be **mandatory** for Super Admin? Today it is optional (enforced only when enabled), and there is no recovery code or disable path.
- [ ] **Documents** can be uploaded and downloaded through the API, but **no UI uses them** and AI generation does not read them. What is their purpose? Possibly syllabus-grounded generation.
- [ ] Invitations expire after 14 days, but they **cannot be listed, revoked or re-sent**.
- [ ] Is one class group per exam a deliberate limit? For example, a whole-grade exam across sections is not possible.
- [ ] When will email delivery be built? Five flows currently depend on the admin handing over links.

## 7. Gap register (input for stories)

Severity: **H** = blocks a real launch or breaks a stated promise; **M** = a significant capability or operations gap; **L** = polish.

| ID | Area | Gap (evidence) | Who feels it | Sev |
|----|------|----------------|--------------|-----|
| G-01 | Results | `after_close` release rule is never enforced (`models.py:753`; no other reference) | Admin, Student | H |
| G-02 | Exams | No cancel or archive endpoint, although the state machine allows both (`exam_service.py:28-49`; route list) | Admin | H |
| G-03 | Exams | `late_entry_minutes` is saved but ignored (`exam_service.py:229`; `attempt_service._available`) | Admin, Student | M |
| G-04 | Comms | No email delivery: resets, invites, access links and temporary passwords are all handed over manually (`auth.py:121`, `people.py:63`, `institutions.py:107`, `academic.py:146`) | Everyone | H |
| G-05 | Security | MFA is optional for Super Admin, with no recovery codes or reset path (`auth_service.py:177`) | Super Admin | H |
| G-06 | Security | No security headers (CSP, HSTS, frame-ancestors); tokens kept in `localStorage` | Platform | M |
| G-07 | Ops | Rate limiter is per process and in memory (`rate_limit.py:15`) | Platform | M |
| G-08 | Audit | Audit events are written but cannot be viewed or exported (no router reads `AuditEvent`) | Admin, Super Admin | M |
| G-09 | Results | Score correction has an API (`scoring.py:65`) but no UI | Admin | M |
| G-10 | Analytics | No item analysis (difficulty or discrimination per question) and no class or topic performance trends | Teacher, Admin | M |
| G-11 | Questions | Only 4 objective types: no short answer or essay, and no manual grading flow (`models.py:493`) | Teacher | M |
| G-12 | Questions | No images or diagrams in questions or options (no media field on `QuestionVersion`) | Teacher, Student | M |
| G-13 | Questions | No way to retire or archive a question; the bank only grows | Teacher, Admin | L |
| G-14 | Questions | Manual question form has no Subject, Grade or Topics fields, so library matching skips manual questions (screen guide, known gap 1) | Teacher | M |
| G-15 | Exams | Blueprint UI has no topic rules; type, difficulty and count only (known gap 2) | Teacher | M |
| G-16 | Exams | One class group per exam (`models.py:781`) | Admin | M |
| G-17 | Delivery | No accommodations: no extra time per student and no per-student window (no field in models) | Student, Admin | M |
| G-18 | Delivery | No integrity signals: no tab-switch or focus-loss logging, no IP or device record | Admin | M |
| G-19 | Delivery | Failed autosave is retried only when the student edits again; no automatic retry or offline queue (`page.tsx:160-183`) | Student | H |
| G-20 | Delivery | Exam status changes only when the exam is read, not by a scheduler (`sync_time_status`) | Admin | L |
| G-21 | Student | No change-password or profile screen in the student portal (`password/change` is used only by `/admin/settings`) | Student | M |
| G-22 | People | Invitations cannot be listed, revoked or re-sent (`academic_service.py:245-291`) | Admin | L |
| G-23 | Documents | Uploads have no UI and are not used by AI generation (`/documents` is never called from the frontend) | Teacher | L |
| G-24 | Scale | No pagination on member or exam lists | Admin | L |
| G-25 | AI | Generation runs synchronously in the request, with no background jobs or progress | Teacher | M |
| G-26 | Global library | Not in the menu for Institution Admins and Teachers; reached only by typing the address (known gap 4) | Teacher, Admin | L |
| G-27 | Security | Password policy is length 8 only, with no breached-password check (`schemas.py:52`) | Platform | L |

## 8. Recommendations (in priority order)

1. **Launch blockers:**
   - G-04: email delivery (one transport, five templates).
   - G-01: enforce `after_close`.
   - G-02: cancel and archive actions.
   - G-19: automatic autosave retry with a local queue.
   - G-05: mandatory MFA with recovery codes for Super Admin.
2. **Trust and operations:**
   - G-06: security headers; consider httpOnly refresh cookies.
   - G-07: a shared rate-limit store (Postgres or Redis).
   - G-08: an audit log viewer.
   - G-09: a score correction UI.
   - G-20: a lightweight scheduler for status and auto-publish.
3. **Teaching value:**
   - G-10: item analysis.
   - G-14 and G-15: classification fields and topic rules in the UI.
   - G-12: images in questions.
   - G-17: accommodations.
   - G-16: multi-class exams.
4. **Bigger bets:**
   - G-11: subjective questions with manual grading.
   - G-18: integrity signals.
   - G-25: background AI jobs.
   - G-23: generation grounded in uploaded documents.
