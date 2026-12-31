# Complete code review, 2026-12-31

Scope: the whole repository at `50f30e1`. Read in full: the exam, attempt, scoring, marking, question, library, AI queue,
chatbot, notification, sign-in, suggestion and deletion services, the exam screens of the website and the app, and the
website's API client and proxy. The guard of each of the 295 endpoints was checked. The other screens were covered by the
type checker, the linters and the tests, not read line by line.

Each problem marked "reproduced" has a test that fails on the old code (`backend/tests/test_code_review_fixes.py`,
`test_code_review_races.py`, `frontend/e2e/test_student_autosave_retry.py`).

## Critical

None.

## High (fixed)

| # | Where | Problem | Fix |
|---|---|---|---|
| 1 | `scoring_service.publish_results` | Results could be published while finished attempts had no score. The student was told the result is ready, got "No score available", and nobody could repair it. Reproduced. | Publishing scores what has no score yet; existing scores and corrections stay. |
| 2 | `marking_service`, `scoring_service.release_if_due` | Two people marking different students of an "after close" exam at the same moment blocked each other: one got a server error. Reproduced. | Everybody locks the exam first, then its attempts in one order. |
| 3 | `scoring_service.release_if_due` | Several requests at once could each release the same results. | The release checks once more under the exam's lock. |
| 4 | `routers/attempts.list_student_exams` | The student home screen looked at every exam of the college, also other people's, with several queries each. Reproduced. | Only the student's exams are read, in a fixed number of queries. |
| 5 | `scoring_service`, `attempt_service` | Every question of every attempt was loaded separately when scoring, starting and showing a paper. Reproduced. | Questions are loaded together, once per exam. |
| 6 | Website exam page | Submitting with a half-typed number (or an answer that the server refused) lost that answer without a word. The app already warned. Reproduced. | The page names the questions and opens the first one; the automatic submit at the end is unchanged. |

## Medium (fixed)

| # | Where | Problem | Fix |
|---|---|---|---|
| 7 | `exam_service.update_exam` | A faculty member could take over a college-wide draft of the College Admin by its number. Reproduced. | Only its author or a College Admin; others get 404. |
| 8 | `exam_service` (all status changes) | Two approvers at once gave a server error, and an exam could be approved after it was sent back. Reproduced. | The exam is locked while its status changes. |
| 9 | `scoring_service.correct_score`, `score_exam` | "Score" pressed at the same moment as a correction could undo the correction. Reproduced. | Both lock the attempts. |
| 10 | `question_service.review_global_version` | Two reviewers could both decide the same shared question. | The version is locked. |
| 11 | `/student/exams` | Start was offered after late entry had closed and then refused. Reproduced. | `can_start` follows the same rule as starting; the screens say "Late entry has closed". |
| 12 | `syllabus_service.sections_from_pdf` | Some damaged PDF files gave a server error. Reproduced with random damage. | Refused with "could not be read". |

## Low

- Unused imports removed (6).
- An app test had a fixed date and failed from 31 December on, which would have stopped CI. It uses the current day now.
- Left as they are: `raise HTTPException` without `from` in the routers (style only); the limit of 5 unfinished AI requests can be
  passed by one when two are sent in the same moment; a student who presses Start in the very moment the exam is closed by hand
  may write until their own deadline.

## Checked, no problem found

Tenant isolation and role guards, answer keys (only a finished practice attempt shows them), sessions and tokens, SQL (bound
values only), uploads, AI prompts and budgets, and stored secrets. `npm audit` and `pip-audit` report no known
vulnerabilities.
