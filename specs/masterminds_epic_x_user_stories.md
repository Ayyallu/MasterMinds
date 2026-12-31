# MasterMinds user stories: Epic X, more for students between exams (2026-12-31)

Owner request (2026-12-31): new features for students without AI. Status: US-122 to US-129 built on 2026-12-31 (website and app; a question of a practice can be reported as soon as it is answered); US-130 and US-131 built on 2026-12-31 as well. All stories of this epic are built.

**Problem:** a student opens MasterMinds on exam day and again for the result. In between there is little to do unless faculty
set up a practice test. This is our own reading of the product; no student or college has confirmed it yet.

| Order | Story | Pri | Effort | Builds on |
|---|---|---|---|---|
| 1 | US-122 See my internal marks | P1 | S | Internal marks (US-35), supplementary exams (US-108) |
| 2 | US-123 See my progress in each course | P1 | M | Results (Phase 8), course outcomes (US-42) |
| 3 | US-124 Practise by myself | P1 | L | Practice tests (US-106), exam lock (US-62) |
| 4 | US-125 Try my mistakes again | P1 | M | US-124 |
| 5 | US-126 Read the course material | P2 | M | Syllabus files (US-43), sharing (US-61) |
| 6 | US-127 Try the exam screen before the first exam | P2 | S | Exam screen (US-51, US-74) |
| 7 | US-128 See my exams in a calendar | P2 | S | Student exam list (US-52) |
| 8 | US-129 Report a wrong question | P3 | M | Results (US-78), question bank (Phase 4) |
| 9 | US-130 Get a certificate for a skill test | P3 | M | Exams (Phase 6), results (Phase 8) |
| 10 | US-131 Check whether a certificate is real | P3 | S | US-130 |

Build US-130 and US-131 in one release; a certificate that nobody can check has little value.

**For all stories**
- No AI is used, and nothing is charged to a college's AI budget.
- Website and app, in the languages of the college. A student sees only their own data, in the college that is open.
- The correct answers of a marked exam are never shown (owner decision 2026-12-22).
- New personal data must be deleted with the account (US-105).
- Lines marked "Proposed" are defaults for the owner to change.

---

## User Story US-122 (Pri P1)
- **Summary:** See my internal marks without asking faculty.

### Use Case
- **As a** student
- **I want to** see my internal marks for each course so far
- **so that** I know where I stand before the end-semester exam, and notice a mistake early

### Acceptance Criteria
- **Scenario:** Marks of a course.
  - **Given:** the results of CIA-1 (weightage 20) and CIA-2 (weightage 20) are published
  - **When:** I open Internal marks
  - **Then:** I see for that course my mark and weighted mark in each exam, and the total out of 40
- **Scenario:** Results are not published yet.
  - **Given:** CIA-2 is held, but its results are not published
  - **When:** I open Internal marks
  - **Then:** CIA-2 says "Not published yet" without a mark, and the total is out of 20
- **Scenario:** I was absent.
  - **Given:** the results of an exam that I did not write are published
  - **When:** I open Internal marks
  - **Then:** the exam says "Absent" and counts 0
- **Scenario:** A supplementary exam counted.
  - **Given:** my published supplementary result is better than the original
  - **When:** I open Internal marks
  - **Then:** the better result counts and is marked "Supplementary"
- **Scenario:** A mark was corrected.
  - **Given:** the College Admin corrected my published score
  - **When:** I open Internal marks again
  - **Then:** the corrected mark and total are shown
- **Scenario:** No marks yet.
  - **Given:** no counted exam of my courses is published
  - **When:** I open Internal marks
  - **Then:** it says that marks appear here after results are published

### Notes
- Once all counted exams are published, the total must equal the faculty's sheet (US-35). Use the same calculation, not a second one.
- An exam that does not count (practice, no weightage) is not listed.
- A held exam that is not published may be named, but nothing about the student's result in it, also not "Absent".
- The college can switch this page off. Default: on (owner decision 2026-12-31).

---

## User Story US-123 (Pri P1)
- **Summary:** See what I am good at and what I should study next.

### Use Case
- **As a** student
- **I want to** see my results over time, by course outcome and topic
- **so that** I spend my study time on what I am weak in

### Acceptance Criteria
- **Scenario:** Results over time.
  - **Given:** I have two or more published results in a course
  - **When:** I open My progress for that course
  - **Then:** I see my percentage in each exam, in order of date, as a chart and as a list
- **Scenario:** Strong and weak areas.
  - **Given:** the questions of my published exams have course outcomes or topics
  - **When:** I open My progress
  - **Then:** each outcome and topic shows the marks I earned out of the marks available, the weakest first
- **Scenario:** Too little to judge.
  - **Given:** an outcome or topic with fewer than 3 questions
  - **When:** I look at it
  - **Then:** it says "Not enough questions yet" and is not called weak
- **Scenario:** Questions without outcome or topic.
  - **Given:** faculty did not tag the questions
  - **When:** I open My progress
  - **Then:** I see my results over time, and a line that says why there is no detail
- **Scenario:** From a weak area to practice.
  - **Given:** US-124 is available and a weak topic has practice questions
  - **When:** I press "Practise this"
  - **Then:** a practice with that course and topic is ready to start

### Notes
- Only published results count. Marks in an unpublished exam must not show up in any number.
- Practice results are shown apart from marked exams, so that they do not make the picture look better than it is.
- Of an exam with several attempts, the best one counts, as in the reports.
- The chart needs a text form for screen readers, and colour is never the only sign.
- Proposed: weak is below 50 percent, strong is 75 percent or more. No comparison with other students, no class rank.

---

## User Story US-124 (Pri P1)
- **Summary:** Practise by myself, whenever I want.

### Use Case
- **As a** student
- **I want to** choose a course, a topic and a number of questions and practise at once
- **so that** I can prepare for an exam without waiting for faculty to set up a practice test

### Acceptance Criteria
- **Scenario:** Start a practice.
  - **Given:** a course I am registered for has questions that are allowed in practice
  - **When:** I choose the course, a topic or all topics, and 10 questions, and press Start
  - **Then:** I get 10 questions in random order, those I have not seen yet first
- **Scenario:** See the answer.
  - **Given:** I have answered a practice question
  - **When:** I press Check
  - **Then:** I see whether it is right, the correct answer and the explanation, and my answer can no longer be changed
- **Scenario:** The end of a practice.
  - **Given:** I have checked the last question
  - **When:** I press Finish
  - **Then:** I see how many were right, and the questions I got wrong
- **Scenario:** Stop in the middle.
  - **Given:** I have checked 4 of 10 questions and close the page
  - **When:** I come back later, also on another device
  - **Then:** I can go on with question 5
- **Scenario:** Fewer questions than I asked for.
  - **Given:** only 6 questions fit my choice
  - **When:** I ask for 10
  - **Then:** I am told that there are 6, and can start with those
- **Scenario:** Nothing to practise.
  - **Given:** no question of my courses is allowed in practice
  - **When:** I open Practice
  - **Then:** it says that faculty have not added practice questions yet
- **Scenario:** An exam of the course is open.
  - **Given:** the window of an exam that is aimed at me is open, or I am writing any exam
  - **When:** I open a practice, a new one or an old one, of that course
  - **Then:** it is closed, says until when, and shows no question or answer
- **Scenario:** Faculty see whether it is used.
  - **Given:** students of my course have practised
  - **When:** I open the course as faculty
  - **Then:** I see how many students practised, how many questions were answered, and which questions are answered wrong most often, without names

### Notes
- Only approved, not retired questions of that course with "Allowed in practice", and only the four types that are scored at once.
- The key may leave the server only after the student has answered that question, never with the question itself.
- The lock is the rule of the chatbot (US-62): `chat_lock_service`. Check it for every question and answer, not only at the start.
- **A question must not be practised and also come in a marked exam.** Today that is possible. Exam rules leave out questions that are allowed in practice (owner decision 2026-12-31); faculty can still choose one by hand and are warned.
- Practice never counts, changes no report and sends no message.
- Proposed: 5 to 20 questions, no time limit, at most 200 questions a day per student.

---

## User Story US-125 (Pri P1)
- **Summary:** Try the questions I got wrong again until I know them.

### Use Case
- **As a** student
- **I want to** go through the practice questions that I got wrong
- **so that** I learn from my mistakes instead of repeating what I already know

### Acceptance Criteria
- **Scenario:** A mistake is remembered.
  - **Given:** I practise by myself or take a practice test
  - **When:** my answer to a question is wrong
  - **Then:** the question is in My mistakes, under its course
- **Scenario:** Practise my mistakes.
  - **Given:** I have 12 mistakes in a course
  - **When:** I press "Practise my mistakes"
  - **Then:** a practice starts with those questions, the oldest first
- **Scenario:** I know it now.
  - **Given:** a question in My mistakes
  - **When:** I answer it correctly in two practices on different days
  - **Then:** it leaves the list
- **Scenario:** The question changed.
  - **Given:** a question in my list was retired, or is no longer allowed in practice
  - **When:** I open My mistakes
  - **Then:** it is no longer in the list
- **Scenario:** No mistakes.
  - **Given:** my list is empty
  - **When:** I open it
  - **Then:** it says so and offers a new practice

### Notes
- Questions of marked exams never go into the list, because that would give away their key.
- The exam lock of US-124 also closes My mistakes.
- When a question has a newer approved version, the newer one is asked.
- Proposed: a list is deleted when the student's registration for the course has ended for 90 days.

---

## User Story US-126 (Pri P2)
- **Summary:** Read the course material in the same place as my exams.

### Use Case
- **As a** student
- **I want to** open the files that faculty share for my course
- **so that** I study from the right material and do not have to look for it in messages

### Acceptance Criteria
- **Scenario:** Open a file.
  - **Given:** faculty shared a PDF for a course I am registered for
  - **When:** I open Course material and choose it
  - **Then:** I can read it, and save it on my device
- **Scenario:** Share a file.
  - **Given:** I may change the course's syllabus files as faculty, HoD or College Admin
  - **When:** I turn on "Students can read this file" and confirm that it has no exam questions
  - **Then:** the students registered for the course see it
- **Scenario:** Stop sharing.
  - **Given:** a shared file
  - **When:** I turn the switch off
  - **Then:** students can no longer open it, also not with an old link
- **Scenario:** Another course.
  - **Given:** a file of a course I am not registered for
  - **When:** I try to open it
  - **Then:** the answer is "Not found"
- **Scenario:** An exam of the course is open.
  - **Given:** the window of an exam that is aimed at me is open
  - **When:** I open the course's material
  - **Then:** it is closed and says until when

### Notes
- This is a switch of its own. Files shared with the chatbot (US-61) must not become readable by themselves: faculty agreed to answers from the file, not to handing it out.
- It must work in colleges without the chatbot. The sharing of today is refused there.
- A scan without readable text can be shared here, although the chatbot cannot use it.
- Copies that a student already saved cannot be taken back; the confirmation says so.
- Files stay in private storage; every download checks the registration. File storage on staging is limited to 300 MB in total.

---

## User Story US-127 (Pri P2)
- **Summary:** Try the exam screen before my first real exam.

### Use Case
- **As a** student who has not taken an exam in MasterMinds yet
- **I want to** try the exam screen with a few easy questions
- **so that** I lose no time on exam day finding out how it works

### Acceptance Criteria
- **Scenario:** Try it.
  - **Given:** I am on my home screen
  - **When:** I press "Try the exam screen"
  - **Then:** the real exam screen opens with 5 easy questions, one for each kind of answer, and a 5-minute clock
- **Scenario:** It is clear that nothing counts.
  - **Given:** the demo is open
  - **When:** I look at the screen
  - **Then:** "Demo, nothing is saved" is always visible
- **Scenario:** Finish.
  - **Given:** the demo is open
  - **When:** I submit, or the time runs out
  - **Then:** I see that it worked, and what happens after a real exam
- **Scenario:** The offer goes away.
  - **Given:** I have submitted a real exam or finished the demo
  - **When:** I open my home screen
  - **Then:** the offer is no longer at the top, and stays reachable from my profile
- **Scenario:** An exam is running.
  - **Given:** I have an attempt in progress
  - **When:** I open my home screen
  - **Then:** the demo is not offered

### Notes
- It uses the same screen parts as a real exam, else students learn something that is not true.
- Nothing goes to the server: no attempt, no answers, no tab-leaving events. The demo can explain that these are recorded in a real exam.
- The questions belong to MasterMinds, not to a college, and are translated.
- Kinds: one answer, several answers, true or false, number, written text.

---

## User Story US-128 (Pri P2)
- **Summary:** See all my exams in a calendar.

### Use Case
- **As a** student
- **I want to** see my exams by month and put them into my own calendar
- **so that** I can plan my study time and miss no exam

### Acceptance Criteria
- **Scenario:** Month view.
  - **Given:** I have scheduled exams
  - **When:** I open the calendar
  - **Then:** each exam is on its day, with course, start time and length, and pressing it shows the details
- **Scenario:** Add to my calendar.
  - **Given:** a scheduled exam
  - **When:** I press "Add to my calendar"
  - **Then:** my calendar app gets an entry with the title, start, end and a link to MasterMinds
- **Scenario:** Another time zone.
  - **Given:** the exam is set in a time zone other than my device's
  - **When:** I look at it
  - **Then:** I see the time on my device and the zone's name, and the calendar entry is at the same moment
- **Scenario:** The exam is moved.
  - **Given:** I added an exam that is then rescheduled
  - **When:** I open MasterMinds
  - **Then:** the calendar here shows the new time, and says that my own calendar has to be updated
- **Scenario:** No exams.
  - **Given:** a month without exams
  - **When:** I open it
  - **Then:** it says so and offers the next month that has one

### Notes
- Cancelled exams disappear. Practice tests have their own colour and label.
- The entry is a standard `.ics` file. The same exam keeps the same entry number, so that adding it again replaces the old entry where the calendar app supports it.
- On a phone the month is a list by day, so that it stays readable at 360 px.
- The reminders of the app (US-79) stay as they are.

---

## User Story US-129 (Pri P3)
- **Summary:** Tell faculty that a question looks wrong.

### Use Case
- **As a** student
- **I want to** report a question that is unclear or has a mistake
- **so that** it is corrected before other students get it

### Acceptance Criteria
- **Scenario:** Report a question.
  - **Given:** the results of my exam are published, or I have finished a practice
  - **When:** I choose "Report this question", pick a reason and write what is wrong
  - **Then:** I see "Thank you. Your faculty will look at it." and the question is marked as reported by me
- **Scenario:** Not during an exam.
  - **Given:** I am writing an exam, or its results are not published
  - **When:** I look at a question
  - **Then:** there is no report button, and the server refuses a report
- **Scenario:** Twice.
  - **Given:** I have reported a question
  - **When:** I report it again
  - **Then:** it is refused, and my first report stays
- **Scenario:** Faculty look at it.
  - **Given:** 6 students reported the same question
  - **When:** I open Reported questions as faculty of the course
  - **Then:** I see the question once with its answer, the number of reports and their reasons, without names
- **Scenario:** Deal with it.
  - **Given:** a reported question
  - **When:** I choose "Corrected", "Retired" or "Nothing wrong", with a short reply
  - **Then:** the students who reported it see the reply

### Notes
- Reasons: the question is unclear, no answer is right, more than one answer is right, a picture or formula is broken, something else.
- **This is not re-evaluation**, which stays offline (owner decision 2026-12-22). The form says: "This does not change your marks. For your marks, ask your college."
- The reply must not give away the key of a marked exam; the form warns faculty about it.
- Seen by the faculty of the course, its HoD and College Admins. As with chatbot reports (US-64), staff are never told who reported, and the audit log does not name the student.
- Correcting makes a new version that needs review, as always; results already published do not change.
- Proposed: at most 10 reports a day per student.

---

## User Story US-130 (Pri P3)
- **Summary:** Get a certificate when I pass a skill test.

### Use Case
- **As a** student
- **I want to** get a certificate for a skill test that I passed
- **so that** I can show an employer what I can do

### Acceptance Criteria
- **Scenario:** Set up a skill test.
  - **Given:** I write an exam as faculty
  - **When:** I choose the type "Skill test", name the skill and set a pass mark in percent
  - **Then:** the exam goes through the normal approval, and never counts in internal marks
- **Scenario:** Passed.
  - **Given:** I reached the pass mark and the results are published
  - **When:** I open the result
  - **Then:** I can download a PDF with my name, the skill, the college with its logo, the date and a certificate number
- **Scenario:** Not passed.
  - **Given:** I am below the pass mark
  - **When:** I open the result
  - **Then:** I see my marks and the pass mark, and there is no certificate
- **Scenario:** The score was corrected.
  - **Given:** a correction takes my score below the pass mark
  - **When:** somebody checks my certificate
  - **Then:** it is no longer valid, and I cannot download it any more
- **Scenario:** All my certificates.
  - **Given:** I have passed several skill tests
  - **When:** I open My certificates
  - **Then:** I see them all, newest first

### Notes
- A test with written answers gives certificates only when all answers are marked.
- Several attempts: one certificate per student and test, for the best attempt.
- The certificate says "issued by" the college, not MasterMinds, and does not call itself a degree or an accredited qualification.
- Names in Hindi, Tamil or Urdu script must be drawn correctly in the PDF.
- Proposed: the score is not printed on the certificate.

---

## User Story US-131 (Pri P3)
- **Summary:** Check whether a certificate is real.

### Use Case
- **As an** employer who was given a certificate
- **I want to** check its number without an account
- **so that** I can trust that the college issued it

### Acceptance Criteria
- **Scenario:** A real certificate.
  - **Given:** a valid certificate with a number and a QR code
  - **When:** I scan the code or enter the number on the public page
  - **Then:** I see "Valid" with the name, the skill, the college and the date
- **Scenario:** Unknown number.
  - **Given:** a number that was never issued
  - **When:** I enter it
  - **Then:** it says that no certificate has this number
- **Scenario:** No longer valid.
  - **Given:** the certificate was withdrawn, or the student's account was deleted
  - **When:** I check it
  - **Then:** it says "Not valid" without a name or a reason
- **Scenario:** Withdraw a certificate.
  - **Given:** a certificate was issued by mistake
  - **When:** I withdraw it as College Admin and give a reason
  - **Then:** checks say "Not valid", and the student is told

### Notes
- The number must be long and random, so that nobody can go through names by counting up. Requests are limited per address.
- The page shows nothing else about the student: no roll number, email, marks or other certificates. Search engines are told not to list it.
- Audit: `certificate.issued`, `certificate.withdrawn` (with the reason).

---

## Owner answers (2026-12-31): yes to all four
1. **US-124:** students see the correct answer and explanation when they practise by themselves. On 2026-12-29 this was allowed for practice tests only. Allow it here too? Written here: yes.
2. **US-124:** should exam rules leave out questions that are allowed in practice? Written here: yes. It can leave a college with too few questions for an exam, and the refusal would then say so.
3. **US-122:** may every college's students see internal marks from the start? Written here: yes, and the college can switch it off.
4. **US-131:** may anybody with the certificate number see the student's name? Written here: yes; without a name the check is worth little.

## To find out first
- **US-124:** ask two or three colleges whether faculty would allow about 50 questions per course in practice. If not, build US-122 and US-123 and wait with it.
- **US-130:** ask whether colleges run skill tests at all, and what must be on the certificate.

## Left out on purpose
- Leaderboards and class ranks.
- Requests for re-evaluation (offline, owner decision 2026-12-22).
- Questions written by students, and chats between students.
- A calendar address that updates itself in the student's calendar app: such a link works without a sign-in, so anybody who has it could read the exam dates.
