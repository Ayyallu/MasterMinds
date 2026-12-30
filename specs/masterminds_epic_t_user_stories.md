# MasterMinds user stories: Epic T, practice and fuller exams (2026-12-29)

Owner request (2026-12-29): build these five. Owner decision 2026-12-29: practice tests show the correct answer and explanation after submit; every other exam type keeps the 2026-12-22 rule (never the key).

| Story | Pri | Effort | Builds on |
|---|---|---|---|
| US-107 Mark sheet for internal marks | P2 | S | internal_marks_service (US-35), printable exam mark sheet (gap #8) |
| US-12 (revised) Images in questions | P2 | M | storage.py (US-43), question versions |
| US-106 Practice tests | P2 | M | exam engine, item analysis, internal marks |
| US-108 Supplementary exams | P2 | M | exam audience (US-32), internal marks (US-35) |
| US-11 (revised) Short-answer and essay questions with manual marking | P2 | L | scoring (Phase 8), score corrections (US-09) |

US-11 and US-12 here replace the versions in `masterminds_user_stories.md`, which were never built.

Scope of this round: backend and web portal. The Flutter app follows in a later round, because the app could not be built in the environment used for this work.

Each story lands on its own branch from `main` with its own migration from `0045_password_resets`. Whichever merges second must point its migration's `down_revision` at the first one's revision.

---

## User Story US-107 (Pri P2)
- **Summary:** Print internal marks as a mark sheet, so colleges hand out marks without retyping the CSV.

### Use Case
- **As a** College Admin at the end of a semester
- **I want to** open a printable internal marks sheet for a course offering, with the college's name and logo, and save it as PDF
- **so that** I can print, sign and hand out internal marks without copying numbers from a CSV into Word

### Acceptance Criteria
- **Scenario:** Open the sheet.
  - **Given:** I am College Admin, or Faculty or HoD for a course offering
  - **When:** I press "Mark sheet" on its internal marks screen
  - **Then:** a printable page shows each registered student with each counted exam's contribution, the weightage and the internal total
- **Scenario:** Numbers match the CSV.
  - **Given:** the same offering's internal-marks.csv
  - **When:** I compare it with the sheet
  - **Then:** every value is the same, because both come from `internal_marks_service`
- **Scenario:** Incomplete marks are shown honestly.
  - **Given:** a student was Absent for a counted exam, or an attempt is Not scored
  - **When:** the sheet is shown
  - **Then:** that cell says AB or Not scored, and the sheet is headed "Provisional"
- **Scenario:** Branding and signatures.
  - **Given:** the college has a logo
  - **When:** the sheet is shown
  - **Then:** it shows the college name and logo, course code and name, offering, the date printed, and signature lines for Faculty and HoD
- **Scenario:** Print or save as PDF.
  - **Given:** the sheet is open
  - **When:** I press Print
  - **Then:** the browser print dialog opens with the menus hidden, so I can print or save as PDF

### Notes
- Built as a print page, like the existing exam mark sheet, so no new PDF library is added. Owner question: is a server-made PDF file needed (for example for the app)?
- Student self-download is left for the app round.

---

## User Story US-12 (revised, Pri P2)
- **Summary:** Allow images in questions and options, so diagram-based questions are possible.

### Use Case
- **As** Faculty writing questions for physics, biology and engineering drawing
- **I want to** attach an image to a question or to an answer option
- **so that** I can ask about circuits, graphs, diagrams and specimens that text cannot describe

### Acceptance Criteria
- **Scenario:** Attach an image to a question.
  - **Given:** I am editing a question in the question bank
  - **When:** I upload a PNG, JPEG or WebP image of 2 MB or less and type its alt text
  - **Then:** the image shows in the preview and is saved with the new question version
- **Scenario:** Attach an image to an option.
  - **Given:** I am editing a choice question
  - **When:** I add an image to an option
  - **Then:** the option shows the image with its text
- **Scenario:** Alt text is required.
  - **When:** I try to save an image without alt text
  - **Then:** saving is refused with "Describe the image for screen-reader users"
- **Scenario:** Unsafe files are refused.
  - **When:** I choose an SVG, a file over 2 MB, or a file whose content does not match its type
  - **Then:** the upload is refused with "Use a PNG, JPEG or WebP image up to 2 MB"
- **Scenario:** Uploads are refused where they would be lost.
  - **Given:** the server has no lasting file storage configured
  - **When:** I upload an image
  - **Then:** the upload is refused with a clear message, as syllabus uploads are
- **Scenario:** Students see the image.
  - **Given:** an approved question with an image is in a live exam
  - **When:** a student in that attempt opens the question
  - **Then:** the image loads with its alt text
- **Scenario:** Only the right people can open an image.
  - **Given:** an image belongs to another college's question, or an exam the student is not in
  - **When:** anyone requests that image
  - **Then:** the request is refused
- **Scenario:** Approved exams do not change.
  - **Given:** an exam was frozen with version 2 of a question
  - **When:** Faculty replaces the image, creating version 3
  - **Then:** the exam still shows the version 2 image

---

## User Story US-106 (Pri P2)
- **Summary:** Let students take unmarked practice tests, so they find weak topics before a marked exam.

### Use Case
- **As a** student registered for a course offering, preparing for CIA-1
- **I want to** take practice tests made from my course's approved questions, as often as I like, and see my score and the correct answers straight away
- **so that** I know which topics to revise before the marked exam, without it affecting my internal marks

### Acceptance Criteria
- **Scenario:** Faculty sets up a practice test.
  - **Given:** I am staff for a course offering
  - **When:** I create an exam with type "Practice"
  - **Then:** its weightage is fixed at 0 and cannot be changed
- **Scenario:** Only practice-allowed questions are used.
  - **Given:** some approved questions are marked "Allowed in practice"
  - **When:** a practice test is approved and its pool is selected
  - **Then:** every question in the pool is one marked "Allowed in practice"
- **Scenario:** Unlimited retries.
  - **Given:** I have submitted the practice test before
  - **When:** I start it again while its window is open
  - **Then:** a new attempt starts with a fresh shuffle
- **Scenario:** Instant feedback with the answer key, for practice only.
  - **Given:** I have just submitted a practice attempt
  - **When:** I open its result
  - **Then:** I see my score, my own answer for each question, the correct answer and the explanation, without any admin publishing it
- **Scenario:** Marked exams still hide the key.
  - **Given:** a CIA-1, CIA-2, Mid-semester, End-semester, Quiz or Practical exam
  - **When:** a student opens a released result
  - **Then:** the correct answer and explanation are never shown
- **Scenario:** Practice never counts.
  - **Given:** a student has practice and CIA-1 attempts in the same offering
  - **When:** staff open internal marks
  - **Then:** the practice test is not counted

### Owner questions still open
1. Should a practice test lock the chatbot? This build leaves the existing lock as it is.
2. Do practice tests need College Admin approval like other exams? This build keeps the normal approval step.

---

## User Story US-108 (Pri P2)
- **Summary:** Run a supplementary exam for students who were absent or failed, so they get a second chance without a new exam for everyone.

### Use Case
- **As a** College Admin after CIA-1 results
- **I want to** create a supplementary exam linked to CIA-1 for the students who were absent or scored below a pass mark
- **so that** only those students sit it, and their better result counts in internal marks

### Acceptance Criteria
- **Scenario:** Create a supplementary exam.
  - **Given:** CIA-1 has been held
  - **When:** I create an exam of type "Supplementary" and choose CIA-1 as its original exam and a pass mark
  - **Then:** the exam is saved for CIA-1's course offering
- **Scenario:** The right students are invited.
  - **Given:** students who were absent from CIA-1, and students who scored below the pass mark
  - **When:** the supplementary exam's student list is worked out
  - **Then:** exactly those students can see and start it; students who passed CIA-1 cannot
- **Scenario:** The better result counts.
  - **Given:** a student scored 8/20 in CIA-1 and 14/20 in the supplementary exam
  - **When:** internal marks are calculated
  - **Then:** the supplementary result counts in CIA-1's slot, and the supplementary exam is not counted a second time
- **Scenario:** A worse result does not lower marks.
  - **Given:** a student scored 9/20 in CIA-1 and 6/20 in the supplementary exam
  - **When:** internal marks are calculated
  - **Then:** CIA-1's 9/20 counts
- **Scenario:** Only one level deep.
  - **When:** I choose a supplementary exam as the original exam
  - **Then:** saving is refused with "Choose a regular exam as the original"

### Owner questions
1. Should the better result count, or should the supplementary result always replace the original? Some universities cap a supplementary result at the pass mark. This build counts the better result.
2. Should the College Admin be able to add or remove students by hand?

---

## User Story US-11 (revised, Pri P2)
- **Summary:** Add short-answer and essay questions marked by faculty, so exams can test reasoning, not only recall.

### Use Case
- **As** Faculty for a course offering
- **I want to** add short-answer and essay questions to exams and mark each student's answer myself
- **so that** I can test explanation and reasoning, as university exams do

### Acceptance Criteria
- **Scenario:** Write a descriptive question.
  - **Given:** I am writing a question
  - **When:** I choose "Short answer" or "Essay", type the question, its marks and an optional model answer
  - **Then:** the question is saved with no options; the model answer is staff-only
- **Scenario:** Students write their answer.
  - **Given:** an exam includes a short-answer or essay question
  - **When:** a student types an answer (up to 1,000 characters for short answer, 10,000 for essay)
  - **Then:** it is autosaved like other answers
- **Scenario:** Automatic scoring waits for marking.
  - **Given:** an attempt has descriptive answers
  - **When:** the attempt is scored
  - **Then:** objective questions are scored automatically and the attempt shows "Needs marking" until every descriptive answer is marked
- **Scenario:** Faculty mark answers.
  - **Given:** I am staff for the exam's offering
  - **When:** I give marks between 0 and the question's marks, with an optional comment, for a student's answer
  - **Then:** the attempt's score includes those marks, and the change is recorded in the score history
- **Scenario:** Results wait for marking.
  - **Given:** some descriptive answers are not marked
  - **When:** an admin presses Publish results, or an after-close exam closes
  - **Then:** results are not published, and the admin is told how many answers still need marking
- **Scenario:** Students see their marks, not the model answer.
  - **Given:** results are published
  - **When:** a student opens their result
  - **Then:** they see their own answer, the marks given and the comment, never the model answer
- **Scenario:** AI generation stays objective.
  - **When:** Faculty generate questions with AI
  - **Then:** only the existing four objective types are generated

### Owner questions
1. Should AI suggest a mark from the model answer, for Faculty to accept or change? Not built in this round.
2. Should a second examiner be able to review marks? Not built in this round.
