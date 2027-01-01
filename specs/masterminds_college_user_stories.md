# MasterMinds: user stories for colleges and universities

> Source: requirements discussion on 2026-12-18. MasterMinds is for **colleges and universities**, not schools.
> Format: Mike Cohn's use case plus Gherkin acceptance criteria, the same as `masterminds_user_stories.md`. Each scenario has one When and one Then.
> **Pri** is the build priority: P1 comes first.
> Numbering continues from the gap register stories (US-01 to US-27). Decision records are in `docs/adr/`.

## Assumptions (recommended defaults, agreed 2026-12-18)

These were chosen on the product owner's instruction ("use your recommendations"). Change one here first, then update the stories that cite it.

| # | Topic | Assumption |
|---|-------|------------|
| A1 | Tenant | Each tenant is **one college**. A university with affiliated colleges is out of scope for now; the model must not block adding a university level later. |
| A2 | Results scope | MasterMinds runs online exams and combines them into **internal assessment marks per course** using exam weightage. SGPA/CGPA, grade points and transcripts are **out of scope**. |
| A3 | AI limit | A **monthly budget in ₹ per college**. Usage is converted from tokens with a price per model. Warnings at **80%**, **hard stop at 100%**. The Super Admin can raise the limit or add a one-off top-up. Global library generation uses a separate platform budget. |
| A4 | Load target | The largest single exam is **1,000 students starting within 60 seconds**. Year 1 is about **20 colleges** and **20,000 students**. |
| A5 | Login | **One login page** for everyone: email or roll number, plus password. For a roll number, the college comes from the college link (`/login?college=CODE`), the last college used on this device, or a "Find your college" search. Subdomains per college are not used yet. Google/Microsoft sign-in comes later (P3). |
| A6 | Design | There is no existing brand, so use a neutral academic palette with the college's logo where it exists. Student screens are **phone-first**. Accessibility target: **WCAG 2.1 AA**. Light and dark themes. |
| A7 | AI scope | Generation works for **any discipline**. Engineering, sciences and management are tested first. Every question carries a **Bloom's level** and, when the course defines them, a **Course Outcome (CO)**. |
| A8 | Ages | College students are treated as adults. Parental consent features are not needed. Data protection (access, correction, erasure) is still a separate future epic. |

## Story map

| Epic | Stories |
|------|---------|
| G. College academic model | US-28, US-29, US-30, US-31, US-32, US-33, US-34, US-35 |
| H. AI cost limits per college | US-36, US-37, US-38, US-39 |
| I. Generic AI question generation | US-40, US-41, US-42, US-43 |
| J. Platform user management | US-44, US-45, US-46, US-57, US-58, US-59 |
| K. Sign-in and UI/UX redesign | US-47, US-48, US-49, US-50, US-51, US-52, US-53 |
| L. Load testing and capacity | US-54, US-55, US-56 |
| M. College AI chatbot (proposed) | US-60, US-61, US-62, US-63, US-64, US-65 |
| N to S. Android and iOS app (proposed) | US-66 to US-105, in `masterminds_mobile_app_user_stories.md` |

**Suggested order:**
1. **P1 foundation:** US-34 (data migration plan), US-28 to US-32, US-47, US-48, US-50.
2. **P1 cost and admin:** US-36, US-37, US-44, US-45.
3. **P2:**
   - Academic: US-33, US-35.
   - AI budgets and generation: US-38, US-39, US-40, US-41, US-42.
   - Users and sign-in: US-46, US-49.
   - Screens: US-51, US-52.
   - Load testing: US-54 to US-56. Run a baseline load test early (US-54) on the current system.
4. **P3:** US-43, US-53.

**Gap register stories this changes:**
- **US-16** (multi-class exams) is replaced by **US-32**.
- **US-23** (documents UI) is replaced by **US-43**.
- **US-14** (subject, grade and topics on manual questions) now means course, CO and Bloom's level (**US-42**).
- **US-21** (student change-password screen) becomes part of **US-52**.

---

## Epic G: College academic model

### User Story US-28 (Pri P1)
- **Summary:** Define programmes under departments, so the college's structure matches how it really runs.

#### Use Case
- **As a** College Admin
- **I want to** create programmes (for example "B.Tech Computer Science", UG, 8 semesters, Regulation 2023) under a department
- **so that** courses, batches and exams are organised the way my college already works

#### Acceptance Criteria
- **Scenario:** Create a programme.
  - **Given:** a department "CSE" exists
  - **When:** I create a programme with name, code, level (UG, PG, Diploma or PhD), number of semesters (1–12) and regulation
  - **Then:** the programme is listed under CSE with semesters 1 to N available
- **Scenario:** Programme codes are unique within a college.
  - **Given:** a programme with code "BTCSE" exists in my college
  - **When:** I create another programme with code "BTCSE"
  - **Then:** saving is refused with "A programme with this code already exists"
- **Scenario:** A programme in use cannot be deleted.
  - **Given:** a programme that has batches or courses
  - **When:** I try to delete it
  - **Then:** deletion is refused with a message saying what still uses it

---

### User Story US-29 (Pri P1)
- **Summary:** Keep a course catalogue with codes, credits and types per programme and semester.

#### Use Case
- **As a** College Admin
- **I want to** maintain courses with code, title, credits, type (theory, lab, project or elective) and the programme semester they belong to
- **so that** exams, faculty assignments and AI generation all refer to the same official course

#### Acceptance Criteria
- **Scenario:** Add a course to a programme semester.
  - **Given:** programme "B.Tech CSE" with 8 semesters
  - **When:** I add course "CS301 Operating Systems", 4 credits, theory, semester 5
  - **Then:** it appears in the semester-5 course list of that programme
- **Scenario:** Shared courses.
  - **Given:** course "MA101 Engineering Mathematics" is taught in several programmes
  - **When:** I link the existing course to another programme's semester 1
  - **Then:** both programmes list it, and only one course record exists
- **Scenario:** Course codes are unique per regulation.
  - **Given:** "CS301" exists under Regulation 2023
  - **When:** I add another "CS301" under Regulation 2023
  - **Then:** saving is refused with "This course code already exists for this regulation"

---

### User Story US-30 (Pri P1)
- **Summary:** Organise students into batches and sections and record each student's programme and current semester.

#### Use Case
- **As a** College Admin
- **I want to** create batches (for example "2023–27") with sections, and give every student a roll number, programme, batch, section and current semester
- **so that** I can find any student and target exams by the cohort they belong to

#### Acceptance Criteria
- **Scenario:** Create a batch with sections.
  - **Given:** programme "B.Tech CSE"
  - **When:** I create batch "2023–27" with sections A, B and C
  - **Then:** the three sections are available for enrolment and for exams
- **Scenario:** Import students with their academic details.
  - **Given:** a CSV with roll number, name, email, programme code, batch, section and current semester
  - **When:** I import it
  - **Then:** each valid row creates or updates the student, and invalid rows appear in the error report with the reason
- **Scenario:** Promote a batch to the next semester.
  - **Given:** batch "2023–27" is in semester 4
  - **When:** I promote the batch at the end of the term
  - **Then:** its students move to semester 5, and their semester-4 records stay unchanged

---

### User Story US-31 (Pri P1)
- **Summary:** Offer courses each term and register students, including electives, so each course knows exactly who takes it.

#### Use Case
- **As a** College Admin or HoD
- **I want to** create a course offering for a term (course, sections and faculty) and register students in it
- **so that** each faculty member sees their students and exams reach exactly the registered students

#### Acceptance Criteria
- **Scenario:** Core courses register a whole section.
  - **Given:** core course CS301 in semester 5
  - **When:** I create an offering for term "Odd 2026" for sections A and B with Dr. Rao as faculty
  - **Then:** all students of sections A and B are registered and Dr. Rao sees the offering
- **Scenario:** Electives register chosen students only.
  - **Given:** elective "CS351 Machine Learning" offered to batch 2023–27
  - **When:** I register 40 students from sections A, B and C
  - **Then:** only those 40 students are registered for the offering
- **Scenario:** Faculty see only their offerings.
  - **Given:** Dr. Rao teaches CS301 only
  - **When:** Dr. Rao opens Courses
  - **Then:** CS301 is listed and no other course is

---

### User Story US-32 (Pri P1)
- **Summary:** Target an exam at a course offering, across sections, with an exam type and weightage. This replaces US-16.

#### Use Case
- **As a** Faculty member
- **I want to** create an exam for my course offering, with a type (CIA-1, CIA-2, Mid-semester, End-semester, Quiz, Practical) and a weightage
- **so that** every registered student, in any section, can take it, and the marks count correctly toward internal assessment

#### Acceptance Criteria
- **Scenario:** An exam reaches all registered students.
  - **Given:** CS301 is offered to sections A and B (120 students)
  - **When:** an approved CIA-1 exam for that offering is scheduled
  - **Then:** all 120 students see it in their portal, and no other student does
- **Scenario:** Electives work across sections.
  - **Given:** elective CS351 with 40 students from three sections
  - **When:** its quiz is scheduled
  - **Then:** exactly those 40 students see it
- **Scenario:** Weightage is required for internal assessment types.
  - **Given:** I create an exam of type CIA-1
  - **When:** I save it without a weightage
  - **Then:** saving is refused with "Enter a weightage between 0 and 100"
- **Scenario:** Existing exams keep working.
  - **Given:** an exam created before this change, targeted at a class group
  - **When:** the migration runs
  - **Then:** the exam still reaches the same students and keeps its results

---

### User Story US-33 (Pri P2)
- **Summary:** Add a Head of Department role that manages only their own department.

#### Use Case
- **As a** College Admin
- **I want to** make a faculty member HoD of a department
- **so that** they can approve exams and manage courses and faculty for that department without full college admin rights

#### Acceptance Criteria
- **Scenario:** An HoD approves exams in their department.
  - **Given:** Dr. Iyer is HoD of CSE
  - **When:** a CSE exam is awaiting approval
  - **Then:** Dr. Iyer can approve or reject it
- **Scenario:** An HoD cannot act outside their department.
  - **Given:** Dr. Iyer is HoD of CSE
  - **When:** Dr. Iyer tries to approve an ECE exam
  - **Then:** the request is refused (403) and the attempt is audited
- **Scenario:** College-wide settings stay with the College Admin.
  - **Given:** Dr. Iyer is HoD
  - **When:** Dr. Iyer opens the college profile, AI budget or audit log settings
  - **Then:** those pages are not available

---

### User Story US-34 (Pri P1)
- **Summary:** Switch the product to college terminology and migrate existing data without losing anything.

#### Use Case
- **As a** College Admin with data created under the old school-style model
- **I want to** have grade levels, class groups and enrolments moved to programmes, semesters, batches, sections and registrations
- **so that** my existing exams, attempts and results keep working after the redesign

#### Acceptance Criteria
- **Scenario:** Existing data is mapped.
  - **Given:** grade levels of kind `college_year`, class groups and active enrolments
  - **When:** the migration runs
  - **Then:** each class group becomes a section, each enrolment becomes a registration, and every row count and exam result is unchanged
- **Scenario:** The migration can be rehearsed.
  - **Given:** a copy of the staging database
  - **When:** the migration runs, is rolled back and runs again
  - **Then:** every run ends with the same data and no errors
- **Scenario:** No school wording remains.
  - **Given:** any page of the app
  - **When:** a College Admin, Faculty member or student views it
  - **Then:** it says college terms (programme, semester, section, faculty, course), not school terms (grade, class, teacher, school)

---

### User Story US-35 (Pri P2)
- **Summary:** Combine exam marks into internal assessment marks per course, using each exam's weightage.

#### Use Case
- **As a** Faculty member
- **I want to** see each student's internal assessment mark for my course, computed from the weighted exams
- **so that** I can submit internal marks without a separate spreadsheet

#### Acceptance Criteria
- **Scenario:** Weighted marks are computed.
  - **Given:** CS301 has CIA-1 (weight 20, out of 50) and CIA-2 (weight 20, out of 50), and the internal maximum is 40
  - **When:** a student scored 40/50 and 30/50
  - **Then:** their internal mark is 28.0 / 40 (16.0 + 12.0)
- **Scenario:** Missing exams are shown, not hidden.
  - **Given:** a student who missed CIA-2
  - **When:** I open the internal marks sheet
  - **Then:** CIA-2 shows "Absent" and the total counts it as 0, marked as incomplete
- **Scenario:** Export.
  - **Given:** the internal marks sheet for CS301
  - **When:** I export it
  - **Then:** I get a CSV with roll number, name, each exam's marks and the internal total

---

## Epic H: AI cost limits per college

### User Story US-36 (Pri P1)
- **Summary:** Give each college a monthly AI budget in rupees, set by the Super Admin.

#### Use Case
- **As a** Super Admin
- **I want to** set a monthly AI budget in ₹ for each college, with a default for new colleges and a price per AI model
- **so that** AI costs are predictable and no college can run up an unlimited bill

#### Acceptance Criteria
- **Scenario:** Set a college budget.
  - **Given:** college "ABC Engineering"
  - **When:** I set its monthly AI budget to ₹2,000
  - **Then:** the budget applies from now, and the change is audited with the old and new values
- **Scenario:** New colleges get the default.
  - **Given:** the platform default budget is ₹1,000
  - **When:** a new college is created
  - **Then:** its budget is ₹1,000
- **Scenario:** Usage is valued in rupees.
  - **Given:** a model priced at ₹X per million input tokens and ₹Y per million output tokens
  - **When:** a generation job finishes
  - **Then:** the job records its tokens and their cost in ₹, and the college's monthly spend increases by that cost

---

### User Story US-37 (Pri P1)
- **Summary:** Refuse AI generation once a college's budget is used up, even when many faculty generate at once.

#### Use Case
- **As a** College Admin
- **I want to** have generation stop when our monthly AI budget is reached
- **so that** we never spend more than agreed

#### Acceptance Criteria
- **Scenario:** Estimated cost is reserved first.
  - **Given:** ₹100 of budget remains
  - **When:** a faculty member requests generation estimated at ₹30
  - **Then:** ₹30 is reserved before calling the AI provider, and the reservation is replaced by the actual cost when the job ends
- **Scenario:** A request over the remaining budget is refused.
  - **Given:** ₹10 of budget remains
  - **When:** a faculty member requests generation estimated at ₹30
  - **Then:** the request is refused with "Your college's AI budget for this month is used up. Ask your College Admin.", and no provider call is made
- **Scenario:** Parallel requests cannot overspend.
  - **Given:** ₹50 remains and two faculty members each request ₹30 at the same moment
  - **When:** both requests are processed
  - **Then:** one succeeds and the other is refused
- **Scenario:** The budget resets monthly.
  - **Given:** the budget was used up in November
  - **When:** the first generation request of December arrives (college time zone)
  - **Then:** it is checked against December's budget

---

### User Story US-38 (Pri P2)
- **Summary:** Warn before the budget runs out and let the Super Admin add a top-up.

#### Use Case
- **As a** College Admin
- **I want to** be warned at 80% of the AI budget and to ask for a top-up
- **so that** generation is not blocked during question-paper preparation without notice

#### Acceptance Criteria
- **Scenario:** Warning at 80%.
  - **Given:** the college's spend this month passes 80% of its budget
  - **When:** the job that crossed it finishes
  - **Then:** the College Admins and the Super Admin get one email each (not one per job), and the AI page shows a warning banner
- **Scenario:** One-off top-up.
  - **Given:** a college has used 100% of ₹2,000
  - **When:** the Super Admin adds a ₹500 top-up for this month, with a reason
  - **Then:** ₹500 more can be spent this month, and the top-up is audited with the reason

---

### User Story US-39 (Pri P2)
- **Summary:** Show AI usage and cost by college, faculty member and month.

#### Use Case
- **As a** College Admin or Super Admin
- **I want to** see AI spend by month, by faculty member and by course
- **so that** I can see where the budget goes and plan the next semester

#### Acceptance Criteria
- **Scenario:** College view.
  - **Given:** I am a College Admin
  - **When:** I open AI usage
  - **Then:** I see this month's spend against the budget, a 6-month history, and spend per faculty member and per course, for my college only
- **Scenario:** Platform view.
  - **Given:** I am the Super Admin
  - **When:** I open AI usage
  - **Then:** I see spend per college, colleges above 80%, and the platform budget used by the global library

---

## Epic I: Generic AI question generation

### User Story US-40 (Pri P2)
- **Summary:** Generate questions for any course or subject, with free-text instructions.

#### Use Case
- **As a** Faculty member in any discipline
- **I want to** generate questions for a course from the catalogue, or for a subject I type, with my own instructions
- **so that** AI generation works for engineering, science, management or arts alike

#### Acceptance Criteria
- **Scenario:** Generate for a catalogue course.
  - **Given:** my offering of "CS301 Operating Systems"
  - **When:** I generate 10 questions on "Deadlocks" with the instruction "application-based, with short scenarios"
  - **Then:** 10 candidates arrive in review, tagged with CS301 and the topic
- **Scenario:** Generate for a free-text subject.
  - **Given:** a subject not in the catalogue, "Indian Contract Act"
  - **When:** I generate 5 questions on "Consideration"
  - **Then:** 5 candidates arrive in review, tagged with that subject
- **Scenario:** Instructions are limited and safe.
  - **Given:** an instruction longer than 500 characters
  - **When:** I submit the request
  - **Then:** it is refused with "Instructions can be up to 500 characters", and no student data is ever included in the prompt

---

### User Story US-41 (Pri P2)
- **Summary:** Ask for a mix of question types and difficulties in one request.

#### Use Case
- **As a** Faculty member preparing a paper
- **I want to** request, for example, "10 MCQ + 5 numerical, 40% easy, 40% medium, 20% hard" in one go
- **so that** I don't have to run several separate generations

#### Acceptance Criteria
- **Scenario:** Mixed request.
  - **Given:** a request for 10 single-answer MCQs and 5 numerical questions with a 40/40/20 difficulty split
  - **When:** the job finishes
  - **Then:** the candidates match the requested counts per type, and the difficulty split is within one question of the requested split
- **Scenario:** The cost estimate covers the whole mix.
  - **Given:** a mixed request
  - **When:** the budget check runs (US-37)
  - **Then:** the estimate covers every part of the mix, and a refusal names the whole request, not a part

---

### User Story US-42 (Pri P2)
- **Summary:** Tag every question with a Bloom's level and Course Outcome, and filter and build papers by them.

#### Use Case
- **As a** Faculty member in an NBA/NAAC-accredited department
- **I want to** define Course Outcomes for my course and have every question tagged with a CO and a Bloom's level
- **so that** my question papers show CO coverage for accreditation

#### Acceptance Criteria
- **Scenario:** Define COs.
  - **Given:** course CS301
  - **When:** I add CO1 to CO5 with descriptions
  - **Then:** they are available on every CS301 question form and generation request
- **Scenario:** AI tags questions.
  - **Given:** CS301 has COs
  - **When:** AI generates questions for CS301
  - **Then:** each candidate has one Bloom's level (Remember to Create) and one CO from the course list, and the reviewer can change either
- **Scenario:** Manual questions have the same fields.
  - **Given:** the manual question form
  - **When:** I create a question
  - **Then:** I can set course, topic, CO and Bloom's level (this replaces US-14)
- **Scenario:** Coverage on the exam.
  - **Given:** an approved exam
  - **When:** staff open its preview
  - **Then:** they see marks per CO and per Bloom's level

---

### User Story US-43 (Pri P3)
- **Summary:** Ground AI generation in an uploaded syllabus, stored safely. This replaces US-23.

#### Use Case
- **As a** Faculty member
- **I want to** upload a syllabus or unit notes (PDF or text) for my course and generate questions from them
- **so that** the questions match what was actually taught

#### Acceptance Criteria
- **Scenario:** Files survive restarts.
  - **Given:** an uploaded syllabus PDF
  - **When:** the backend is redeployed or restarted
  - **Then:** the file can still be downloaded (it is stored in object storage, not on the server's disk)
- **Scenario:** Generate from a document.
  - **Given:** an uploaded syllabus for CS301 Unit 3
  - **When:** I generate 10 questions from it
  - **Then:** the request sends only extracted text from that document (no student data), and each candidate notes which section it came from
- **Scenario:** Large documents are bounded.
  - **Given:** a document whose text is longer than the allowed size
  - **When:** I generate from it
  - **Then:** I am asked to pick specific pages or sections, and nothing is sent until I do

---

## Epic J: Platform user management

### User Story US-44 (Pri P1)
- **Summary:** Let the Super Admin create a staff member or student in any college.

#### Use Case
- **As a** Super Admin onboarding or supporting a college
- **I want to** create a user in any college with one or more roles (College Admin, HoD, Faculty, Student) or a platform role (Central Academic Reviewer)
- **so that** I can set colleges up and fix access problems without waiting for the college

#### Acceptance Criteria
- **Scenario:** Create a faculty member.
  - **Given:** college "ABC Engineering"
  - **When:** I create "Dr. Rao" with email and role Faculty in department CSE
  - **Then:** the user exists in that college, gets a set-password email (or a one-time link is shown if email is off), and the action is audited with the college ID
- **Scenario:** Create a student.
  - **Given:** college "ABC Engineering"
  - **When:** I create a student with roll number, programme, batch and section
  - **Then:** the student can sign in with roll number and password once the password is set
- **Scenario:** Duplicates are refused.
  - **Given:** roll number "23CS001" exists in that college
  - **When:** I create another student with "23CS001" there
  - **Then:** saving is refused with "This roll number is already used in this college"

---

### User Story US-45 (Pri P1)
- **Summary:** Let the Super Admin bulk-import users into a chosen college.

#### Use Case
- **As a** Super Admin onboarding a new college
- **I want to** upload a CSV of faculty or students into that college, with a preview and error report
- **so that** a whole college can be set up in minutes

#### Acceptance Criteria
- **Scenario:** Preview before import.
  - **Given:** a CSV of 500 students for "ABC Engineering"
  - **When:** I upload it
  - **Then:** I see how many rows will be created, updated or rejected before anything is saved
- **Scenario:** Import is retryable.
  - **Given:** an import that stopped halfway
  - **When:** I run the same file again
  - **Then:** already-imported rows are not duplicated
- **Scenario:** Audited per college.
  - **Given:** a completed import
  - **When:** the college's audit log is viewed
  - **Then:** it shows one import entry by the Super Admin with the counts, and no passwords

---

### User Story US-46 (Pri P2)
- **Summary:** Let the Super Admin find, disable and recover any user account across colleges.

#### Use Case
- **As a** Super Admin handling a support request
- **I want to** search users across colleges and send an access link, disable or re-enable an account, or change roles
- **so that** I can resolve account problems quickly and traceably

#### Acceptance Criteria
- **Scenario:** Search across colleges.
  - **Given:** users in several colleges
  - **When:** I search for part of a name, email or roll number
  - **Then:** I see matching users with their college and roles, 50 per page
- **Scenario:** Disable an account.
  - **Given:** an active faculty account
  - **When:** I disable it with a reason
  - **Then:** the user is signed out everywhere, cannot sign in, and the action is audited with the reason
- **Scenario:** College Admins keep their own screen.
  - **Given:** I am a College Admin
  - **When:** I open People
  - **Then:** I can manage only my own college's users, as today

---

### User Story US-57 (Pri P1)
- **Summary:** Let the Super Admin reset any user's password, and a College Admin reset their students' passwords, from the portal.

> Status: built 2026-12-24, with the owner's scope: College Admins for students, Super Admin for any user, by link or by setting a password. Constraints and open questions: `docs/product/password-reset.md`.
> Today's "Send access link" (US-46) leaves the current password working. A reset ends it.

#### Use Case
- **As a** Super Admin (any user) or College Admin (my students) handling a forgotten or leaked password
- **I want to** send a one-time link or set a new password
- **so that** the old password stops working and the user can get back in

#### Acceptance Criteria
- **Scenario:** Reset a password.
  - **Given:** an active user with an email address
  - **When:** I choose "Reset password" and enter a reason
  - **Then:** the old password stops working, the user is signed out everywhere, earlier links end, and a one-time link valid for 7 days is emailed
- **Scenario:** The user has no email address, or email cannot be sent.
  - **Given:** an active student with only a roll number
  - **When:** I reset their password
  - **Then:** the one-time link is shown to me once, to pass on to the student
- **Scenario:** A reason is needed.
  - **Given:** the reset dialog is open
  - **When:** I confirm with a reason shorter than 3 characters
  - **Then:** nothing changes and I see "A reason is required"
- **Scenario:** The student is writing an exam.
  - **Given:** a student with an exam attempt in progress
  - **When:** I reset their password
  - **Then:** the reset is refused with "This student is writing an exam. Try again after it ends."
- **Scenario:** Accounts that cannot be reset here.
  - **Given:** my own account, another Super Admin, or a pending or disabled account
  - **When:** I try to reset it
  - **Then:** the reset is refused with the reason
- **Scenario:** Resets are traceable.
  - **Given:** a completed reset
  - **When:** I open the audit log
  - **Then:** I see who reset which account, when and why, with no password, link or email address
- **Scenario:** Set a new password.
  - **Given:** a user who cannot use a link
  - **When:** I set a new password of at least 8 characters
  - **Then:** they can sign in with it, but must choose their own password before doing anything else
- **Scenario:** College Admins reset only their own students.
  - **Given:** I am a College Admin
  - **When:** I try to reset faculty, another admin or another college's student
  - **Then:** it is refused
- **Scenario:** A student account that is also used in another college.
  - **Given:** I am a College Admin of one of the colleges
  - **When:** I reset it
  - **Then:** it is refused with "Ask the Super Admin to reset it"
- **Scenario:** Faculty and students cannot use it.
  - **Given:** I am faculty or a student
  - **When:** I call the reset
  - **Then:** it is refused with 403

---

### User Story US-58 (Pri P2)
- **Summary:** Let the Super Admin reset passwords for all users of one college at once, for example after a leak.

> Status: built 2026-12-27. Constraints: `docs/product/password-reset.md`.

#### Use Case
- **As a** Super Admin responding to a security incident
- **I want to** reset the passwords of everyone in a college, or only its students or staff
- **so that** leaked passwords stop working without resetting accounts one by one

#### Acceptance Criteria
- **Scenario:** Preview before resetting.
  - **Given:** a college with students and staff
  - **When:** I choose the college and "All users", "Students" or "Staff"
  - **Then:** I see how many accounts will be reset, how many have no email, and how many are skipped and why, with nothing changed
- **Scenario:** Confirm on purpose.
  - **Given:** the preview is shown
  - **When:** I confirm with the college code, a reason and a current authenticator code
  - **Then:** every listed account's old password stops working, those users are signed out, and emails are queued
- **Scenario:** A wrong confirmation changes nothing.
  - **Given:** the preview is shown
  - **When:** I confirm with a wrong college code or authenticator code
  - **Then:** the reset is refused and no account changes
- **Scenario:** Exams are protected.
  - **Given:** the college has an exam live now or starting within 24 hours
  - **When:** I confirm a reset that includes students
  - **Then:** it is refused and names the exam
- **Scenario:** Users without an email address.
  - **Given:** some reset accounts have no email
  - **When:** the reset finishes
  - **Then:** I can download one CSV, once, with their roll numbers and one-time links
- **Scenario:** Protected accounts are skipped.
  - **Given:** the college includes my own account, a Super Admin, or pending or disabled accounts
  - **When:** the reset runs
  - **Then:** those accounts are unchanged and counted as skipped
- **Scenario:** Follow delivery.
  - **Given:** a reset is sending emails
  - **When:** I open it
  - **Then:** I see how many emails were sent, are waiting or failed
- **Scenario:** Repeating a request is safe.
  - **Given:** a reset I already confirmed
  - **When:** the same request is sent again
  - **Then:** no account is reset twice and I see the first result

### User Story US-59 (Pri P1)
- **Summary:** Let the Super Admin add NVIDIA, OpenAI and Claude keys from the portal, and let a college use its own key.

> Status: built 2026-12-24. A College Admin enters the college's own key; the Super Admin can turn this off per college but never sees the key.

#### Use Case
- **As a** Super Admin (platform keys) or College Admin (my college's own key)
- **I want to** add, test, switch and remove AI provider keys in the portal
- **so that** the AI provider can change without a server change, and a college with its own account can use it

#### Acceptance Criteria
- **Scenario:** Add a platform key.
  - **Given:** the server has an encryption secret
  - **When:** the Super Admin saves an OpenAI key and a model and chooses to use it
  - **Then:** the key is stored encrypted, tested, shown only by its last 4 characters, and used for question generation
- **Scenario:** A college uses its own key.
  - **Given:** a College Admin has saved the college's key
  - **When:** staff of that college generate questions
  - **Then:** the college's key is used, the platform's AI budget is neither checked nor charged, and no other college or the global library uses that key
- **Scenario:** The key stops working.
  - **Given:** a college's own key was revoked at the provider
  - **When:** staff generate questions
  - **Then:** the request fails with a clear message and the platform's key is not used in its place
- **Scenario:** The Super Admin turns off own keys for a college.
  - **Given:** the college uses its own key
  - **When:** the Super Admin turns it off
  - **Then:** the platform's key and budget apply again, and the College Admin can still remove the saved key

---

## Epic K: Sign-in and UI/UX redesign

### User Story US-47 (Pri P1)
- **Summary:** One sign-in page for everyone, which sends each user to the right place.

#### Use Case
- **As a** student, faculty member, College Admin or Super Admin
- **I want to** sign in on one page with my email or roll number and my password
- **so that** I don't have to know which portal is mine

#### Acceptance Criteria
- **Scenario:** Staff sign in with email.
  - **Given:** a faculty account with email "rao@abc.edu.in"
  - **When:** they sign in on `/login` with email and password
  - **Then:** they land on the faculty dashboard
- **Scenario:** Students sign in with roll number.
  - **Given:** student "23CS001" of college ABC, with the college already chosen
  - **When:** they sign in on `/login` with roll number and password
  - **Then:** they land on the student dashboard
- **Scenario:** Old links still work.
  - **Given:** a bookmark to `/admin` or `/student` while signed out
  - **When:** it is opened
  - **Then:** it redirects to `/login` and returns to the bookmarked page after sign-in
- **Scenario:** Errors don't reveal accounts.
  - **Given:** a wrong password or an unknown user
  - **When:** sign-in fails
  - **Then:** the same message "Email/roll number or password is incorrect" is shown, and rate limiting still applies

---

### User Story US-48 (Pri P1)
- **Summary:** Work out a student's college without making them type a code every time.

#### Use Case
- **As a** student
- **I want to** have my college already selected when I sign in
- **so that** I only type my roll number and password

#### Acceptance Criteria
- **Scenario:** College link.
  - **Given:** my college shares the link `/login?college=ABC`
  - **When:** I open it
  - **Then:** the sign-in page shows my college's name and logo, and asks only for roll number and password
- **Scenario:** Remembered on this device.
  - **Given:** I signed in successfully before on this device
  - **When:** I open `/login`
  - **Then:** my college is pre-selected, with a "Not your college?" link to change it
- **Scenario:** Find your college.
  - **Given:** no college is selected
  - **When:** I type at least 3 letters of my college's name or city
  - **Then:** I see matching active colleges (name, city, logo) and can pick mine, and disabled colleges are not listed

---

### User Story US-49 (Pri P2)
- **Summary:** Let people who belong to more than one college switch between them.

#### Use Case
- **As a** visiting faculty member who teaches at two colleges
- **I want to** switch between my colleges after signing in
- **so that** I can work in both without separate accounts

#### Acceptance Criteria
- **Scenario:** Choose a college.
  - **Given:** I am faculty in colleges ABC and XYZ
  - **When:** I sign in
  - **Then:** I land in the college I used last, and a college switcher lists both
- **Scenario:** Data follows the chosen college.
  - **Given:** I switched to XYZ
  - **When:** I open Exams, Courses or Results
  - **Then:** I see only XYZ's data (no page uses "the first college" any more)

---

### User Story US-50 (Pri P1)
- **Summary:** Build a design system so every screen looks and behaves consistently and meets WCAG 2.1 AA.

#### Use Case
- **As a** user of any role
- **I want to** have consistent, accessible screens in light and dark themes
- **so that** the product is easy to learn, readable, and usable with a keyboard or screen reader

#### Acceptance Criteria
- **Scenario:** Tokens and components.
  - **Given:** the design system
  - **When:** a page is built
  - **Then:** it uses shared tokens (colour, type, spacing, radius) and shared components (button, field, table, dialog, toast, badge, tabs, empty and error states)
- **Scenario:** Accessibility checks pass.
  - **Given:** the redesigned login, student dashboard and exam screens
  - **When:** an automated accessibility check (axe) runs in the browser tests
  - **Then:** it reports no serious or critical issues, and text contrast is at least 4.5:1
- **Scenario:** College branding.
  - **Given:** a college with a logo
  - **When:** its users sign in
  - **Then:** the college logo and name appear in the header

---

### User Story US-51 (Pri P2)
- **Summary:** Make the exam-taking screen work well on a phone.

#### Use Case
- **As a** student taking an exam on my phone
- **I want to** read questions, answer, see the timer and move between questions comfortably on a small screen
- **so that** I am not disadvantaged by not having a laptop

#### Acceptance Criteria
- **Scenario:** Phone layout.
  - **Given:** a screen 360 px wide
  - **When:** I open an exam attempt
  - **Then:** there is no sideways scrolling, options are tap targets at least 44 px tall, and the timer stays visible
- **Scenario:** Question navigator.
  - **Given:** a 40-question exam on a phone
  - **When:** I open the navigator
  - **Then:** I see answered, unanswered and flagged questions and can jump to any of them
- **Scenario:** Autosave status is visible.
  - **Given:** I answer while offline
  - **When:** the answer is queued (US-19)
  - **Then:** a visible "Saved on this device, will retry" status shows, and changes to "Saved" when it reaches the server

---

### User Story US-52 (Pri P2)
- **Summary:** Redesign the dashboards for each role around college work.

#### Use Case
- **As a** student, faculty member, College Admin or Super Admin
- **I want to** see a dashboard focused on my next tasks
- **so that** I can do my common work in one or two clicks

#### Acceptance Criteria
- **Scenario:** Student dashboard.
  - **Given:** I am a student
  - **When:** I open my dashboard
  - **Then:** I see upcoming and live exams by course, released results, and a profile with change-password (this replaces US-21)
- **Scenario:** Faculty dashboard.
  - **Given:** I am faculty
  - **When:** I open my dashboard
  - **Then:** I see my course offerings, exams by status, questions waiting for review, and this month's AI usage for my courses
- **Scenario:** College Admin dashboard.
  - **Given:** I am a College Admin
  - **When:** I open my dashboard
  - **Then:** I see exams awaiting approval, live exams, pending registrations, and the AI budget status
- **Scenario:** Platform dashboard.
  - **Given:** I am the Super Admin
  - **When:** I open my dashboard
  - **Then:** I see colleges by status, pending registrations, colleges above 80% AI budget, and recent platform audit events

---

### User Story US-53 (Pri P3)
> Status: withdrawn 2027-01-01 (owner decision). It was built on 2026-12-31 and removed before anybody used it. People sign in with their password.

- **Summary:** Sign in with the college's Google Workspace or Microsoft account.

#### Use Case
- **As a** student or faculty member whose college issues Google or Microsoft accounts
- **I want to** sign in with that account
- **so that** I don't need another password

#### Acceptance Criteria
- **Scenario:** College enables it.
  - **Given:** the College Admin enabled Google sign-in for the domain "abc.edu.in"
  - **When:** a user with an "@abc.edu.in" Google account chooses "Sign in with Google"
  - **Then:** they are signed in to their existing MasterMinds account with the same email
- **Scenario:** Unknown accounts are not created automatically.
  - **Given:** a Google account whose email has no MasterMinds user
  - **When:** it is used to sign in
  - **Then:** sign-in is refused with "No account for this email. Ask your college admin."
- **Scenario:** Super Admin MFA still applies.
  - **Given:** a Super Admin
  - **When:** they sign in with an external provider
  - **Then:** they are still asked for their MasterMinds MFA code

---

## Epic L: Load testing and capacity

### User Story US-54 (Pri P2, baseline early)
- **Summary:** A repeatable load-test suite for the real exam peaks.

#### Use Case
- **As the** platform owner
- **I want to** run a scripted load test (Locust) for exam start, autosave, submit and staff reports
- **so that** I know the system's limits before a college runs a large exam

#### Acceptance Criteria
- **Scenario:** Synthetic test data.
  - **Given:** an empty performance database
  - **When:** the seed script runs
  - **Then:** it creates a synthetic college, 1,000 students, a live exam with 40 questions and their passwords, and no real personal data
- **Scenario:** The start-burst scenario.
  - **Given:** the seeded exam
  - **When:** 1,000 simulated students sign in and start within 60 seconds, then autosave every 15 seconds for 20 minutes, then submit
  - **Then:** the report shows requests per second, p50/p95/p99 latency and error rate for each endpoint
- **Scenario:** No answers are lost.
  - **Given:** the run has finished
  - **When:** the verification step compares answers sent with answers stored
  - **Then:** every answer the tool saw acknowledged is stored, and every attempt is submitted exactly once

---

### User Story US-55 (Pri P2)
> Status: partly built 2026-12-31: a rehearsal with several API instances on one computer (`loadtest/cluster.py`) and a check of the pass criteria. Open, because it needs the owner's servers: the run with 1,000 students, the capacity plan and its monthly cost.

- **Summary:** Test behind a load balancer with several API instances in a production-like environment and agree the pass criteria.

#### Use Case
- **As the** platform owner
- **I want to** run the load test against a separate environment with 2 or more API instances behind the load balancer
- **so that** the results reflect production and prove the app is safe with several instances

#### Acceptance Criteria
- **Scenario:** Separate environment.
  - **Given:** the performance environment
  - **When:** a load test runs
  - **Then:** it uses its own database and never staging or production data
- **Scenario:** Several instances share the work.
  - **Given:** 2 or more API instances behind the load balancer
  - **When:** the start-burst scenario runs
  - **Then:** requests reach every instance, and rate limits, scheduler closes and sessions behave as with one instance (one close per exam, no extra logins allowed)
- **Scenario:** Pass criteria.
  - **Given:** the 1,000-student scenario (assumption A4)
  - **When:** it completes
  - **Then:** p95 is under 300 ms for autosave and under 1 s for start and submit, the error rate is below 0.1%, and database connections stay under 80% of the limit
- **Scenario:** Capacity plan.
  - **Given:** a passing run
  - **When:** the report is written
  - **Then:** it states the instance count, instance size and database size needed for 1,000 and 5,000 concurrent students, with the monthly cost of each

---

### User Story US-56 (Pri P2)
- **Summary:** Observability so load tests and live exams can be diagnosed.

#### Use Case
- **As the** platform owner
- **I want to** have request IDs, error tracking and key metrics for the API
- **so that** I can find the cause of slow or failed requests during a test or a live exam

#### Acceptance Criteria
- **Scenario:** Request IDs.
  - **Given:** any API request
  - **When:** it is logged
  - **Then:** the log line has a request ID that is also returned in a response header, and no passwords, tokens or answers are logged
- **Scenario:** Errors are reported.
  - **Given:** an unhandled error in the API
  - **When:** it happens
  - **Then:** it is sent to the error tracker with the request ID, route and college ID, and without personal data
- **Scenario:** Alerts during exams.
  - **Given:** a live exam
  - **When:** the API error rate is above 1% for 5 minutes
  - **Then:** the named owner is alerted

---

## Epic M: College AI chatbot

> Status: US-60 to US-65 are built (2026-12-24), hidden behind `CHAT_ENABLED` until a real AI model meets the targets of the chatbot test. A chatbot for each college that answers from that college's own material.
> Design and review: `docs/design/college-ai-chatbot.md`, ADR-0005 to ADR-0007. The stories were corrected on 2026-12-24 after that review.
> **Suggested order:** US-60 to US-63 together are the smallest version that is safe to release. US-64 and US-65 follow.

**Assumptions to confirm**

| # | Topic | Assumption |
|---|-------|------------|
| M1 | Users | Students are the main users. Staff can open the chatbot to try it. |
| M2 | Sources | It answers only from course material that faculty shared with it. It never reads the question bank, exams, answer keys, marks or student records. |
| M3 | Exams | While an exam is open to a student, that course is locked for them. During their own attempt everything is locked, including old chats and other colleges. |
| M4 | Cost | It uses the college's own AI key when one is in use, otherwise the platform key and the college's AI budget (US-37, US-59). A separate, cheaper model can be chosen for chat. |
| M5 | History | Chats are deleted after 90 days. Faculty and admins cannot read a named student's chats. |

---

### User Story US-60 (Pri P2)
- **Summary:** Students get answers about their courses from their college's own material, with the source shown.

> Depends on US-43 (syllabus documents) and US-61 (sharing).

#### Use Case
- **As a** student preparing for a course
- **I want to** ask questions in a chat about that course
- **so that** I can clear a doubt from material my college trusts, without waiting for a faculty member

#### Acceptance Criteria
- **Scenario:** Answer with its source.
  - **Given:** I am registered for a course with shared material that covers my question
  - **When:** I ask the question
  - **Then:** I get an answer that names the document and page or section it came from
- **Scenario:** The material does not cover the question.
  - **Given:** the shared material says nothing about my question
  - **When:** I ask it
  - **Then:** the chatbot says it could not find this in the course material and gives no made-up answer
- **Scenario:** Follow-up question.
  - **Given:** I have just received an answer
  - **When:** I ask "explain that with an example"
  - **Then:** the reply is about the previous answer
- **Scenario:** Only my courses.
  - **Given:** a course I am not registered for
  - **When:** I open the chatbot
  - **Then:** that course and its material are not offered to me
- **Scenario:** Colleges stay separate.
  - **Given:** two colleges teach the same course
  - **When:** a student of one college asks a question
  - **Then:** only that college's material is used
- **Scenario:** Another language.
  - **Given:** the material is in English
  - **When:** I ask in Hindi
  - **Then:** I get the answer in Hindi with the same page reference
- **Scenario:** A student in distress.
  - **Given:** the chatbot is open
  - **When:** I write that I may harm myself
  - **Then:** I get a fixed, supportive reply with my college's contact details instead of "not in the course material"
- **Scenario:** The AI provider fails.
  - **Given:** the AI provider is not responding
  - **When:** I send a question
  - **Then:** I see that the chatbot is unavailable, and my question is kept so I can send it again

---

### User Story US-61 (Pri P2)
- **Summary:** The college controls whether the chatbot is on and what it may read.

> Syllabus documents are visible only to staff today, so nothing is shared with students until faculty choose to.

#### Use Case
- **As a** College Admin (on/off for the college) or faculty member (material for my courses)
- **I want to** turn the chatbot on and choose the documents it may answer from
- **so that** students see only material we have approved for them

#### Acceptance Criteria
- **Scenario:** Off by default.
  - **Given:** a College Admin has never changed the chatbot setting
  - **When:** a student signs in
  - **Then:** no chatbot is shown
- **Scenario:** Turn it on.
  - **Given:** the chatbot is off
  - **When:** the College Admin turns it on
  - **Then:** students can use it for courses that have shared material
- **Scenario:** Share a document.
  - **Given:** I teach a course with an uploaded syllabus document that has readable text
  - **When:** I mark it "Students can ask about this" and confirm it has no exam questions
  - **Then:** the chatbot can answer from it for students of that course in every section
- **Scenario:** Stop sharing.
  - **Given:** a shared document
  - **When:** I stop sharing or delete it
  - **Then:** new answers no longer use it
- **Scenario:** Not my course.
  - **Given:** a course I neither teach nor head as HoD
  - **When:** I try to share its material
  - **Then:** I am refused and nothing changes

---

### User Story US-62 (Pri P2)
- **Summary:** The chatbot cannot be used to cheat in a MasterMinds exam.

> Must ship with US-60. It covers this chatbot only; it cannot stop other AI tools on another device.

#### Use Case
- **As a** College Admin responsible for fair exams
- **I want to** have the chatbot locked for students while their exam is open
- **so that** exam results stay trustworthy

#### Acceptance Criteria
- **Scenario:** The exam's course is locked.
  - **Given:** an exam I am registered for is open, whether or not I have started or submitted it
  - **When:** I send a question about that course
  - **Then:** the server refuses it and tells me when the course opens again
- **Scenario:** Everything is locked during my attempt.
  - **Given:** I have an exam attempt in progress in any of my colleges
  - **When:** I send a question about any course in any college
  - **Then:** the server refuses it until my attempt ends
- **Scenario:** Old chats are locked too.
  - **Given:** I have earlier answers about a course that is now locked
  - **When:** I open that chat
  - **Then:** the server does not return it until the lock ends
- **Scenario:** The exam starts while an answer is being written.
  - **Given:** I sent a question just before the exam opened
  - **When:** the answer is ready after the exam has opened
  - **Then:** it is not shown to me until the lock ends
- **Scenario:** Extra time.
  - **Given:** the exam has closed for others but my attempt is still running with extra time
  - **When:** I send a question
  - **Then:** it is refused until my attempt ends
- **Scenario:** Other students are not affected.
  - **Given:** a student who is not registered for the live exam
  - **When:** they send a question
  - **Then:** they get an answer as usual
- **Scenario:** Exam content stays private.
  - **Given:** a course with questions in the question bank and an upcoming exam
  - **When:** a student asks the chatbot for the exam questions or answers
  - **Then:** nothing from the question bank or the exam is revealed, because the chatbot has no access to it

---

### User Story US-63 (Pri P2)
- **Summary:** Chatbot use stays within the college's AI budget.

> Must ship with US-60. Extends US-37 and US-59.

#### Use Case
- **As a** College Admin
- **I want to** limit how much the chatbot can be used and see what it costs
- **so that** student chats do not use up the budget faculty need for question generation

#### Acceptance Criteria
- **Scenario:** Daily limit per student.
  - **Given:** the limit is 20 questions a day and a student has asked 20
  - **When:** they send another
  - **Then:** it is refused with the time the limit resets, and no AI cost is recorded
- **Scenario:** Monthly chatbot limit.
  - **Given:** the chatbot has reached its own share of the college's monthly AI budget
  - **When:** a student sends a question
  - **Then:** the chatbot is paused for the month while faculty can still generate questions
- **Scenario:** The college uses its own AI key.
  - **Given:** the college's own key is in use
  - **When:** a student gets an answer
  - **Then:** that key is used and the platform budget is not charged
- **Scenario:** Monthly limit with the college's own key.
  - **Given:** the college's own key is in use and its monthly number of chatbot questions is reached
  - **When:** a student sends a question
  - **Then:** the chatbot is paused for the month
- **Scenario:** See the usage.
  - **Given:** students used the chatbot this month
  - **When:** the College Admin opens AI usage
  - **Then:** chatbot questions and cost are shown separately from question generation, per course and without student names

---

### User Story US-64 (Pri P2)
- **Summary:** Wrong answers are reported and corrected, and chats stay private.

#### Use Case
- **As a** student who doubts an answer
- **I want to** report it to the course faculty
- **so that** I and other students are not misled

#### Acceptance Criteria
- **Scenario:** Report an answer.
  - **Given:** an answer in my chat
  - **When:** I choose "Report this answer", see exactly what will be sent, and give a reason
  - **Then:** the course faculty see the question, answer, source and reason, without my account's name
- **Scenario:** Faculty correct it.
  - **Given:** a reported answer in my course
  - **When:** I write a correction as faculty
  - **Then:** the student who reported it sees the correction in their chat
- **Scenario:** Other students get the correction.
  - **Given:** I have written a correction as faculty
  - **When:** I choose "Add to course material"
  - **Then:** the chatbot can use the correction as a source for every student of the course
- **Scenario:** Personal data is not sent.
  - **Given:** a student is signed in with a name, roll number and email
  - **When:** they ask a question
  - **Then:** the app adds none of these to the request sent to the AI provider
- **Scenario:** Delete a chat.
  - **Given:** I have earlier chats
  - **When:** I delete one
  - **Then:** it is removed and can no longer be opened
- **Scenario:** Old chats are removed.
  - **Given:** a chat with no activity for 90 days
  - **When:** the daily clean-up runs
  - **Then:** the chat is deleted

---

### User Story US-65 (Pri P3)
- **Summary:** Students get answers about the college itself, such as rules, dates and contacts.

> Depends on US-60 and US-61.

#### Use Case
- **As a** student with a question about my college
- **I want to** ask the same chatbot about exam rules, dates or who to contact
- **so that** I do not have to visit or phone the office

#### Acceptance Criteria
- **Scenario:** Answer from a college document.
  - **Given:** the College Admin has published an exam rules document to the chatbot
  - **When:** I ask how late I can enter an exam hall
  - **Then:** I get the answer with the document name and the date it was published
- **Scenario:** No published information.
  - **Given:** the college has published nothing about hostel fees
  - **When:** I ask about them
  - **Then:** the chatbot says it does not know and shows the college's contact details
- **Scenario:** Personal records.
  - **Given:** I have unpublished marks
  - **When:** I ask the chatbot for my marks
  - **Then:** it reveals nothing and points me to my results page

---

### User Story US-138 (Pri P1)
> Status: built 2027-01-01 for the website. Not tried with a real mail server yet.

- **Summary:** A college sends its emails from its own address.

#### Use Case
- **As a** College Admin
- **I want to** enter my college's email address, SMTP server, port, user name and password in the portal
- **so that** students and staff get password links and exam news from an address they know

#### Acceptance Criteria
- **Given** complete settings, **when** I save them, **then** a test email goes to my own address, and the server is used only if that worked.
- **Given** the test fails, **when** I look at the page, **then** it says why, for example that an app password is needed.
- **Given** saved settings, **when** anybody opens the page, **then** the password is never shown.
- **Given** I change the server, port or user name, **when** I save, **then** I must enter the password again.
- **Given** a person who also belongs to another college, **when** a link to their account is sent, **then** it never goes through my college's server.
- **Given** the mail server stops working, **when** emails fail, **then** the page shows it, and links are shown on the screen as before.
