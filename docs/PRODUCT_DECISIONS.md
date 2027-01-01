# Product decisions (owner answers, 2026-12-22)

Answers to the open questions from the product gap analysis. Later work must follow these.

| # | Question | Decision |
|---|---|---|
| 1 | Pricing outside the app; show plan limits or usage? | No. Nothing plan- or usage-related in the product (billing stays out of scope). |
| 2 | Students see the question and their own answer after results are released? | Yes, but never the correct answer or explanation. |
| 3 | Retire the old class-group model now? | No. Keep it for now. |
| 4 | Heads of Department review questions and see department-wide reports? | Yes. |
| 5 | In-app re-evaluation requests? | No. Re-evaluation stays offline. |
| 6 | Localisation of student screens? | Yes. Languages (for example Spanish, Urdu, Hindi) are configured by an admin. Urdu is right-to-left. |
| 7 | Data export, erasure and retention? | Keep the audit log for the last 6 months. |
| 8 | ERP or LMS integration? | No. CSV import stays the way data comes in. |
| 9 | Enforce the late-entry limit? | Yes. |

## Follow-up answers

- Languages: the College Admin enables languages and sets the college default; each student (and user) can switch among the enabled ones. Every screen is translated (student, faculty and admin). Question text written by faculty is not machine-translated.
- Audit retention: a daily job permanently deletes audit events older than 6 months. Admins can export CSV before then.
- Build order: quick wins first (late-entry limit, audit retention, students see question and own answer, HoD question review and department reports), then languages.

## Answers after the QA run (2026-12-30)

- Half marks: no. Written answers are marked in whole marks only.
- A practice test closes the course's chatbot for as long as it is open, like any other exam: yes.

## Suggestions from colleges (2026-12-30)

- Faculty and Heads of Department can send suggestions about MasterMinds too, not only College Admins: yes.
- Colleges can see and vote for each other's suggestions, without names: yes. The Super Admin checks a text before it is shared.
- Suggestions are kept until the Super Admin deletes them: yes.

## Features for students (2026-12-31, `specs/masterminds_epic_x_user_stories.md`)

- Students see their own internal marks from published exams; the college can turn it off: yes.
- When students practise by themselves they see the correct answer and the explanation, as in practice tests: yes. Marked exams never show them.
- Exam rules leave out questions that are allowed in practice: yes. Since US-132 such a question is for practice only and cannot be chosen by hand either.
- Anybody with the number of a certificate can see the student's name: yes.

## Practice questions and textbook chapters (2026-12-31, `specs/masterminds_epic_y_user_stories.md`)

- A question kept for practice never comes in a marked exam: yes.
- Practice questions are easy or medium; hard ones are refused, also those faculty write: yes.
- A college uploads its own textbook chapter by chapter; it has the rights to the book: yes. The person who uploads confirms it each time.
- Exam rules pick questions at random, not always the same ones: yes.
- Scanned pages are read by the AI provider, not on our own server. Pictures of the pages go to that company, and the cost comes from the college's AI budget.

## Sign-in (2027-01-01)

- Sign-in with a Google or Microsoft account (US-53): no. It was built and removed again.

## Email (2027-01-01, US-138)

- Each College Admin sets up the college's own mail server in the portal (address, SMTP server, port, user name, password), instead of one setting on the server: yes.
