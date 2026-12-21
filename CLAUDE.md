# MasterMinds — Online Exam SaaS

## Approach
- Read existing files before writing. Don't re-read unless changed.
- Thorough in reasoning, concise in output.
- Skip files over 100KB unless required.
- No sycophantic openers or closing fluff.
- No emojis or em-dashes.
- Do not guess APIs, versions, flags, commit SHAs, or package names. Verify by reading code or docs before asserting.

Multi-tenant online examination platform for schools and colleges.

## Status
- **Phase 1 (foundation):** implemented — backend + frontend skeleton, health check, empty baseline migration.
- **Phase 1.1 (hardening):** implemented — CORS guard, bounded health probe, resilient frontend polling.
- **Phase 2 (auth, sessions, tenant security):** implemented — identity, roles, institution memberships, argon2 password hashing, JWT access + rotating refresh tokens with replay detection, login rate limiting, password reset (email stubbed) and change, TOTP MFA for Super Admin, server-side tenant isolation, audit events. Migration `0002_auth`.
- **Phase 3 (institution & academic admin):** implemented — Super Admin reviews/approves/rejects institution registrations and provisions Institution Admins; academic structure (academic years, terms, grade levels, departments, courses, class groups); invitations + student self-registration (pending until admin approval); teacher assignments; enrollments with preserved history (transfer closes the old row); tenant-scoped retryable CSV roster import with preview + error report; audit events; a minimal admin UI at `/admin`. Migration `0003_academic`.
- **Phase 4 (syllabus & question bank):** implemented — syllabus topics + learning objectives; institution-private questions with **immutable versions** (editing creates a new version); 4 launch types (single MCQ, multi-select MCQ, true/false, numerical) with type-specific validation; per-version review status (draft → in_review → approved/rejected), only approved versions selectable later; **answer keys never exposed to students** (staff-only endpoints + a student-safe serializer); search/filter by curriculum/grade/term/topic/objective/type/difficulty; private document uploads stored on the filesystem (`backend/var/uploads`, git-ignored) with validated type/size and authorized download. Migration `0004_questionbank`.
- **Phase 5 (AI generation & global library):** implemented — provider-independent interface (`app/ai/`) with a deterministic **mock** provider (default/tests) and an **NVIDIA NIM** adapter (inert until `NVIDIA_API_KEY` set); pre-exam generation only (never during a live exam); every candidate validated + deduped before storing as `in_review`; **dual review gates** (Institution Admin for private AI questions; Central Academic Reviewer for the global shared library); cross-institution reuse only via approved global questions (private never shared); cost controls (per-user rate limit, pool-size cap, bounded retries, idempotency key); usage/cost metadata recorded, secrets/full prompts never logged; no student PII sent to the provider. Migration `0005_ai`.
- **Phase 6 (exam authoring, blueprint & approval):** implemented — explicit exam lifecycle state machine with server-enforced transitions (draft → awaiting_approval → approved → scheduled → … → archived, + cancelled); teachers draft/edit/submit only within **assigned** class groups and **cannot approve/schedule/publish**; Institution Admin approval **freezes** config, selects an approved question pool (private + approved global, institution-first) with a **pool-sufficiency** check that blocks on shortfall; only approved question versions are pinned; material change after approval requires **reopen → re-approval**; timezone-aware scheduling stored in UTC; staff preview with **no answer keys**; audit events. Migration `0006_exams`.
- **Phase 7 (student delivery & reliable attempts):** implemented — immutable per-attempt snapshot (pinned question version ids + per-student question/option shuffle, marks, marking rules); server-authoritative timing with auto-submit at expiry; disconnect→resume on the same snapshot; idempotent autosave (per-question row + monotonic `answer_version`); idempotent submit (no duplicate submissions/score changes); attempt-limit enforcement; eligibility by active membership + enrollment; answer keys never returned to students. Migration `0007_attempts`.
- **Phase 8 (scoring, result release & reporting):** implemented — deterministic scoring from the frozen attempt snapshot (single/true-false exact; multi-select all-or-nothing; numerical with absolute tolerance; negative marking off unless the snapshot enabled it; final score floored at 0); reproducible re-scoring with `score_version` + append-only `score_history`; results hidden until Institution Admin publishes (respecting `manual`/`after_close` release rule); re-score blocked after publish — corrections go through an audited, reason-required path; role/tenant-scoped reports (admin full, teacher only assigned classes, student only own released result, Super Admin audited cross-tenant) with CSV export; explicit **semester census-date** enrollment rule. No billing. Migration `0008_scoring`.
- **Phase 9 (full-system verification & hardening):** completed — end-to-end journeys for two synthetic institutions, cross-tenant negative sweep, reliability (concurrent/duplicate submit, expiry), clean-migration-from-scratch + backup/restore on throwaway DBs, index review, accessibility pass. Safe fixes applied: bounded question search (`MAX_SEARCH_ROWS`), tidied `verify_password`, aria-labels on admin inputs. Findings in `docs/PHASE9_FINDINGS.md`. No new migration.
- **Phase 10 (production deployment preparation):** completed (preparation phase). Since then a staging deployment exists: frontend on Cloudflare Workers (OpenNext), backend on Render, Postgres on Neon. Pinned, non-root Dockerfiles for backend + frontend (Next standalone output); `.dockerignore`s; CI workflow (`.github/workflows/ci.yml`) running migrations-from-clean + backend tests + frontend typecheck/lint/build; graceful-shutdown lifespan (drains the DB pool); configurable connection-pool sizing; migrations defined as a release step (never at startup). Full runbook incl. AWS-vs-Azure comparison, security, data/privacy, RPO/RTO, staging checklist and rollback in `docs/PHASE10_DEPLOYMENT.md`. No provider assumed, no resources created, no cost estimates until provider+region approved. No new migration.

- **Phase 11 (cross-institution question reuse):** implemented — reduces AI usage by reusing approved questions across institutions. Question versions carry an institution-independent classification (`subject`, `grade_label`, `topics_key`, normalized lower-case). Institution Admin may **opt in per question** to share an **approved, AI-generated** private question: an **anonymous, detached copy** goes to the global library as `in_review` and needs **Central Academic Reviewer** approval (blocked while the question is in an approved/scheduled/live exam; identical text not duplicated). Before generating, staff get a **library-first** check (`/library/matches`) and can **adopt** matching approved global questions so only the shortfall is generated. **Only adopted global questions are eligible for an institution's exam pools** (previously any approved global question could fill a pool regardless of subject); adoptions may map onto the adopter's own topic. Migration `0010_library_reuse`.

- **Latest migration:** `0023_course_outcomes` (US-42).

**All phases (1 → 11) are implemented and verified.**

## College data model migration (US-34)
- Product is for colleges/universities (`specs/masterminds_college_user_stories.md`, ADRs in `docs/adr/`). Migration `0014_college_model` adds `programmes`, `programme_courses`, `batches`, `sections`, `course_offerings`, `offering_sections`, `offering_faculty`, `course_registrations`, `student_profiles`; `courses.credits/course_type/regulation`; `exams.course_offering_id/exam_type/weightage`. Downgrade drops only these.
- `app/college_backfill.py`: `sync(conn)` maps the old model per ADR-0001 (one legacy programme `_LEGACY` per college; batch per grade level + "Unassigned year"; each class group → section + course offering; enrolments → registrations; teacher assignments → offering faculty; exam offering from its class group; student profile from latest active enrolment, `legacy_derived`). Rows are matched on `legacy_*` ids, so it is idempotent and re-runnable; old tables are only read; admin edits in the new model (non-legacy offerings, non-derived profiles, manually added faculty) are kept. `verify(conn)` reports ids only, never names/emails.
- Exams switched to offerings in US-32 (old class-group rules kept as a fallback). Releases must re-run the sync: `python -m scripts.verify_college_migration --sync` (without `--sync` it only verifies; exit 1 on problems). Tests: `tests/test_college_backfill.py`.
- UI wording: Teacher → Faculty, Class group → Section, Grade level → Year of study; "School" type is shown only for existing records. API paths/fields keep their old names.

## Programmes (US-28)
- `app/services/programme_service.py` + `app/routers/programmes.py`: `GET /institutions/{id}/programmes` (staff; `?department_id=`), `POST`, `PUT /{pid}`, `DELETE /{pid}` (admin). Body `ProgrammeIn`: department (required, same college), name, code (trimmed, upper-cased, unique per college case-insensitively → 409 "A programme with this code already exists"; `_` prefix reserved), level ug/pg/diploma/phd, semesters 1–12, regulation. Response adds `department_name`, `semester_list`, batch/course/student counts.
- Delete refused (409, names what still uses it) when batches, courses or student profiles reference the programme; reducing semesters below a placed course or a batch's current semester is refused. The migrated `_LEGACY` programme is read-only. Audit `programme.created/updated/deleted`.
- UI: Academic structure → Programmes tab (`CrudSection` gained `nounPlural`, `isReadOnly`, `readOnlyNote`). Tests: `tests/test_programmes.py`, `frontend/e2e/test_programmes.py`. No migration.

## Course catalogue (US-29)
- Courses carry `credits` (0–40, whole or half), `course_type` (theory/lab/project/elective) and `regulation` via the existing `/courses` CRUD. A code is unique per regulation in a college, case-insensitive (`academic_service.check_course_code` → 409 "This course code already exists for this regulation"); migration `0015_course_catalogue` replaces `uq_course_code` with the unique index `uq_course_code_regulation` on (institution_id, code, coalesce(regulation,'')). Its downgrade fails if a code now exists under two regulations.
- Placements (`programme_courses`): `GET/POST /institutions/{id}/programmes/{pid}/courses` (`?semester=`; POST takes `semester` plus either `course_id` to link a shared course or `new_course`), `PUT …/courses/{placement_id}` (move semester), `DELETE` (unlink only; the course stays). Semester must be within the programme; one placement per course per programme; legacy programme refused. Audit `programme.course_added/moved/removed`.
- UI: Programmes tab → "Courses by semester". Tests: `tests/test_course_catalogue.py`, `frontend/e2e/test_course_catalogue.py`.

## Batches, sections and student records (US-30)
- `app/services/cohort_service.py` + `app/routers/cohorts.py` under `/institutions/{id}`: `GET/POST /batches` (`?programme_id=`; POST takes programme, name, years, `current_semester`, `sections: ["A","B"]`), `PUT/DELETE /batches/{bid}`, `POST /batches/{bid}/sections`, `PUT/DELETE /batches/{bid}/sections/{sid}`, `POST /batches/{bid}/promote` (`{from_semester}` must equal the batch's semester, so a repeat is a 409; refused in the final semester; moves only students in that semester, never touches registrations/results; audit `batch.promoted`). Names are unique per programme/batch, case-insensitive. Deleting a batch/section with students or course offerings is refused. Migrated (legacy-programme) batches are read-only.
- Students: roll number = `institution_memberships.register_number`; programme/batch/section/semester live in `student_profiles` (`legacy_derived=False` once an admin sets them, so the US-34 sync leaves them alone). `GET /students` (admin; filters programme/batch/section/semester/q, 50 per page). `POST /students/import` (`{csv_text, commit}`; columns roll_number, full_name, email, programme_code, batch, section, current_semester, with aliases): valid rows create or update the student even when other rows fail; invalid rows are reported with a reason. Staff roll numbers, emails owned by another account and a changed email for an existing student are refused. Batches/sections must already exist. Audit `students.imported`.
- UI: Academic structure → "Batches & sections" (the old class-group tab is now "Sections (old)"); People → "Student records" (`components/Cohorts.tsx`). Tests: `tests/test_cohorts.py`, `frontend/e2e/test_cohorts.py`. No migration.

## Course offerings and registrations (US-31)
- `app/services/offering_service.py` + `app/routers/offerings.py` under `/institutions/{id}/offerings`: `GET` (staff; faculty only see offerings they teach, admins all or `?mine=true`; filters `term_id`, `course_id`), `POST` (admin: course, term, `registration_mode` `section`|`selected`, `section_ids` ≥1, `faculty_user_ids`, optional name), `GET/PUT/DELETE /{oid}` (detail adds registered `students`; faculty get 404 for others), `GET /{oid}/eligible-students`, `POST /{oid}/registrations` (`student_user_ids`, must be in the offering's sections), `POST /{oid}/registrations/sync-sections` (section mode: registers students who joined later), `DELETE /{oid}/registrations/{student_user_id}`.
- `section` mode registers every active student whose profile is in the sections; `selected` (electives) registers only chosen ones. A section can have only one offering of a course per term (409). Removing a section or dropping a student sets the registration to `inactive` with `ended_at` (history kept). Faculty must be active teachers/admins of the college. Offerings with exams cannot be deleted. Migrated offerings (`legacy_class_group_id`) are read-only. Audit `offering.created/updated/registered/unregistered/deleted`.
- Migration `0016_offering_registration_mode` adds `course_offerings.registration_mode` (default `section`) and index `(student_user_id, status)` on registrations. HoD scope (ADR-0001) is not built yet.
- UI: `/admin/courses` (nav Assessment → Courses). Tests: `tests/test_offerings.py`, `frontend/e2e/test_courses.py`.

## Exams on course offerings (US-32, replaces US-16)
- Exams take `course_offering_id`, `exam_type` (CIA-1, CIA-2, Mid-semester, End-semester, Quiz, Practical) and `weightage` (0 to 100, two decimals; required with a type → 422 "Enter a weightage between 0 and 100"; an offering without a type → "Choose an exam type"). The exam's `course_id`/`term_id` come from the offering. A payload with only `class_group_id` (old clients) is linked to that group's migrated offering. `ExamOut` adds `course_offering_id`, `offering_name`, `exam_type`, `weightage`. Columns came with 0014; no new migration.
- `app/services/exam_audience.py` is the single rule: students see/start an exam when they hold an active registration in its offering (fallback for migrated exams: active enrolment in the old class group); faculty author, list and report when they are in `offering_faculty` (fallback: teacher assignment on the old class group). Faculty editing must teach both the old and the new offering.
- The release that ships this should still run `python -m scripts.verify_college_migration --sync`.
- UI: ExamForm picks a course offering (faculty see only theirs), exam type and weightage; exam list/detail show them. Tests: `tests/test_exam_offerings.py`, `frontend/e2e/test_faculty_exam_flow.py`.

## One sign-in page (US-47)
- `/login` (`app/login/page.tsx`, `components/LoginForm.tsx`, which replaced `StaffLogin`) is the only sign-in form: "Email or roll number" plus password. Anything without `@` is a roll number and needs a college (US-48 below). The Super Admin MFA / recovery-code step is unchanged.
- After sign-in it goes to `?next=` when that is a same-origin app path (`lib/loginRedirect.safeNext` rejects `//host`, `/\`, `/login`, `/api/`), otherwise students to `/student` and everyone else to `/admin`. Signed-out `/admin/*`, `/student` and `/student/attempts/*` redirect to `/login?next=<page>`; sign-out goes to `/login` with no return path. Public pages link to `/login`.
- API: unknown user and wrong password both return 401 "Email/roll number or password is incorrect" (`auth_service.LOGIN_FAILED`). College codes match ignoring case and spaces (an exact match wins; an ambiguous case-insensitive match fails), roll numbers are trimmed, and the rate-limit key is normalised (email lower-cased, code upper-cased) so spelling variants share one counter.
- Tests: `tests/test_unified_login.py`, `frontend/e2e/test_login.py` (student and faculty flows updated). No migration.

## Working out the student's college (US-48)
- Public, unauthenticated `app/routers/colleges_public.py`: `GET /public/colleges/{code}` (code, name, city, has_logo; case-insensitive code), `GET /public/colleges/{code}/logo` (`Cache-Control: public, max-age=300`), `GET /public/colleges?q=` (3+ chars; exact code or name/city substring, LIKE wildcards escaped; max 10; rate-limited 60/min per client IP → 429). Only **active** colleges; pending/disabled look like unknown codes. Logos are therefore public for active colleges (the member-only `/institutions/{id}/logo` is unchanged).
- `components/CollegePicker.tsx` + `LoginForm`: the college comes from `?college=`, else the last college used on this device (`localStorage` `mm_last_college`, saved after a successful roll-number sign-in, dropped if the college is no longer found), else "Find your college". With a college chosen the form shows its name/logo/city, asks only for "Roll number" (an email still signs staff in) and offers "Not your college?" (clears the remembered college). An unknown college link shows "This college link isn't recognised." and falls back to search.
- Tests: `tests/test_college_lookup.py`, `frontend/e2e/test_login.py`. No migration.

## Design system, themes and accessibility (US-50)
- `docs/DESIGN_SYSTEM.md` lists the tokens (`app/globals.css`), components (`components/ui.tsx`) and rules. Use semantic tokens, not raw colours.
- Dark theme: `:root[data-theme="dark"]` redefines tokens only. `lib/theme.ts` + the inline boot script in `app/layout.tsx` set `data-theme` before paint from `localStorage` `mm_theme` (light/dark, absent = follow the device); `components/ThemeToggle.tsx` is in both shell headers.
- College branding: `InstitutionChip` (logo + name) is in the header of `AppShell` (moved from the sidebar) and `StudentShell`; on phones secondary text and the Sign out label are hidden (`.btn-label`).
- Accessibility: `frontend/e2e/a11y.py` injects pinned `axe-core` (devDependency 4.14.1) and fails on serious/critical WCAG 2.1 A/AA issues after waiting for entrance animations. `frontend/e2e/test_accessibility.py` covers sign-in, student dashboard, exam screen and faculty dashboard in light and dark, theme persistence, header branding, and a planted-contrast self-check. No migration.

## AI budgets per college (US-36)
- `app/services/ai_budget_service.py` + `app/routers/ai_budget.py` (Super Admin only, under `/admin/ai`): `GET /budgets` (platform default, each college's budget, this month's spend and job count, and whether the active model has a price), `PUT /default-budget`, `PUT /budgets/{institution_id}`, `GET/POST /prices`, `PUT/DELETE /prices/{id}`. Amounts in INR: budgets 0 to 10,000,000 with 2 decimals (422 "Enter a budget between 0 and 10000000 rupees"); prices per million tokens 0 to 1,000,000 with 4 decimals; one price per (provider lower-cased, model) → 409. Audit `ai.budget_changed` / `ai.default_budget_changed` (previous + new), `ai.price_created/updated/deleted`.
- New colleges (direct create and registration approval) get the platform default copied into `institutions.ai_monthly_budget_inr`; later default changes do not touch them. NULL (older rows) falls back to the default.
- `generation_service` calls `charge_job` when a job completes: tokens (`prompt_tokens`/`completion_tokens`) and `cost_inr` on the job, plus `ai_monthly_spend` (one row per college and month, month in the college's time zone, created/locked with `FOR UPDATE`) gets the cost and a job count. A model with no price records `cost_inr` NULL, never 0. Global-library jobs are costed but not charged to a college.
- Migration `0017_ai_budgets`: `ai_platform_settings` (seeded default 1000.00), `ai_model_prices`, `ai_monthly_spend`, `institutions.ai_monthly_budget_inr` (existing rows set to 1000.00), job token/cost columns.
- UI: `/admin/ai-budgets` (nav Platform → AI budgets). Tests: `tests/test_ai_budget.py`, `frontend/e2e/test_ai_budgets.py`.

## AI budget enforcement (US-37)
- `generation_service.run_generation` calls `ai_budget_service.reserve` before the provider for college jobs: it estimates the cost (count x average tokens per question over the last 20 completed jobs on that provider/model, x1.25; 300 in / 400 out per question before any history), locks the college's `ai_monthly_spend` row for the current month (college time zone) and refuses when `spent + reserved + estimate > budget` → 403 "Your college's AI budget for this month is used up. Ask your College Admin." with no provider call and no job. Otherwise the estimate goes into `ai_monthly_spend.reserved_inr` and `generation_jobs.reserved_inr` and the session **commits before the provider call** (no lock held while the AI works).
- On completion `charge_job` swaps the reservation for the actual cost in the reservation's month; on provider failure `release` gives it back. `scheduler_service.run_tick` calls `release_stale_reservations` (running jobs holding a reservation for over 1 hour → failed, released, audit `ai.reservation_released`).
- Providers declare `model` and `billable` (`app/ai/base.py`). The mock is not billable (never reserved or refused). A billable model with no price is refused for college jobs (503 "AI generation is paused until the Super Admin sets a price for this AI model."). Global jobs are not limited yet (platform budget is a later story).
- Migration `0018_ai_budget_reservations`: `ai_monthly_spend.reserved_inr`, `generation_jobs.reserved_inr`, index `(status, created_at)` on jobs. Tests: `tests/test_ai_budget_limits.py` (Postgres two-instance race test via `PG_TEST_DATABASE_URL`), `frontend/e2e/test_ai_budgets.py`.

## AI budget warning and top-ups (US-38)
- Migration `0021_ai_budget_topups`: `ai_monthly_spend.topup_inr` (default 0) and `warned_at`. The effective budget for a month is the college budget + that month's top-ups; `reserve` (US-37) uses it.
- 80% warning: `charge_job` returns True for the job whose cost brings spend to 80% of the effective budget while `warned_at` is NULL; it sets `warned_at` and audits `ai.budget_warning`. `routers/ai.generate_private` then queues one email (`templates.ai_budget_warning`) per active College Admin of the college and active Super Admin (`ai_budget_service.warning_recipients`) as background tasks. Later jobs that month send nothing.
- Top-up: `POST /admin/ai/budgets/{institution_id}/topups` (Super Admin; `TopupIn` amount 0.01 to 10,000,000 with 2 decimals → 422 "Enter a top-up between 0.01 and 10000000 rupees"; reason trimmed 3 to 500 chars → 422 "A reason is required"). Adds to the current month (college time zone) only; audit `ai.budget_topup` with amount, reason, month and totals. A top-up that brings spend back under 80% clears `warned_at`, so the warning can fire again.
- `GET /institutions/{id}/ai/budget` (staff): month, budget, top-up, effective budget, spent, reserved, `percent_used`, `warning`, `used_up`. `/admin/ai/budgets` rows add `topup_inr` and `effective_budget_inr`.
- UI: warning/used-up banner on `/admin/ai`; "Add top-up" per college on `/admin/ai-budgets`. Tests: `tests/test_ai_budget_topups.py`, `frontend/e2e/test_ai_budgets.py`.

## AI usage reports (US-39)
- `app/services/ai_usage_service.py`. Spend comes from completed jobs (`cost_inr` by `spend_month`); jobs on an unpriced model are counted as `unpriced_jobs`, not as free.
- College: `GET /institutions/{id}/ai/usage?month=YYYY-MM` (College Admin or Super Admin): `current` (= `college_status`), `history` (last 6 months from `ai_monthly_spend`: spent, top-ups, jobs), and `by_faculty` / `by_course` for the chosen month (default this month; outside the last 6 months → 422 "Choose one of the last 6 months").
- Platform: `GET /admin/ai/usage` (Super Admin): spend per college this month sorted by percent used, `above_80` ids, and the global library's spend this month (UTC) against `ai_platform_settings.global_monthly_budget_inr`, set with `PUT /admin/ai/global-budget` (null clears; audit `ai.global_budget_changed`). The platform budget is shown, not enforced. Global jobs now get a UTC `spend_month`.
- Generation takes optional `course_id` (must be a course of this college → 422 "Choose a course of this college"), stored on `generation_jobs.course_id`. The AI page offers courses from the user's offerings.
- Migration `0022_ai_usage_reports`: `generation_jobs.course_id` (FK SET NULL), index `(institution_id, spend_month)`, `ai_platform_settings.global_monthly_budget_inr`.
- UI: `/admin/ai-usage` (nav Institution → AI usage for College Admins; Platform → AI usage for the Super Admin, with "View usage" per college). Tests: `tests/test_ai_usage.py`, `frontend/e2e/test_ai_usage.py`.

## Generic AI generation (US-40)
- `GenerationRequest` takes `course_id` (catalogue course) and/or a typed `subject`, plus `instructions` (control characters dropped, trimmed, max 500 → 422 "Instructions can be up to 500 characters"). Course rules (`routers/ai._generation_course`): it must belong to the college (422 "Choose a course of this college"); faculty who are not College Admins must teach an offering of it (422 "Choose a course you teach").
- `GenerationSpec` gains `course` ("CS301 Operating Systems") and `instructions`; without a typed subject the course name is the subject. The NIM prompt adds `Course: ...` and the instructions inside `<<<...>>>` as style guidance only. The prompt is built only from the request and the course catalogue, never from student records (`tests/test_ai_generic_generation.py` checks no student name, roll number or email is sent).
- Stored candidates get `course_id` = the job's course (unless the candidate set one), plus the existing subject/topics classification. Job `params` record `course` and `instructions`. No migration.
- UI: the AI page's generate form has "Course (optional)" (from the user's offerings) and "Instructions (optional)" with a 500-character counter. Tests: `tests/test_ai_generic_generation.py`, `frontend/e2e/test_ai_usage.py`.

## Mixed generation requests (US-41)
- `GenerationRequest` takes either `question_type` + `count`, or `mix: [{question_type, count}]` (each type once → 422 "Each question type can appear once in the mix"; total ≤ 200 → "A request can have up to 200 questions"; neither → "Choose a question type and how many questions"), and optional `difficulty_split {easy, medium, hard}` in whole percent (must sum to 100 → "The difficulty split must add up to 100%"). The pool-size cap (`AI_MAX_POOL_SIZE`, 50) applies to the total.
- `app/services/generation_mix.allocate` turns the request into (type, difficulty, count) parts: difficulty totals by largest remainder over the whole request (exact to within one question), shared across types in proportion with exact row/column totals. `routers/ai._parts` builds one `GenerationSpec` per part (mock `seed` offsets numbering so parts do not duplicate).
- One job, one reservation (US-37) for the total; a mixed refusal is 403 "Your college's AI budget for this month cannot cover this request (10 single-answer MCQ + 5 numerical (15 questions)). Ask your College Admin." with no provider call. Each part is called with retries; candidates whose type differs from their part are rejected, and with a split each candidate gets its part's difficulty. If some parts fail the job still completes with the others and `error` "Some parts could not be generated: ...". Usage is summed across parts.
- Job `params` record `mix`, `difficulty_split`, `stored_by_type`, `stored_by_difficulty`; `GenerationJobOut.breakdown` = `{by_type, by_difficulty}`. No migration.
- UI: generate form checkboxes "Mix several question types" (a count per type, total shown) and "Split by difficulty" (easy/medium/hard %); mixed requests skip the library-first check; the job card shows the breakdown. Tests: `tests/test_ai_mixed_generation.py`, `frontend/e2e/test_ai_mixed.py`.

## Course Outcomes and Bloom's levels (US-42, replaces US-14)
- `app/services/outcome_service.py` + `app/routers/outcomes.py`: `GET/POST /institutions/{id}/courses/{cid}/outcomes`, `PUT/DELETE …/{oid}`. Codes are stored upper-case without spaces (`co 1` → `CO1`, letters/digits/`._-`, max 16; else 422 "Enter a code like CO1 ..."), unique per course (409 "This course already has CO1"), max 20 per course. Listing is open to staff (`can_manage` flag); changes need College Admin, the HoD of the course's department, or faculty of an offering of the course (403 otherwise). Delete refused (409) while questions or an exam blueprint use it. Audit `course_outcome.created/updated/deleted`.
- `question_versions.bloom_level` (remember/understand/apply/analyze/evaluate/create) and `co_id` (FK SET NULL). `QuestionCreate` takes `bloom_level`, `co_id`; the course must be this college's (422 "Choose a course of this college", now checked on create/new version) and the CO must belong to the version's course (422 "Choose a course outcome of this question's course" / "Choose the course before its course outcome"). New versions inherit Bloom's level, and the CO only while the course is unchanged. Search filters `co_id`, `bloom_level`; staff serializer adds `bloom_level`, `co_id`, `co_code`, `course_id` (hidden from students). Global library copies keep Bloom's level, never the CO.
- `PUT /institutions/{id}/versions/{vid}/tags` `{bloom_level, co_id}` changes tags in place (no new version): authors on draft/rejected, College Admin at any stage; refused (409) when the version is pinned in an exam past draft. Audit `question.tags_changed` with previous values.
- AI: `GenerationRequest.co_ids` (subset of the course's COs, else 422 "Choose course outcomes of this course"). The prompt lists `Course outcomes: CO1: ...` (catalogue text only) and asks for `bloom`/`co` per question. `generation_service._tag_candidate` normalises variants (Remembering, L4, `co 2`, bare `2`); when the course has COs a candidate without a valid level and listed CO is rejected; without COs a valid level is kept. Job params/breakdown add `by_bloom`, `by_co`.
- Blueprint rules take `bloom_level` and `co_id` (CO must be of the exam's course → 422 "Choose a course outcome of this exam's course"; `co_code` is stored on the rule for messages). `GET /institutions/{id}/exams/{eid}/coverage`: marks/questions/percent per CO (all course COs plus "not tagged") and per Bloom's level over the pinned questions. Staff preview now includes tags.
- Migration `0023_course_outcomes`. UI: Courses → offering → "Course outcomes" card (`components/CourseOutcomes.tsx`); question form has Course, Course outcome, Bloom's level, Topic; question bank filters + "Tags" dialog; AI form ticks outcomes; ExamForm rules have Bloom's level/CO; exam preview shows coverage (`components/ExamCoverage.tsx`); shared hooks in `lib/outcomes.ts`. Tests: `tests/test_course_outcomes.py`, `frontend/e2e/test_course_outcomes.py`.

## Internal assessment marks (US-35)
- `app/services/internal_marks_service.py`; `GET /institutions/{id}/offerings/{oid}/internal-marks` and `…/internal-marks.csv` (College Admin, faculty of the offering, or the HoD of the course's department; anyone else gets 404). No migration.
- Counted exams: the offering's exams with an exam type, weightage > 0, held (closed / results_pending / published / archived) and a frozen total. Others are listed in `not_counted` with a reason. Per exam: best scored attempt / exam total x weightage (half-up, 2 decimals); internal total out of the sum of counted weightages (CIA-1 20 + CIA-2 20 → out of 40). No submitted attempt = "Absent", submitted but unscored = "Not scored"; both count 0 and mark the row incomplete. Rows are active registrations of the offering, by roll number.
- CSV: roll_number, full_name, per exam marks + weighted, internal total, complete (cells guarded with `audit_service._cell`).
- UI: Courses → open an offering → "Internal marks" card with Export CSV (`components/InternalMarks.tsx`). Tests: `tests/test_internal_marks.py`, `frontend/e2e/test_internal_marks.py`.

## Head of Department (US-33)
- `departments.hod_user_id` (migration `0020_department_hod`, FK users SET NULL). `PUT /institutions/{id}/departments/{did}/hod` `{user_id | null}` (College Admin; must be an active faculty member of this college → else 422 "Choose an active faculty member of this college"); audit `department.hod_assigned` / `department.hod_removed` (previous + new user id). The generic department list returns `hod_user_id`.
- `CurrentUser.hod_department_ids` (also on `/auth/me`): departments the user heads, only in colleges where they have an active membership and the teacher role (`auth_service.get_hod_department_ids`).
- An exam's department = its course's department (offering course first; `exam_service.exam_department_id`); `ExamOut.department_id`. Approve/reject use `require_exam_approver()` (Super Admin, College Admin, or any HoD of this college; others 403 "Institution Admin or Head of Department required"); for an HoD the router then calls `exam_service.hod_may_decide`: outside their department → audit `exam.approval_denied` is committed and 403 "You can only approve or reject exams of the department you head". HoDs also list their department's exams. Schedule, reopen, close, cancel, publish, people, audit log, college profile and AI budgets stay admin-only.
- Not in this story: HoD management of courses, offerings or faculty (use case mentions it; acceptance criteria do not).
- UI: Academic structure → "Study years, departments & courses" → "Heads of department" panel; exam detail shows Approve/Reject to an HoD only for their department. Tests: `tests/test_hod.py`, `frontend/e2e/test_hod.py`.

## Super Admin creates college users (US-44)
- `app/services/platform_user_service.py` + `app/routers/platform_users.py` (Super Admin only): `GET /admin/institutions/{id}/user-options` (departments; programmes with batches and sections) and `POST /admin/institutions/{id}/users` (`CollegeUserIn`: full_name, email, `roles` from institution_admin/teacher/student, `central_reviewer` (platform role, granted with no college), `department_id` for staff, `roll_number`/`programme_id`/`batch_id`/`section_id`/`current_semester` for students).
- Rules: at least one role; a student cannot also be staff or reviewer; staff need an email and no roll number; students need roll number, programme, batch and section of this college (semester defaults to the batch's); roll numbers are unique per college ignoring case (409 "This roll number is already used in this college"); an existing email is refused (409 "An account with this email already exists"). Reviewer-only accounts get no college membership.
- The account gets a random password and a 7-day set-password token: emailed (`templates.account_created`) when there is an address and email works, otherwise the raw token is returned once. Audit `user.created_by_platform` with the college id; detail holds roles and ids only, no names or emails. Student profiles are created with `legacy_derived=False`.
- Migration `0019_member_department` adds `institution_memberships.department_id` (FK, SET NULL); a department used by a member can no longer be deleted. HoD is not built yet (ADR-0001).
- UI: Institutions page, "Add user" per college (`components/AddCollegeUser.tsx`). Tests: `tests/test_platform_users.py`, `frontend/e2e/test_platform_users.py`.

## Super Admin account support (US-46)
- `app/services/user_admin_service.py` + `app/routers/user_admin.py` (Super Admin only, `/admin/users`): `GET` search (`q` 2+ chars matching name, email or roll number case-insensitively with LIKE wildcards escaped; filters `institution_id`, `role`, `status`; 50 per page, sorted by name; each row has status, platform roles and colleges with code, roll number, membership status, roles). Each search is audited as `user.searched` with result counts only, never the search text. `GET /{uid}`.
- `POST /{uid}/disable` and `/enable` (`AccountReasonIn`, reason 3 to 500 chars → 422 "A reason is required"): disable sets `users.status=disabled` and revokes all refresh tokens; access tokens stop at once because every request re-checks status, and login returns 403. Refused for yourself (400), when already disabled / not disabled (409), and for the last other active Super Admin (409). Audit `user.disabled` / `user.enabled` once per college of the user (platform event when none), with reason and `by_platform`.
- `POST /{uid}/access-link`: 7-day set-password token, emailed (`templates.platform_access_link`) or returned once when not sent. Refused for Super Admins (403, they use MFA reset), disabled (409) or pending accounts. Audit `account.access_link_issued` per college.
- `PUT /{uid}/roles` (`CollegeRolesIn`: institution_id, roles from institution_admin/teacher, reason): staff only (students → 409, not a member → 404); removing the college's last active College Admin → 409. Audit `user.roles_changed` with previous/new and reason.
- College Admins keep `/admin/people` for their own college; `/admin/users` is 403 for them. UI: `/admin/users` (nav Platform → Users). Tests: `tests/test_user_admin.py`, `frontend/e2e/test_user_admin.py`. No migration.

## Super Admin bulk import into a college (US-45)
- `app/services/platform_import_service.py`, endpoint `POST /admin/institutions/{id}/import` (Super Admin; `CollegeImportIn` `{kind: students|staff, csv_text (max 2 MB), commit}`). `commit=false` is a preview (created/updated/rejected counts and per-row reasons, nothing saved). Re-running a file updates instead of duplicating.
- `students` reuses `cohort_service.import_students` (US-30 rules; audit `students.imported`). `staff` columns: full_name, email, role (Faculty / College Admin, `;` for both), department (name or code, optional); max 2,000 rows. Rows match on email: staff already in this college are updated (name, department, roles added); new emails are created with a 7-day set-password token emailed after the commit (tokens never returned; response has `emails_sent`/`emails_not_sent`). Refused rows: emails of accounts outside this college, of students, or of platform accounts. One audit `staff.imported` per committed import with counts only (`by_platform: true`).
- Bulk-created accounts share one argon2 hash of a discarded random secret per import (`provisioning.create_user(password_hash=)`), so 500 rows take seconds; login timing is unchanged. Applies to the college admin student import too.
- UI: `/admin/institutions/{id}/import` ("Import users" on the Institutions list; file upload or paste, Check file, then Import). Tests: `tests/test_platform_import.py`, `frontend/e2e/test_platform_import.py`. No migration.

## Audit log viewer (US-08)
- `app/services/audit_service.py` + `app/routers/audit.py`. Institution scope (`require_institution_admin`): `GET /institutions/{id}/audit-events` (filters `action` exact or `prefix.`, `actor_user_id`, `date_from`/`date_to` as dates in the institution's time zone, `page`; 50 per page, newest first), `…/audit-events.csv` (max 10,000 rows), `…/audit-events/filters`. Platform (`require_super_admin`): same under `/admin/audit-events` with optional `institution_id` (dates in UTC unless an institution is chosen).
- `detail` passes through `redact()` (keys like password/token/secret/hash/otp/recovery/answer → `[redacted]`); CSV cells starting with `= + - @` are prefixed with `'`. Super Admin views (`audit.viewed`) and all exports (`audit.exported`) are themselves audited. Migration `0013_audit_log_indexes` adds `(institution_id, created_at)` and `(created_at)` indexes.
- Frontend `/admin/audit` (nav: Institution → Audit log; Platform → Audit log). Tests: `tests/test_audit_log.py`, `frontend/e2e/test_audit_log.py`.

## Shared rate limits (US-07)
- `app/rate_limit.py` keeps login and AI-generation counters in PostgreSQL (`rate_limit_hits`, migration `0012_rate_limit_store`), so all API instances share them and they survive restarts. Keys (email/IP) are stored only as SHA-256 hashes; old rows are swept occasionally (1-day retention).
- Each call uses its own short transaction (counted even if the request later fails). `is_limited` takes a per-key `pg_advisory_xact_lock` so check-and-record is atomic across instances. Login reserves its attempt before checking the password (`reserve_login_attempt`) and a success clears the key, so parallel guesses cannot exceed the limit.
- Tests: conftest points the limiter at the test DB (`use_sessionmaker`); `tests/test_rate_limit_store.py` has Postgres-only cross-instance/race tests enabled by `PG_TEST_DATABASE_URL` (set in CI).

## Browser session security (US-06)
- The browser calls only the frontend origin: `frontend/app/api/[...path]/route.ts` proxies `/api/*` to `API_PROXY_TARGET` (runtime env; forwards only allow-listed headers + the `mm_refresh` cookie, re-encodes path segments, adds `X-Client-IP` + `X-Proxy-Secret` when `API_PROXY_SECRET` is set). `NEXT_PUBLIC_API_BASE_URL` defaults to `/api`.
- Refresh token: with `X-Refresh-Cookie: 1` (sent by `lib/api.ts`), login/refresh set an httpOnly, SameSite=Strict cookie `mm_refresh` on path `/api/auth` (Secure outside development) and return `refresh_token: null`; refresh/logout read the cookie when no body token is sent; logout clears it. API clients without the header keep the JSON-body flow. Access token stays in localStorage (15 min); the legacy `mm_refresh_token` key is deleted on load.
- `app/net.client_ip` trusts `X-Client-IP` only when `X-Proxy-Secret` matches `PROXY_SHARED_SECRET` (constant-time).
- Headers: API middleware in `app/main.py` (nosniff, DENY, `default-src 'none'; frame-ancestors 'none'`, no-referrer, HSTS outside development, `no-store` on `/auth/*`); pages via `next.config.mjs` `headers()` (CSP `default-src 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`, HSTS in production). Scripts allow `'unsafe-inline'` because App Router streams inline scripts (nonces would force per-request rendering).
- Tests: `tests/test_session_cookie.py`, `frontend/e2e/test_session_security.py`. e2e fakes intercept `${BASE_URL}/api/**`. No migration.

## Account email notes (US-04)
- `app/email/`: provider-independent (`console` default = sends nothing; `smtp` via stdlib `smtplib` in a thread; `resend` via httpx). Unconfigured smtp/resend falls back to console with a warning. `send_email(msg, kind=…)` never raises and never logs the body. Templates in `app/email/templates.py` (HTML-escaped); links use `settings.app_public_url` (`PUBLIC_APP_URL` or `FRONTEND_ORIGIN`).
- Invitations (with email), People access links (member has email) and first-admin setup return `email_sent`; the raw token / `admin_temp_password` is returned only when not sent. First admin gets a 7-day set-password link (`admin_setup_email_sent`). Forgot-password sends in a BackgroundTask so the response is identical for unknown emails.
- Tests: conftest forces `ConsoleProvider`; `tests/test_account_emails.py` uses `CapturingProvider`. Browser: `frontend/e2e/test_account_emails.py`. No migration.

## Library reuse notes (Phase 11)
- Service: `app/services/library_service.py`; endpoints in `app/routers/library.py` under `/institutions/{id}/…`: `POST versions/{vid}/share-global` (admin), `POST library/matches`, `POST library/adopt`, `GET library/adopted`, `DELETE library/adopted/{vid}`, `GET library/stats` (staff).
- Global copies have `institution_id`/`created_by_user_id`/`generation_job_id` and course/topic/grade ids all null; provenance is only `questions.shared_from_version_id` (never serialized). Manually authored questions are never shared.
- `exam_service._eligible_versions`: own approved + adopted approved global (`global_adoptions`). Unadopting affects future pools only; frozen exams keep their pinned versions.

## Post-phase additions
- **Academic structure CRUD:** list / edit (PUT) / delete for academic years, terms, grade levels, departments, courses, class groups (`academic_service.update_row/delete_row`; in-use rows return 409). No migration.
- **QA hardening (2026-11-12, `docs/QA_E2E_REPORT.md`):** academic deletes refuse rows still referenced by ANY FK (schema has CASCADE/SET NULL — never rely on the DB to refuse); disabled institutions are locked out (login, existing tokens, refresh, exams, self-registration) via `get_user_institution_ids` (active institutions only) + `institution_access_blocked`; enrollments must be students, no duplicate active enrollment, transfer validates target; autosave/submit lock the attempt row, start takes an advisory lock; tolerance uses `Decimal`; corrections bounded 0..total. End-to-end suites live in `qa/` (`api_e2e.py` against an isolated `masterminds_qa` DB on :8001, `ui_e2e.py` against the dev stack).
- **QA defect fixes (2026-12, live staging QA report):** clock-driven exam status (`exam_service.sync_time_status`: scheduled→live→closed) and `POST /exams/{id}/close` (admin; auto-submits in-progress attempts); publish only after close; server exam list `GET /institutions/{id}/exams` (teachers: own + assigned class groups); readable pool-shortfall/transition errors; per-exam time zone validated (defaults to institution zone). People admin (`app/routers/people.py`): member list, reject pending, 7-day password access links, teacher-assignment list/remove; duplicate assignment → 409. Invitation tokens / first-admin temp passwords returned in every environment (shown once); password-reset token and OpenAPI docs only when `settings.is_development`; dev JWT secret refused outside development (staging included). New-version edits inherit classification fields; AI topic tags per question. Frontend: forgot/reset password, invite, register-institution pages; exam edit/close; result/report pickers with names; KaTeX math rendering (`components/MathText.tsx`); 401-only token clearing; staff on `/student` get a staff notice. No migration.
- **Institution profile:** Super Admin creates institutions directly (`POST /admin/institutions`) with full profile (type, affiliation, head, contacts, address, time zone) + first Institution Admin; edits via `PUT /admin/institutions/{id}`; enable/disable. Logo (PNG/JPEG/WebP ≤1 MB, magic-byte checked, no SVG) stored in the DB and served only to members/Super Admin (`/institutions/{id}/logo`). Members read `GET /institutions/{id}/profile` (tenant-scoped). Migration `0009_institution_profile`. `tzdata` added for zone validation on Windows.

## Scoring notes (Phase 8)
- `scoring_service.score_attempt` recomputes from `snapshot` + `attempt_answers` + immutable `question_versions`; `attempt_scores` holds the current score, `score_history` every run/correction. Census rule: enrollment counts if it began on/before the census date and had not ended before it.
- **After-close auto-release (US-01):** `scoring_service.release_if_due` runs wherever exam status is synced (exam/scoring loads, staff exam list, Close exam now, student exam list, student result). For `after_close` exams, once closed it finalises open attempts, scores all from snapshots, and publishes immediately (audit `results.published` with `actor_user_id=None`, `detail.automatic=true`). Idempotent; `manual` exams still wait for an admin.
- **Score corrections (US-09):** `POST /institutions/{id}/attempts/{aid}/correct` (admin; reason required, trimmed, ≤500 chars → 422 "A reason is required"; marks 0..total; audit `score.corrected` with `previous`). `GET /institutions/{id}/attempts/{aid}/score-history` (staff; teachers only for assigned classes) returns entries with kind automatic/correction, previous → awarded, reason, by_name, at, plus the institution `time_zone`. Report rows carry `attempt_id` + `corrected`. Re-score (`score_exam`, returns `kept_corrections`) and after-close auto-release **never overwrite a manual correction**. UI: Correct score / History row actions on `/admin/results` (Correct score admin-only). Tests in `tests/test_scoring.py`, `frontend/e2e/test_score_correction.py`. No migration.
- **Exam scheduler (US-20):** `app/services/scheduler_service.run_tick` advances every due exam without traffic: scheduled→live→closed, submits in-progress attempts, `after_close` auto-publish, plus attempts past their own deadline. Each API instance runs it in the lifespan every `SCHEDULER_INTERVAL_SECONDS` (30; `SCHEDULER_ENABLED`). Exams are claimed with `FOR UPDATE SKIP LOCKED`, and `release_if_due` re-reads the exam under a row lock when a transition is due, so a clock-driven close is audited once (`exam.closed`, `actor_user_id=None`, `detail.automatic=true`) whether the scheduler or a request gets there first. `POST /internal/scheduler/tick` (header `X-Scheduler-Secret`, enabled only when `SCHEDULER_SECRET` is set, ≥32 chars) lets an external cron drive it; `frontend/worker.ts` wraps the OpenNext worker with a once-a-minute Cloudflare cron that calls it (wrangler secret `SCHEDULER_SECRET`). Tests: `tests/test_exam_scheduler.py` (Postgres race test via `PG_TEST_DATABASE_URL`). No migration.
- Student result (`GET /attempts/{id}/result`) returns per-question outcome only (marks/awarded/correct) — never the correct answer or explanation — and only once `results_published`.

## Attempt engine notes (Phase 7)
- `exam_attempts.snapshot` holds order only (no answer keys); `attempt_answers` keyed uniquely per (attempt, question_version). Timing is wall-clock, server-authoritative (`deadline_at` = start+duration, capped at exam `end_at`); the timer continues through disconnection.
- Student autosave (US-19, `frontend/lib/answerQueue.ts`): unsaved answers are mirrored to `localStorage` (`mm_pending_answers_{attemptId}`) and restored on reload; transient failures (network, 408/425/429/5xx) retry with backoff (1→15 s) and on `online`/tab-visible; 409 reloads the attempt, 422 parks that answer, 401 keeps answers locally. Manual submit refuses while answers are unsaved; deadline auto-submit proceeds. Browser tests: `frontend/e2e/test_student_autosave_retry.py`.
- `attempt_service._finalize_if_expired` auto-submits any expired in-progress attempt on the next request; answers already autosaved are kept. Scoring/grading is Phase 8 — attempts capture answers, not grades.

## Exam notes (Phase 6)
- `exams` holds identity + cohort + blueprint + lifecycle + `frozen_snapshot`; `exam_questions` pins selected approved `question_versions`.
- Transitions enforced in `exam_service.ALLOWED_TRANSITIONS`; approval does selection + sufficiency + freeze. Per-student randomization/attempts are Phase 7.
- Cancel/archive (US-02): `POST /exams/{id}/cancel` (admin, reason 3–500 chars, from draft/awaiting_approval/approved/scheduled; live → 409 "Close the exam instead"; reason + previous status in the `exam.cancelled` audit event) and `POST /exams/{id}/archive` (admin, only once results are published). Both idempotent. Students never see cancelled exams; archived exams keep released results. The staff exam list hides archived unless filtered.
- Teacher authoring scope checked against `teacher_assignments`; approve/reject/schedule/reopen require Institution Admin.

## AI generation notes (Phase 5)
- `AI_PROVIDER=mock` by default. Real NIM needs `AI_PROVIDER=nvidia` + `NVIDIA_API_KEY` **in `backend/.env`** (never `.env.example`); if selected but unconfigured, generate endpoints return 503.
- Default model `nvidia/nemotron-3-ultra-550b-a55b` (`meta/llama-3.1-8b-instruct` is end-of-life on NIM; model access varies per NVIDIA account). Verify key+model with `python -m scripts.check_ai`.
- NIM adapter batches 5 questions/call, 4 calls concurrently; tolerates fenced/prose JSON and normalises field variants. Bad key / unavailable model = `ProviderAuthError` (no retries, reason stored on the job). `GET /ai/status` tells the UI which provider is active. Tests force the mock provider (conftest autouse).
- Generation is synchronous+bounded (no Celery/Redis yet — documented follow-up). AI candidates land as `in_review` and require human approval; only approved versions are exam-selectable (Phase 6).
- Private generation: `POST /institutions/{id}/ai/generate` (staff). Global: `POST /global/ai/generate` (Central Reviewer). Global library reuse: `POST /global/library/search` (any staff).

## Question bank notes (Phase 4)
- Questions are logical rows; content lives in immutable `question_versions` with `question_options` (answer key in `is_correct` / `numerical_answer`). Never serialize keys to students — use `question_service.serialize(..., include_keys=False)`.
- Staff = Institution Admin or Teacher (`require_institution_staff`); review/approval = Institution Admin. Students have no access to question-bank endpoints.
- `is_global` / nullable `institution_id` reserve space for the Phase 5 global shared library; global creation is **not** enabled yet.

## Auth model (Phase 2)
- **Login identifier:** email (staff) or institution-scoped register number (students, with institution code).
- **Tokens:** bearer JSON. Access = JWT (15 min); refresh = opaque, hashed, rotating (7 days) with family-based replay detection.
- **Roles:** super_admin, institution_admin, teacher, student, central_academic_reviewer (seeded by migration).
- **Super Admin MFA is required (US-05):** `get_current_user` refuses a Super Admin without MFA (403) everywhere except `/auth/me`, `/auth/mfa/setup|enable` and `/auth/password/change` (`get_current_user_allow_mfa_setup`); `/auth/me` returns `mfa_setup_required` and the admin UI shows only the setup screen. Enabling returns 10 single-use recovery codes (HMAC-SHA256 keyed by `JWT_SECRET`, table `mfa_recovery_codes`, migration `0011_mfa_recovery`); login accepts `recovery_code`; `POST /auth/mfa/recovery-codes` regenerates (needs TOTP); `GET /auth/super-admins` + `POST /auth/super-admins/{id}/mfa-reset` (reason, not self) let a second Super Admin reset MFA (signs the target out). `SUPER_ADMIN_MFA_REQUIRED=false` is allowed only in development (tests set it off; `tests/test_mfa_required.py` turns it on). Institution Admins and other roles are not gated.
- **Tenant scope** is enforced server-side in `app/dependencies.py` (`enforce_tenant_scope`); never trust a client-supplied institution id. Super Admin cross-tenant access is explicit and audited.
- Endpoints under `/auth/*`. See `app/routers/auth.py`.

## Stack
- **Backend:** FastAPI, SQLAlchemy 2.x **async** (asyncpg), Alembic, PostgreSQL.
- **Frontend:** Next.js (App Router) + TypeScript.
- **Local dev:** Windows 11 (PowerShell). Postgres via `docker-compose up -d db`.

## Out of scope (all phases)
No in-app billing, payments, subscriptions, or payment enforcement.

## Layout
```
backend/     FastAPI app, async DB, Alembic migrations, tests
frontend/    Next.js + TypeScript app
docker-compose.yml   local Postgres
```

## Conventions / guardrails
- Use SQLAlchemy 2.x async consistently. Never create/alter schema at app startup — use Alembic.
- Store timestamps in UTC; display in institution-configured time zones (later phases).
- Keep secrets in environment config only. Never commit `.env`; `.env.example` holds placeholders.
- CORS: explicit frontend origin only; never wildcard origins with `allow_credentials=True`.
- Add tests for new business rules; do not claim tests passed unless actually run.
- Use synthetic demo data only.

## Running

### Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # then edit .env
alembic upgrade head
uvicorn app.main:app --reload
```
Health check: `GET http://localhost:8000/health`

### Backend tests
```powershell
cd backend
pytest
```

### Frontend
```powershell
cd frontend
npm install
Copy-Item .env.local.example .env.local
npm run dev
```
App: `http://localhost:3000`
