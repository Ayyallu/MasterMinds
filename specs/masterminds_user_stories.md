# MasterMinds: user stories for the gap register

> Source: `specs/masterminds_reverse_spec.md`, section 7 (gaps G-01 to G-27).
> Format: Mike Cohn's use case plus Gherkin acceptance criteria. Each scenario has one When and one Then.
> **Sev** comes from the gap register (H, M or L).
> **Open question** marks a story whose intended behaviour has to be confirmed before it is built. The questions come from spec section 6.

## Story map

| Epic | Stories |
|------|---------|
| A. Exam lifecycle and results | US-01 (G-01), US-02 (G-02), US-03 (G-03), US-20 (G-20), US-09 (G-09) |
| B. Reliable exam delivery | US-19 (G-19), US-17 (G-17), US-18 (G-18), US-16 (G-16) |
| C. Communication and onboarding | US-04 (G-04), US-21 (G-21), US-22 (G-22) |
| D. Security and trust | US-05 (G-05), US-06 (G-06), US-07 (G-07), US-27 (G-27), US-08 (G-08) |
| E. Question authoring | US-11 (G-11), US-12 (G-12), US-13 (G-13), US-14 (G-14), US-15 (G-15), US-23 (G-23), US-26 (G-26) |
| F. Insight and scale | US-10 (G-10), US-24 (G-24), US-25 (G-25) |

**Suggested order:**
1. **Launch (H):** US-04, US-19, US-01, US-02, US-05.
2. **Trust:** US-06, US-07, US-08, US-09, US-20.
3. **Teaching value:** US-14, US-15, US-12, US-10, US-17, US-16, US-21, US-03.
4. **The rest.**

---

## Epic A: Exam lifecycle and results

### User Story US-01 (G-01, Sev H)
- **Summary:** Release results automatically when an "after close" exam ends, so students get feedback without waiting on an admin.

#### Use Case
- **As an** Institution Admin who set an exam's release rule to "after close"
- **I want to** have the results published automatically once the exam closes and every attempt is scored
- **so that** students see their results on time even when no admin is online at closing time

#### Acceptance Criteria
- **Scenario:** An "after close" exam publishes itself.
  - **Given:** an exam whose release rule is `after_close`
  - **and Given:** its end time has passed and every attempt is submitted or expired
  - **When:** the exam reaches closed (by the clock or by Close exam now)
  - **Then:** all attempts are scored, the results are published, and the audit log records "published automatically (after close)"
- **Scenario:** A "manual" exam waits for an admin.
  - **Given:** an exam whose release rule is `manual`
  - **When:** the exam closes
  - **Then:** results stay hidden until an Institution Admin presses Publish results
- **Scenario:** Students see an "after close" result.
  - **Given:** an `after_close` exam that has closed
  - **When:** a student opens their results
  - **Then:** they see their per-question outcome without any admin action

**Open question:** should auto-publish wait for an optional review period (for example, publish 24 hours after close)?

---

### User Story US-02 (G-02, Sev H)
- **Summary:** Let admins cancel an exam that should not run, and archive old ones, so the exam list stays accurate and clean.

#### Use Case
- **As an** Institution Admin
- **I want to** cancel an exam before it goes live, and archive exams whose results are published
- **so that** students never see an exam that was called off, and staff lists show only current work

#### Acceptance Criteria
- **Scenario:** Cancel a scheduled exam.
  - **Given:** an exam that is draft, awaiting approval, approved or scheduled
  - **and Given:** I confirm the cancel dialog and enter a reason
  - **When:** I press Cancel exam
  - **Then:** the exam becomes cancelled, disappears from students' exam lists, and the reason is written to the audit log
- **Scenario:** A live exam cannot be cancelled.
  - **Given:** an exam that is live
  - **When:** I try to cancel it
  - **Then:** the action is not offered, and the API returns 409 with "Close the exam instead"
- **Scenario:** Archive a published exam.
  - **Given:** an exam whose results are published
  - **When:** I press Archive
  - **Then:** the exam moves to archived, is hidden from the default exam list (an "Archived" filter shows it), and students keep access to their released results

---

### User Story US-03 (G-03, Sev M)
- **Summary:** Enforce the late-entry limit so latecomers cannot start an exam long after it began.

#### Use Case
- **As an** Institution Admin who set "late entry 15 minutes" on an exam
- **I want to** stop students from starting the exam more than 15 minutes after it opened
- **so that** a late student cannot start after classmates have finished and shared the questions

#### Acceptance Criteria
- **Scenario:** A student starts within the late-entry window.
  - **Given:** an exam that started 10 minutes ago with late entry set to 15 minutes
  - **When:** an eligible student presses Start
  - **Then:** the attempt starts normally
- **Scenario:** A student starts after the late-entry window.
  - **Given:** an exam that started 20 minutes ago with late entry set to 15 minutes
  - **When:** the student presses Start
  - **Then:** the start is refused with "Late entry closed at 10:15", and no attempt is created
- **Scenario:** Resuming is not blocked.
  - **Given:** a student who started within the window and then disconnected
  - **When:** they come back after the late-entry window has passed
  - **Then:** they resume their existing attempt

**Open question:** confirm that `late_entry_minutes = 0` means "no late entry limit" rather than "no late entry allowed".

---

### User Story US-20 (G-20, Sev L)
- **Summary:** Change exam status on schedule, even if nobody opens the exam, so automatic steps happen on time.

#### Use Case
- **As an** Institution Admin
- **I want to** have exams turn live and closed at their scheduled times without anyone opening them
- **so that** closing steps (auto-submit, auto-publish under US-01) run on time and the dashboards are accurate

#### Acceptance Criteria
- **Scenario:** An exam closes with no traffic.
  - **Given:** a live exam whose end time passed 2 minutes ago
  - **and Given:** no user has requested the exam since then
  - **When:** the scheduler runs (at least once a minute)
  - **Then:** the exam is closed, in-progress attempts are submitted, and any `after_close` publishing has run
- **Scenario:** Running twice is safe.
  - **Given:** two scheduler instances run at the same moment
  - **When:** both process the same exam
  - **Then:** the exam is closed exactly once and the audit log has one entry

---

### User Story US-09 (G-09, Sev M)
- **Summary:** Let admins correct a student's score from the results screen, with a required reason, so mistakes are fixed without using the API.

#### Use Case
- **As an** Institution Admin reviewing published results
- **I want to** correct one student's score from the results screen and give a reason
- **so that** marking mistakes are fixed quickly and the change is fully auditable

#### Acceptance Criteria
- **Scenario:** Correct a score.
  - **Given:** published results for an exam
  - **and Given:** I open Correct score on a student's row and enter a new score between 0 and the total, plus a reason
  - **When:** I save the correction
  - **Then:** the student's score updates, the row shows a "Corrected" badge, and the score history shows the old score, the new score, the reason, who made it and when
- **Scenario:** A reason is required.
  - **Given:** the correction dialog is open
  - **When:** I try to save without a reason
  - **Then:** saving is blocked with "A reason is required"
- **Scenario:** Teachers cannot correct.
  - **Given:** I am a Teacher viewing results
  - **When:** the results screen loads
  - **Then:** no Correct score action is shown

---

## Epic B: Reliable exam delivery

### User Story US-19 (G-19, Sev H)
- **Summary:** Retry failed autosaves automatically, so a brief network drop never loses a student's answers.

#### Use Case
- **As a** student taking a timed exam on unreliable Wi-Fi
- **I want to** have my answers saved automatically as soon as the connection comes back, without doing anything
- **so that** I don't lose marks because the network dropped mid-exam

#### Acceptance Criteria
- **Scenario:** A save is retried automatically.
  - **Given:** I answered question 4 while offline, so the save failed
  - **and Given:** I don't touch any other question
  - **When:** the connection comes back
  - **Then:** the pending answer is saved within 5 seconds, and the status changes from "Save failed" to "Saved"
- **Scenario:** Answers survive a reload.
  - **Given:** two answers are still unsaved
  - **When:** I reload the page or the browser restarts
  - **Then:** the unsaved answers are restored from local storage and sent to the server
- **Scenario:** Submit while answers are pending.
  - **Given:** some answers are still unsaved
  - **When:** I press Submit
  - **Then:** the pending answers are sent before the submit, or I see "2 answers not yet saved — retrying" and the submit waits

---

### User Story US-17 (G-17, Sev M)
- **Summary:** Give individual students extra time, so students with approved accommodations get a fair exam.

#### Use Case
- **As an** Institution Admin
- **I want to** give a named student extra time (for example +25%) for an exam or for all exams
- **so that** students with approved accommodations can finish fairly without a separate exam

#### Acceptance Criteria
- **Scenario:** The extra time applies to the attempt.
  - **Given:** a 60-minute exam
  - **and Given:** student DEMO01 has +25% extra time
  - **When:** DEMO01 starts the exam
  - **Then:** their deadline is 75 minutes after they start, and their timer shows 75 minutes
- **Scenario:** The exam window is extended for that student.
  - **Given:** an exam window that ends at 11:00
  - **and Given:** a student with extra time started at 10:00
  - **When:** the clock reaches 11:00
  - **Then:** that student's attempt continues until its own deadline, and other students' attempts stop at 11:00
- **Scenario:** Accommodations are private.
  - **Given:** a student has an accommodation
  - **When:** a Teacher views the class list or reports
  - **Then:** the accommodation is shown only to Institution Admins

---

### User Story US-18 (G-18, Sev M)
- **Summary:** Record integrity signals during attempts, so admins can review suspicious behaviour fairly.

#### Use Case
- **As an** Institution Admin responsible for exam integrity
- **I want to** see when a student left the exam tab or window, and from which device or IP they took the exam
- **so that** I can investigate possible cheating with evidence instead of suspicion

#### Acceptance Criteria
- **Scenario:** Focus loss is logged.
  - **Given:** a student is in a live attempt
  - **When:** they switch to another tab for more than 3 seconds
  - **Then:** a "left exam tab" event with its duration is recorded against the attempt
- **Scenario:** Admin reviews the signals.
  - **Given:** a closed exam whose attempts have integrity events
  - **When:** I open the results screen
  - **Then:** each attempt shows a count of integrity events, and I can open a timeline of them
- **Scenario:** Students are told.
  - **Given:** an exam with integrity logging on
  - **When:** a student opens the start screen
  - **Then:** they see a notice that tab switches are recorded

**Note:** this is evidence for human review, never an automatic penalty.

---

### User Story US-16 (G-16, Sev M)
- **Summary:** Let one exam target several class groups, so a grade-wide test is set up once.

#### Use Case
- **As an** Institution Admin running a common Grade 10 test across sections A, B and C
- **I want to** assign one exam to several class groups
- **so that** I approve and schedule it once, and see one combined report

#### Acceptance Criteria
- **Scenario:** Choose several class groups.
  - **Given:** I am creating an exam
  - **When:** I select classes 10-A, 10-B and 10-C
  - **Then:** students enrolled in any of the three can see and start the exam
- **Scenario:** Teacher scope still applies.
  - **Given:** a Teacher assigned only to 10-A
  - **When:** they create an exam
  - **Then:** they can select only 10-A
- **Scenario:** Combined report with a class filter.
  - **Given:** a multi-class exam whose results are scored
  - **When:** I open its report
  - **Then:** I see all students together with a Class column and a class filter

---

## Epic C: Communication and onboarding

### User Story US-04 (G-04, Sev H)
- **Summary:** Send account emails automatically, so people get invites and resets without the admin passing links around.

#### Use Case
- **As an** Institution Admin onboarding 300 students and 20 teachers
- **I want to** have invitations, password-set links and password resets emailed to each person automatically
- **so that** I don't have to copy and hand over links one by one, and nobody waits on me to sign in

#### Acceptance Criteria
- **Scenario:** An invitation is emailed.
  - **Given:** email delivery is configured
  - **When:** I invite a teacher by email
  - **Then:** the teacher receives an email with an `/invite?token=…` link that expires in 14 days, and the screen says "Invitation sent" instead of showing the link
- **Scenario:** Self-service password reset.
  - **Given:** a staff member forgot their password
  - **When:** they submit their email on Forgot password
  - **Then:** they receive a reset link valid for 30 minutes, and the page shows the same message whether or not the email exists
- **Scenario:** Fallback when email is off.
  - **Given:** email delivery is not configured
  - **When:** I create an invitation or a password link
  - **Then:** the link is shown once on screen, as it is today
- **Scenario:** The first admin is welcomed by email.
  - **Given:** the Super Admin creates an institution
  - **When:** the first Institution Admin is provisioned
  - **Then:** that admin receives a set-password link instead of a temporary password shown to the Super Admin

**Note:** student accounts without an email still use admin-issued links.

---

### User Story US-21 (G-21, Sev M)
- **Summary:** Let students change their own password in the portal, so they can secure an account an admin set up.

#### Use Case
- **As a** student whose account was created by roster import
- **I want to** change my password from the student portal
- **so that** I replace the password I was given with one only I know

#### Acceptance Criteria
- **Scenario:** Change the password.
  - **Given:** I am signed in to the student portal
  - **and Given:** I open Account and enter my current password and a new password twice
  - **When:** I press Update password
  - **Then:** my password changes, my other sessions are signed out, and I see "Password updated"
- **Scenario:** Wrong current password.
  - **Given:** the Account screen is open
  - **When:** I enter the wrong current password
  - **Then:** I see "Current password is incorrect" and nothing changes
- **Scenario:** Blocked during an attempt.
  - **Given:** I have a live attempt in progress
  - **When:** I open Account
  - **Then:** I see "Finish your exam first", so the exam session is not disturbed

---

### User Story US-22 (G-22, Sev L)
- **Summary:** Let admins see, revoke and re-send invitations, so stray links can be closed and lost ones replaced.

#### Use Case
- **As an** Institution Admin
- **I want to** list pending invitations, revoke ones sent by mistake and re-send ones that were lost
- **so that** only the right people can join, and nobody is stuck waiting for a link

#### Acceptance Criteria
- **Scenario:** List invitations.
  - **Given:** I have sent invitations
  - **When:** I open People → Invitations
  - **Then:** I see each invitation's email, role, status (pending, accepted, revoked or expired) and expiry date
- **Scenario:** Revoke an invitation.
  - **Given:** a pending invitation
  - **When:** I press Revoke and confirm
  - **Then:** the invitation becomes revoked, and its link shows "This invitation is no longer valid"
- **Scenario:** Re-send an invitation.
  - **Given:** a pending or expired invitation
  - **When:** I press Re-send
  - **Then:** the old token stops working, and a new 14-day link is emailed (or shown once if email is off)

---

## Epic D: Security and trust

### User Story US-05 (G-05, Sev H)
- **Summary:** Require MFA for Super Admins, with recovery codes, so the most powerful account cannot be taken over with a password alone.

#### Use Case
- **As a** Super Admin with cross-institution access
- **I want to** be required to use an authenticator app and to have one-time recovery codes
- **so that** a stolen password cannot open every institution's data, and losing my phone does not lock me out

#### Acceptance Criteria
- **Scenario:** Enrolment is enforced.
  - **Given:** a Super Admin without MFA
  - **When:** they sign in
  - **Then:** they can reach only the MFA setup screen until MFA is enabled
- **Scenario:** Recovery codes are issued.
  - **Given:** a Super Admin is completing MFA setup
  - **When:** they verify their first code
  - **Then:** they are shown 10 single-use recovery codes once, with options to download or copy them
- **Scenario:** Sign in with a recovery code.
  - **Given:** a Super Admin who has lost their authenticator
  - **When:** they sign in with their password and an unused recovery code
  - **Then:** they get in, that code stops working, and the event is audited
- **Scenario:** Reset by another Super Admin.
  - **Given:** a Super Admin who has lost both their authenticator and their codes
  - **When:** a second Super Admin resets their MFA, giving a reason
  - **Then:** the first admin must enrol again at their next sign-in, and the reset is audited

**Open question:** should MFA also be offered (or required) for Institution Admins?

---

### User Story US-06 (G-06, Sev M)
- **Summary:** Protect sessions from script injection and clickjacking, so a single bad script cannot steal everyone's sign-in.

#### Use Case
- **As an** Institution Admin trusting the platform with student data
- **I want to** have the app send strict browser security headers and keep my long-lived session token out of reach of page scripts
- **so that** a malicious script or framing site cannot steal my session

#### Acceptance Criteria
- **Scenario:** Security headers are present.
  - **Given:** the deployed frontend and API
  - **When:** any page or API response is fetched
  - **Then:** it includes HSTS, a Content-Security-Policy that allows only the app's own origins and the API, `X-Content-Type-Options: nosniff`, and `frame-ancestors 'none'`
- **Scenario:** The refresh token is not readable by scripts.
  - **Given:** I am signed in
  - **When:** a script on the page reads `localStorage` and `document.cookie`
  - **Then:** no refresh token is found (it lives in an httpOnly, Secure, SameSite cookie)
- **Scenario:** The app still works.
  - **Given:** the new headers and cookie are in place
  - **When:** I run the browser e2e suite
  - **Then:** every test passes, including math rendering and logo display

---

### User Story US-07 (G-07, Sev M)
- **Summary:** Keep login and AI limits consistent across servers, so attackers cannot get around them by hitting another instance or waiting for a restart.

#### Use Case
- **As a** Super Admin operating the platform on several servers
- **I want to** have the login and AI generation limits counted in one shared store
- **so that** brute-force attempts and AI cost limits hold no matter which server handles a request

#### Acceptance Criteria
- **Scenario:** The limit is shared across instances.
  - **Given:** two API instances
  - **and Given:** a login limit of 5 attempts per 5 minutes
  - **When:** an attacker makes 3 failed attempts on each instance
  - **Then:** the 6th attempt is refused, whichever instance receives it
- **Scenario:** The limit survives a restart.
  - **Given:** a user hit the AI generation limit 10 minutes ago
  - **When:** the API restarts
  - **Then:** the user is still limited until the window ends

---

### User Story US-27 (G-27, Sev L)
> Status: built 2026-12-31 with an offline list, so no password or part of one is sent anywhere.

- **Summary:** Refuse weak and breached passwords, so accounts are not opened by common guesses.

#### Use Case
- **As an** Institution Admin responsible for student data
- **I want to** have the platform refuse commonly used or known-breached passwords
- **so that** accounts cannot be opened by guessing obvious passwords

#### Acceptance Criteria
- **Scenario:** A common password is refused.
  - **Given:** I am setting a new password
  - **When:** I enter "password123"
  - **Then:** I see "This password is too common", and the password is not saved
- **Scenario:** A strong password is accepted.
  - **Given:** I am setting a new password
  - **When:** I enter a 12-character passphrase that is not on the list
  - **Then:** the password is saved
- **Scenario:** No password is sent outside.
  - **Given:** breached-password checking is on
  - **When:** a password is checked
  - **Then:** only a k-anonymity hash prefix (or an offline list) is used, and the full password never leaves the server

---

### User Story US-08 (G-08, Sev M)
- **Summary:** Let admins view and export the audit log, so they can answer "who changed this?" with evidence.

#### Use Case
- **As an** Institution Admin asked by the principal who changed a student's score
- **I want to** search my institution's audit log by person, action and date, and export it
- **so that** I can answer accountability questions and inspections with evidence

#### Acceptance Criteria
- **Scenario:** Search the log.
  - **Given:** audit events exist for my institution
  - **When:** I open Audit log and filter by action "score corrected" and the last 30 days
  - **Then:** I see matching events with time (in the institution time zone), actor, action, target and reason, newest first, 50 per page
- **Scenario:** Tenant isolation.
  - **Given:** I am an Institution Admin of institution A
  - **When:** I open the audit log
  - **Then:** I see only institution A's events
- **Scenario:** Export the results.
  - **Given:** a filtered audit view
  - **When:** I press Export CSV
  - **Then:** a CSV of the filtered events downloads, with no passwords, tokens or answer keys in it
- **Scenario:** Super Admin views across institutions.
  - **Given:** I am a Super Admin
  - **When:** I open the platform audit log
  - **Then:** I can filter by institution, and my own viewing is audited

---

## Epic E: Question authoring

### User Story US-11 (G-11, Sev M)
- **Summary:** Add short-answer and essay questions with manual marking, so teachers can test reasoning, not only recall.

#### Use Case
- **As a** Teacher setting a science exam
- **I want to** include short-answer and essay questions and mark them myself after the exam
- **so that** I can assess explanation and reasoning, which multiple choice cannot measure

#### Acceptance Criteria
- **Scenario:** Author a subjective question.
  - **Given:** I am creating a question
  - **When:** I choose type "Short answer" or "Essay" and enter the prompt, marks and an optional rubric
  - **Then:** the question saves as a draft and follows the usual review flow
- **Scenario:** Students answer in free text.
  - **Given:** a live exam with an essay question
  - **When:** a student types an answer
  - **Then:** it autosaves like other answers, up to a limit (for example 5,000 characters)
- **Scenario:** Manual marking queue.
  - **Given:** a closed exam with subjective answers
  - **When:** I open Marking
  - **Then:** I see each unmarked answer with its rubric and can award 0 up to the question's marks
- **Scenario:** Publishing waits for marking.
  - **Given:** some subjective answers are still unmarked
  - **When:** an admin tries to publish
  - **Then:** publishing is blocked with "12 answers still need marking"

---

### User Story US-12 (G-12, Sev M)
- **Summary:** Allow images in questions and options, so diagram-based questions are possible.

#### Use Case
- **As a** Teacher writing geometry and biology questions
- **I want to** attach an image to a question or to an answer option
- **so that** I can ask about diagrams, graphs and specimens that text cannot describe

#### Acceptance Criteria
- **Scenario:** Attach an image.
  - **Given:** I am editing a question
  - **When:** I upload a PNG, JPEG or WebP image of 2 MB or less
  - **Then:** the image is shown in the question preview and saved with the new version
- **Scenario:** Students see the image.
  - **Given:** an approved question with an image is in a live exam
  - **When:** a student opens that question
  - **Then:** the image loads (only for students in that attempt), with alt text for screen readers
- **Scenario:** Unsafe files are rejected.
  - **Given:** I am uploading an image
  - **When:** I choose an SVG, or a file whose content does not match its type
  - **Then:** the upload is refused with "Use PNG, JPEG or WebP"

---

### User Story US-13 (G-13, Sev L)
- **Summary:** Let staff retire outdated questions, so new exams stop drawing on them.

#### Use Case
- **As an** Institution Admin cleaning up after a syllabus change
- **I want to** retire questions that are out of date
- **so that** they are no longer picked for new exams, while past exams and results stay intact

#### Acceptance Criteria
- **Scenario:** Retire a question.
  - **Given:** an approved question
  - **When:** I press Retire and confirm
  - **Then:** it is hidden from default search, and future exam approvals no longer select it
- **Scenario:** Past exams are unaffected.
  - **Given:** a retired question pinned in a published exam
  - **When:** anyone views that exam's results or preview
  - **Then:** the question still shows correctly
- **Scenario:** Restore a question.
  - **Given:** a retired question
  - **When:** I filter for Retired and press Restore
  - **Then:** the question is selectable again

---

### User Story US-14 (G-14, Sev M)
- **Summary:** Add subject, grade and topic to the manual question form, so hand-written questions can be found and reused like AI ones.

#### Use Case
- **As a** Teacher writing questions by hand
- **I want to** set subject, grade and topics when I write a question
- **so that** my questions appear in subject filters and library matching, just like AI-generated ones

#### Acceptance Criteria
- **Scenario:** Classify a question on creation.
  - **Given:** I am creating a question manually
  - **When:** I set Subject "Mathematics", Grade "10" and Topics "fractions" and save
  - **Then:** the version stores the normalized subject, grade label and topics key
- **Scenario:** The subject filter finds it.
  - **Given:** that question has been approved
  - **When:** I search the bank with subject "mathematics"
  - **Then:** the question appears in the results
- **Scenario:** Library matching includes manual questions.
  - **Given:** the approved manual question matches a generation request
  - **When:** staff run the library-first check before generating
  - **Then:** it counts toward the institution's own available questions

---

### User Story US-15 (G-15, Sev M)
> Status: built 2026-12-31. The topic is compared with the topics written on the approved questions, ignoring case.

- **Summary:** Add topic rules to the exam blueprint, so an exam covers the syllabus as intended.

#### Use Case
- **As a** Teacher building a unit test
- **I want to** say "3 easy single-choice questions from Fractions, 2 medium from Decimals" in the blueprint
- **so that** the exam covers each topic in the proportions I planned

#### Acceptance Criteria
- **Scenario:** Add a topic rule.
  - **Given:** I am editing an exam blueprint
  - **When:** I add a rule with topic, type, difficulty and count
  - **Then:** the rule is saved and shown as "3 × single choice · easy · Fractions"
- **Scenario:** Topic shortfall.
  - **Given:** a rule that needs 3 Fractions questions while only 1 is approved
  - **When:** an admin approves the exam
  - **Then:** approval is refused with "Fractions · single choice · easy: needs 3, only 1 approved"
- **Scenario:** Selection follows the rules.
  - **Given:** a valid blueprint with topic rules
  - **When:** the exam is approved
  - **Then:** the pinned questions match each rule's topic, type, difficulty and count exactly

---

### User Story US-23 (G-23, Sev L)
> Status: covered by US-43 (syllabus-grounded generation) and US-136 (whole chapters), both built.

- **Summary:** Generate questions from an uploaded syllabus or chapter, so AI questions stick to what was taught.

#### Use Case
- **As a** Teacher with a chapter PDF from our textbook
- **I want to** upload it and generate questions based on its content
- **so that** the AI questions match what my class actually studied, which means less rejecting and editing

#### Acceptance Criteria
- **Scenario:** Upload and list documents.
  - **Given:** I am on the AI generation screen
  - **When:** I upload a PDF of 10 MB or less
  - **Then:** it appears in my institution's document list with its name, size and uploader
- **Scenario:** Generate from a document.
  - **Given:** an uploaded chapter document
  - **When:** I select it and generate 10 questions
  - **Then:** the candidates are based on the document's text, are stored as `in_review`, and the job records which document was used
- **Scenario:** No personal data is sent.
  - **Given:** a document is used for generation
  - **When:** its text is sent to the AI provider
  - **Then:** no student personal data is included, and documents from other institutions are never used

---

### User Story US-26 (G-26, Sev L)
> Status: built 2026-12-31. The page itself existed since Phase 11.

- **Summary:** Put the global library in the staff menu, so teachers can find shared questions without knowing the address.

#### Use Case
- **As a** Teacher looking for ready-made questions
- **I want to** open the Global library from the main menu
- **so that** I reuse approved shared questions instead of generating or writing new ones

#### Acceptance Criteria
- **Scenario:** The menu shows the entry.
  - **Given:** I am signed in as a Teacher or Institution Admin
  - **When:** I open the admin menu
  - **Then:** I see "Global library" and it opens the library-first search for my institution
- **Scenario:** Students never see it.
  - **Given:** I am signed in as a student
  - **When:** I view any menu
  - **Then:** there is no Global library entry

---

## Epic F: Insight and scale

### User Story US-10 (G-10, Sev M)
> Status: built 2026-12-31 (item analysis and outcome attainment were built on 2026-12-22). The index is shown from 5 students; below 10 students it compares the top and bottom third, and then only a negative value is flagged.

- **Summary:** Show how each question and topic performed, so teachers know what to reteach and which questions to fix.

#### Use Case
- **As a** Teacher reviewing a scored exam
- **I want to** see, for each question, the percentage of students who got it right and how well it separated strong from weak students, plus averages by topic
- **so that** I know which topics to reteach and which questions are confusing or broken

#### Acceptance Criteria
- **Scenario:** Per-question statistics.
  - **Given:** a scored exam with at least 5 attempts
  - **When:** I open the Analysis tab
  - **Then:** each question shows its percent correct, its discrimination index, and how often each option was chosen
- **Scenario:** Suspect questions are flagged.
  - **Given:** a question where the top third of students scored worse than the bottom third
  - **When:** the analysis loads
  - **Then:** the question is flagged "Check this question"
- **Scenario:** Topic summary.
  - **Given:** questions tagged with topics
  - **When:** I view the topic summary
  - **Then:** I see the average score per topic, sorted from lowest to highest
- **Scenario:** Scope still applies.
  - **Given:** I am a Teacher
  - **When:** I open analysis for an exam of a class I am not assigned
  - **Then:** access is refused

---

### User Story US-24 (G-24, Sev L)
> Status: built 2026-12-31 for the lists of people and exams. Lists that stay small by nature (years, departments, courses, offerings, batches) and the invitations (newest 500) are not paged.

- **Summary:** Page long lists, so screens stay fast for large institutions.

#### Use Case
- **As an** Institution Admin of a college with 3,000 students
- **I want to** have member and exam lists load in pages, with search
- **so that** the screens open quickly and I can find people without scrolling thousands of rows

#### Acceptance Criteria
- **Scenario:** The first page loads quickly.
  - **Given:** 3,000 students
  - **When:** I open People → Students
  - **Then:** the first 50 rows load in under 1 second, with a total count and Next and Previous controls
- **Scenario:** Search runs on the server.
  - **Given:** the paged student list
  - **When:** I search for "MM-DEMO-001"
  - **Then:** matches across all pages are returned
- **Scenario:** The API enforces a maximum.
  - **Given:** any list endpoint
  - **When:** a client asks for 10,000 rows
  - **Then:** the API returns at most 200 rows, with a next-page cursor

---

### User Story US-25 (G-25, Sev M)
> Status: covered by US-119 (AI requests in a queue), built 2026-12-30.

- **Summary:** Run AI generation in the background with progress, so teachers aren't stuck on a spinning screen and big batches don't time out.

#### Use Case
- **As a** Teacher generating 40 questions
- **I want to** start generation, see its progress, and come back later for the results
- **so that** I can keep working, and a slow AI provider doesn't make the request fail

#### Acceptance Criteria
- **Scenario:** Generation runs as a background job.
  - **Given:** I request 40 questions
  - **When:** I press Generate
  - **Then:** the response returns within 2 seconds with a job id, and the screen shows "Generating… 0/40"
- **Scenario:** Progress updates.
  - **Given:** a running job
  - **When:** batches finish
  - **Then:** the progress updates (for example "15/40"), and finished candidates appear for review
- **Scenario:** Leave and come back.
  - **Given:** a job is running
  - **When:** I leave and return to AI generation
  - **Then:** I see the job's current status and results
- **Scenario:** A failure is explained.
  - **Given:** the provider rejects the API key
  - **When:** the job fails
  - **Then:** the job shows "failed" with a readable reason, and no partial duplicates are stored
