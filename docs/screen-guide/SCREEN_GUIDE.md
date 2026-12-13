# MasterMinds screen-by-screen guide

Dec 10, 2026 · @Arunkumar

This guide describes every screen in the MasterMinds web app, what each one does, and who can open it. Add your screenshot under each screen's heading.

## How to use this guide

Each screen has its own heading. Under each heading, the table lists the screen's address, who can open it, and what it does. Paste your screenshot below the table.

Roles are named as in the app: Super Admin, Institution Admin, Teacher, Student and Central Academic Reviewer. Button labels and field names are copied from the app.

## Screen inventory

| Screen | Address | Visible to |
| --- | --- | --- |
| Landing page | `/` | Everyone |
| Student sign-in | `/student` | Students (shows a sign-in form when signed out) |
| Student registration | `/student/register` | Anyone, creates a pending account |
| Staff sign-in | `/admin` (sign-in form shown when signed out) | Staff, Super Admin, Central Reviewer |
| Overview | `/admin` | Everyone signed in to staff portal |
| Registrations | `/admin/registrations` | Super Admin |
| Institutions | `/admin/institutions` | Super Admin |
| New institution | `/admin/institutions/new` | Super Admin |
| Institution detail | `/admin/institutions/{id}` | Super Admin only (other users see "Only a Super Admin can manage institutions") |
| Platform reports | `/admin/reports` | Super Admin |
| Academic structure | `/admin/academic` | Institution Admin |
| People | `/admin/people` | Institution Admin |
| Question bank | `/admin/questions` | Institution Admin, Teacher |
| AI generation | `/admin/ai` | Institution Admin, Teacher |
| Exams | `/admin/exams` | Institution Admin, Teacher |
| Exam detail | `/admin/exams/{examId}` | Institution Admin, Teacher |
| Results & reports | `/admin/results` | Institution Admin, Teacher |
| Global library | `/admin/global` | Super Admin, Central Reviewer, Institution Admin, Teacher (browse) |
| Security | `/admin/settings` | Everyone signed in to staff portal |
| Student dashboard | `/student` | Students |
| Exam attempt | `/student/attempts/{attemptId}` | The student who owns the attempt |
| Student result | `/student/results/{attemptId}` | The student who owns the attempt, after release |

The staff portal has a left navigation menu. Its items change with the signed-in role. A student who opens `/admin` is redirected to `/student`.

## Role access matrix

| Screen | Super Admin | Institution Admin | Teacher | Central Reviewer | Student |
| --- | --- | --- | --- | --- | --- |
| Overview | Yes (platform view) | Yes | Yes | Yes | No |
| Registrations | Yes, approve or reject | No | No | No | No |
| Institutions | Yes, create, edit, enable, disable | No | No | No | No |
| Institution detail | Yes | No (Super Admin only) | No (Super Admin only) | No | No |
| Platform reports | Yes, audited | No | No | No | No |
| Academic structure | No | Yes, full edit | No | No | No |
| People | No | Yes, full | No | No | No |
| Question bank | No | Yes, create, submit, approve, share | Yes, create, edit, submit | No | No |
| AI generation | No | Yes | Yes | Global generation only | No |
| Exams | No | Yes, approve, reject, schedule, reopen, publish | Yes, draft and submit own classes | No | No |
| Results & reports | No | Yes, score, publish, export, corrections | Yes, assigned classes only | No | No |
| Global library | Yes, review and generate (platform role) | Not in menu; by address only | Not in menu; by address only | Yes, review and generate | No |
| Security | Yes | Yes | Yes | Yes | No |
| Student dashboard, attempt, result | No | No | No | No | Yes, own records only |

A student cannot open any staff screen. A staff member cannot open another institution's screens.

## Public screens

### Landing page (`/`)

- **Visible to:** everyone, no sign-in.
- **Header:** MasterMinds logo, links to Student sign in and Admin sign in.
- **Hero buttons:** Take an exam (goes to `/student`), Register as a student (goes to `/student/register`), Manage an institution (goes to `/admin`).
- **Feature cards:** Secure and tenant-isolated; Reliable exam delivery; AI-assisted authoring; Scoring and reporting.
- **Screenshot:**

  ![Landing page](screenshots/00-public-home.png)

### Student sign-in (`/student`, when signed out)

- **Visible to:** anyone. Students sign in here.
- **Fields:** Institution code, Register number, Password.
- **Button:** Sign in.
- **Result:** a student goes to the student dashboard. A staff account is told to use the staff portal.
- **Screenshot:**

  ![Student sign-in](screenshots/student-signin.png)

### Student registration (`/student/register`)

- **Visible to:** anyone with an institution code and register number from the school or college.
- **Fields:** Institution code, Register number, Full name, Email (optional), Password.
- **Button:** Create account (submit).
- **Result:** the account is pending until an Institution Admin approves it under People, then Approvals. A pending student cannot sign in to exams.
- **Screenshot:**

  ![Student registration](screenshots/01-student-register.png)

### Staff sign-in (`/admin`, when signed out)

- **Visible to:** Super Admins, Institution Admins, Teachers and Central Reviewers.
- **Heading:** Sign in to your workspace.
- **Fields:** Email, Password, and Authenticator code when MFA is on (Super Admins). "Lost your authenticator? Use a recovery code" swaps the code field for a single-use recovery code.
- **Button:** Sign in.
- **Screenshot:**

  ![Staff sign-in](screenshots/staff-signin.png)

### Password and onboarding pages

- **Forgot password (`/forgot-password`):** staff enter their email to request a reset. When email is set up for the site, a reset link (valid 30 minutes, works once) is emailed; the reply is the same whether or not the address has an account. Without email, ask your Institution Admin for a Password link.
- **Reset password (`/reset-password?token=…`):** sets a new password from a reset or Password link. The token is removed from the address bar once read.
- **Accept invitation (`/invite?token=…`):** an invited teacher or student sets their name and password.
- **Register your institution (`/register-institution`):** submits an institution registration for Super Admin review.

## Overview screens

### Overview: Super Admin (`/admin`)

- **Visible to:** Super Admin.
- **Heading:** Welcome, and the first name of the user.
- **Stat card:** Pending registrations (count).
- **Stat card:** Role.
- **Quick links:** Registrations, Institutions, Global library, Reports.
- **Screenshot:**

  ![Super Admin overview](screenshots/superadmin-root.png)

### Overview: Institution Admin, Teacher and Central Reviewer (`/admin`)

- **Visible to:** Institution Admin, Teacher, Central Reviewer.
- **Heading:** Welcome, and the first name, with the role name in the subtitle.
- **Stat cards (Institution Admin):** Class groups and Academic years, each with a Manage link.
- **Quick links, Institution Admin:** Academic structure, People, Question bank, AI generation, Exams, Results & reports.
- **Quick links, Teacher:** Question bank, AI generation, Exams, Results & reports.
- **Quick links, Central Reviewer:** Global library, Security.
- **Screenshot:**

  ![Institution Admin overview](screenshots/admin-admin.png)

## Institution setup screens

### Academic structure (`/admin/academic`)

- **Visible to:** Institution Admin.
- **Subtitle:** Define the academic framework: years, terms, grades, departments, courses and class groups.
- **Tab Years & terms:** create an academic year (name, Mark as current). Create terms inside a year (term name).
- **Tab Grades, departments & courses:** create grade levels (name, sequence), departments, and courses (name, code, department).
- **Tab Class groups:** create a class group (name, kind Class or Batch, section, grade, course, term, code).
- **Edit and delete:** every list has Edit and Delete. A row still used by another record cannot be deleted and returns a conflict message.
- **Screenshot:**

  ![Academic structure](screenshots/admin-admin-academic.png)

### People (`/admin/people`)

- **Visible to:** Institution Admin.
- **Tab Students:** searchable list of students with name, register number, status and class group, plus a status filter. Pending self-registrations are flagged at the top and can be Approved or Rejected (with confirmation). Enroll / Move class opens a class-group picker; moving closes the old enrollment and keeps the history. Password link creates a one-time 7-day link (`/reset-password?token=…`). If email is set up and the student has an email address, it is emailed to them and the screen says so; otherwise the link is shown once for you to share.
- **Tab Teachers & assignments:** assign a teacher to a class group (and optional course), list and remove assignments (with confirmation), and create a Password link for a teacher (emailed when email is set up).
- **Tab Invitations:** invite a teacher or student (role, email, optional register number and class group). With an email address and email set up, the invitation is emailed and the screen says "Invitation sent". Otherwise the screen shows the invitation link (`/invite?token=…`) once; share it securely.
- **Tab Roster import:** paste CSV content, optionally set a class group code, and preview first. The preview shows Total rows, Valid rows and an Errors list. Import runs only after you review the preview, and a success message reports the rows imported.
- **Screenshot:**

  ![People](screenshots/admin-admin-people.png)

### Audit log (`/admin/audit`)
- **Who:** Institution Admins (their institution only) and Super Admins (all institutions). Teachers and students cannot open it.
- **Filters:** Action (single actions, or a whole group such as "All exam events"), Person, and Date (Any time, Today, Last 7 days, Last 30 days by default, or a Custom range). Super Admins also get an Institution filter.
- **Table:** newest first, 50 per page (Newer / Older). It shows Time (in the institution's time zone), Action, By (name and email, or "System" for automatic actions such as after-close result release), Target, and Reason / details. Fields that look like passwords, tokens or answer keys are shown as "[redacted]".
- **Export CSV:** downloads the filtered events (up to 10,000), with local time, time zone and UTC time. Cells that could run as spreadsheet formulas are made safe. Every export is recorded in the audit log, and so is every Super Admin view.

## Assessment screens

### Question bank (`/admin/questions`)

- **Visible to:** Institution Admin and Teacher.
- **Filters:** Type, Difficulty, Status (Draft, In review, Approved, Rejected), Subject. Search runs when you press Search.
- **Button New question:** opens the question form. Fields: Question type, Question text, Options (or Correct answer / Correct value and Tolerance for numerical), Difficulty, Marks, Explanation (optional). The new question is a draft.
- **Question card:** shows type, difficulty, marks, version, status, subject, grade, topics and an AI badge for AI-generated questions.
- **Actions on a card:**
  - Draft: Submit for review (any staff).
  - In review: Approve or Reject (Institution Admin only).
  - Approved and AI-generated: Share to global library (Institution Admin only). The dialog asks for Subject (required), Grade and Topics.
- **Editing** creates a new version. Earlier versions stay unchanged.
- **Screenshot:**

  ![Question bank](screenshots/admin-admin-questions.png)

### AI generation (`/admin/ai`)

- **Visible to:** Institution Admin and Teacher.
- **Stat cards:** Reused from library (no AI), Generated with AI, Shared to library.
- **Form fields:** Question type, Count (1 to 50 on this screen), Difficulty, Subject, Grade, Topics (comma-separated).
- **Button Check library & generate:** appears when a Subject is entered. The app first looks for approved library questions that match. If it finds some, a panel offers Use N + generate M, Use N only, or Generate all with AI.
- **Demo banner:** shown when the mock provider is active.
- **Job result card:** Stored, Duplicates, Rejected, Requested, plus a link to review the new candidates in the question bank.
- **Screenshot:**

  ![AI generation](screenshots/admin-admin-ai.png)

### Exams list (`/admin/exams`)

- **Visible to:** Institution Admin and Teacher.
- **Button New exam:** opens the exam form. Fields: Exam title, Target class group, Duration (min), Attempt limit, Result release (Manual, where an Institution Admin publishes after the exam closes; or Automatic, after close, where results are scored and published the moment the exam closes), and blueprint rules (question type, difficulty, count) added with a plus button.
- **Exam list:** loaded from the server, with search and a status filter. Archived exams are hidden unless you pick the Archived filter. Institution Admins see every exam; Teachers see their own exams and exams for their assigned class groups. Status follows the clock: a scheduled exam turns live at its start time and closed after its end time.
- **Screenshot:**

  ![Admin exams page (older screenshot, before the server-side list)](screenshots/admin-admin-exams-v2.png)

### Exam detail (`/admin/exams/{examId}`)

- **Visible to:** Institution Admin and Teacher. Actions depend on role and status.
- **Configuration card:** title, class group, duration, attempts, release rule, status.
- **Question preview:** shows the pool with answers hidden.
- **Actions:** Edit (draft), Submit for approval (Teacher, draft), Approve (Institution Admin, awaiting approval), Reject (Institution Admin), Reopen (Institution Admin, approved or scheduled), Schedule (Institution Admin, approved), Close exam now (Institution Admin, scheduled or live; asks for confirmation and auto-submits attempts in progress), Cancel exam (Institution Admin, before the exam goes live; a reason is required and kept in the audit log), Archive (Institution Admin, once results are published; students keep their results), View results.
- **Schedule exam form:** Start, End and a Time zone picker (defaults to the institution time zone). Times are shown in the exam's zone and stored in UTC.
- **Screenshot:**

  ![Admin exam detail](screenshots/admin-exam-detail.png)

## Results and global library screens

### Results & reports (`/admin/results`)

- **Visible to:** Institution Admin and Teacher.
- **Exam picker:** choose an exam from the list (or arrive from an exam's View results). Rows show student name, register number and attempt number.
- **Admin actions card:**
  - Score attempts: runs scoring from the frozen snapshots. Re-running is safe, and each run is recorded in the score history. Scores an admin corrected by hand are kept; the message says how many.
  - Close exam: ends an open exam now (with confirmation).
  - Publish results: releases results to students. Available only after the exam has closed. After publishing, scores cannot be recalculated.
  - Export CSV: downloads the results.
- **Enrollment census card:** Census date. Enrollment counts toward the exam only if it started on or before this date and had not ended before it.
- **Correct score (Institution Admin only):** a button on each scored row opens a dialog with the current score, a new score (whole number, 0 to the total) and a required reason. Saving without a reason shows "A reason is required". Corrections work before and after publishing, are recorded in the audit log (`score.corrected`), and the row then shows a **Corrected** badge. Teachers do not see this button.
- **History:** a button on each scored row lists every score the attempt has had: automatic or correction, old → new score, reason, who and when (in the institution's time zone).
- **Screenshot:**

  ![Results and reports](screenshots/admin-admin-results.png)

### Global library (`/admin/global`)

- **Visible to:** Central Reviewer, Institution Admin and Teacher. The menu shows this item only to Central Reviewer, so Institution Admins and Teachers reach it by address. Super Admin can open the page, but it shows no review or Generate controls for Super Admin. Only Central Reviewer sees the Generate tab.
- **Tab Browse & review:**
  - Filters: Type, Difficulty, Subject. Status is shown only to reviewers.
  - Central Reviewer: Approve or Reject questions that are In review.
  - Institution staff: Add to my exam pool, or Remove from pool, for approved questions. A badge shows In your exam pool.
- **Tab Generate (Central Reviewer only):** the same generation form as AI generation, but it creates global candidates in review.
- **Screenshot:**

  ![Global library](screenshots/central-global.png)

## Platform admin screens (Super Admin)

### Registrations (`/admin/registrations`)

- **Visible to:** Super Admin.
- **Tabs:** Pending, Approved, Rejected.
- **Approve button (pending row):** opens a dialog with Admin email and Admin full name. Confirming creates the institution's first Institution Admin. When email is set up, the admin is emailed a 7-day link to choose their password; otherwise a Temporary admin password is shown once.
- **Reject button (pending row):** opens a dialog with a required Reason field.
- **Screenshot:**

  ![Registrations](screenshots/superadmin-admin-registrations.png)

### Institutions (`/admin/institutions`)

- **Visible to:** Super Admin.
- **Search box:** filters the list by name.
- **Button New institution:** opens the new institution screen.
- **Row actions:** open the institution, and Disable or Enable it. Disabling asks for confirmation and suspends the institution. It can be enabled again.
- **Screenshot:**

  ![Institutions](screenshots/superadmin-admin-institutions.png)

### New institution (`/admin/institutions/new`)

- **Visible to:** Super Admin.
- **Heading:** New institution. Fields marked \* are required.
- **Institution fields:** Institution name \*, Institution code \*, Institution type (School, College, University, Other), Affiliation, Established year, Head of institution, Official email \*, Phone \*, Website, Address line 1 \*, Address line 2, City \*, State \*, Postal code \*, Country \*, Time zone.
- **Admin fields:** Admin full name \*, Admin email \*, Initial password.
- **Button:** Create institution. On success the screen shows Institution created.
- **Screenshot:**

  ![New institution](screenshots/superadmin-admin-institutions-new.png)

### Institution detail (`/admin/institutions/{id}`)

- **Visible to:** Super Admin only. Other users see the message Only a Super Admin can manage institutions.
- **Profile card:** type, affiliation, head, contacts, address, time zone and logo.
- **Button Edit profile:** opens the edit form for the profile.
- **Logo:** upload a PNG, JPEG or WebP file up to 1 MB. Remove the logo with the clear button.
- **Screenshot:**

  ![Institution detail](screenshots/superadmin-admin-institutions-1.png)

### Platform reports (`/admin/reports`)

- **Visible to:** Super Admin.
- **Fields:** Institution picker, then Exam picker.
- **Purpose:** view one exam's reporting across institutions. Every access is written to the audit log.
- **Screenshot:**

  ![Platform reports](screenshots/superadmin-admin-reports.png)

## Student screens

### Student dashboard (`/student`)

- **Visible to:** Students, after sign-in.
- **Heading:** Welcome back. Subtitle: resume an active attempt, start an available exam, and review released results.
- **Badge:** shows how many exams are available now.
- **Exam cards:** each shows a status badge, the title, and a Results out badge when results are published.
- **Buttons:** Start exam for an available exam, or Resume exam for an attempt in progress.
- **Empty state:** No exams to show yet, when nothing is assigned.
- **Screenshot:**

  ![Student dashboard](screenshots/student-dashboard.png)

### Exam attempt (`/student/attempts/{attemptId}`)

- **Visible to:** the student who owns the attempt.
- **Question header:** Question N of M, with a timer. The timer changes colour at 5 minutes and again at 1 minute. Time keeps running if the connection drops.
- **Answer area:** choose options for MCQ and true/false, or enter a number for numerical questions.
- **Question navigator:** one button per question, labelled answered or not answered.
- **Buttons:** Previous, Next, and Submit exam.
- **Save status:** Saving, Saved, Save failed. Answers autosave shortly after each change.
- **Submit dialog:** asks Submit your exam? and needs confirmation. Submitting is final. The attempt also submits automatically when the time runs out.
- **Screenshot:**

  ![Student exam attempt](screenshots/student-attempt.png)

### Student result (`/student/results/{attemptId}`)

- **Visible to:** the student who owns the attempt, only after the Institution Admin publishes results.
- **Header:** Exam result, and Your result.
- **Score:** awarded marks out of total marks, with a percentage.
- **Question list:** each question with its marks awarded and a Correct, Incorrect or neutral badge.
- **Information note:** explains the result. Correct answers and explanations are never shown here.
- **Screenshot:**

  ![Student result](screenshots/student-result.png)

## Account screen and known UI gaps

### Security (`/admin/settings`)

- **Visible to:** every staff role (Super Admin, Institution Admin, Teacher, Central Reviewer). Not available to students.
- **Subtitle:** Manage your password and multi-factor authentication.
- **Change password card:** Current password, New password, Confirm new password, then Update password.
- **Multi-factor authentication card (Super Admins):** required. A Super Admin without MFA sees only this setup screen after signing in. Set up authenticator shows a Secret key and an otpauth URI; enter the Verification code, then press Enable MFA. Ten single-use recovery codes are then shown once, with Copy codes and Download .txt; tick "I have saved my recovery codes" to continue. Once MFA is on, New recovery codes (with an authenticator code) replaces them.
- **Super Admins card (Super Admins):** lists every Super Admin with MFA status and recovery codes left. Reset MFA (not on yourself) asks for a reason, signs that admin out everywhere, and makes them set up MFA again; it is written to the audit log.
- **Screenshot:**

  ![Security settings](screenshots/admin-admin-settings.png)

### Known UI gaps

These points come from reading the code. They are not all confirmed by a browser test.

1. **Manual question form has no Subject, Grade or Topics fields.** Questions written by hand have no subject, so the subject filter and library matching skip them. AI-generated questions do get these fields, and editing a question keeps them.
2. **Exam blueprint form has no topic rule.** It sets question type, difficulty and count only, so topic-based blueprint rules can be set only through the API.
3. **Global library is not in the menu for Institution Admins and Teachers.** They reach it by address.
4. **Students have no change-password screen** in the student portal. They can use a Password link from their Institution Admin.
