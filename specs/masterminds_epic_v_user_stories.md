# Epic V: Suggestions from colleges

Date: 2026-12-30. Status: US-116 to US-118 and US-121 written, not built. Owner answers of 2026-12-30 are included.

**Problem:** a College Admin, Head of Department or faculty member who misses something in MasterMinds, or finds a page hard to use, has no place in the product to say so. Ideas get lost in calls and messages, and the college never hears what became of them.

**Order:** US-116 and US-117 are useful only together, so build them in one release. US-118 can follow, then US-121.

**Name on screen:** "Suggestions to MasterMinds", so that nobody mixes it up with "AI mark suggestions".

---

## User Story US-116 (Pri P1)
- **Summary:** Send an idea or a complaint about MasterMinds from inside it.

### Use Case
- **As a** College Admin, Head of Department or faculty member
- **I want to** write down what I miss or what is hard to use, while I am working
- **so that** the MasterMinds team knows what my college needs without a call or an email

### Acceptance Criteria
- **Scenario:** Send a suggestion.
  - **Given:** I am signed in as staff of a college and open Suggestions to MasterMinds
  - **When:** I choose a kind (New feature, Improvement, Problem), enter a title and a description, and press Send
  - **Then:** I see "Thank you. Your suggestion was sent." and it is in my list with the status New
- **Scenario:** Something is missing.
  - **Given:** the form is open
  - **When:** I press Send without a title or with a description under 10 characters
  - **Then:** nothing is sent, the field is named, and what I wrote stays in the form
- **Scenario:** Say where it happens.
  - **Given:** I write about one part of the product
  - **When:** I choose an area (such as Exams, Questions, Results, People, Mobile app, Other)
  - **Then:** the suggestion carries that area
- **Scenario:** The button is pressed twice.
  - **Given:** a slow connection
  - **When:** the same suggestion is sent twice
  - **Then:** it is saved once
- **Scenario:** Too many at once.
  - **Given:** I have sent 10 suggestions today
  - **When:** I send another
  - **Then:** it is refused with "You can send 10 suggestions a day. Try again tomorrow."
- **Scenario:** Not for students.
  - **Given:** I am a student
  - **When:** I look for the page or call its address
  - **Then:** the menu does not show it and the server refuses the request

### Notes
- Title 3 to 120 characters, description 10 to 2,000. The form says: "Do not write student names, marks or passwords here."
- Saved with it: college, author and time. Nothing else is collected in secret.
- The audit log records that a suggestion was sent (number and kind), not its text.
- Text only in this version, no file or screenshot.
- Website and app: the app has the same form in the menu of all staff.

---

## User Story US-117 (Pri P1)
- **Summary:** Read the suggestions of all colleges and answer them.

### Use Case
- **As the** Super Admin
- **I want to** see all suggestions in one list, give each a status and write an answer
- **so that** I can plan by what colleges really ask for, and none is forgotten

### Acceptance Criteria
- **Scenario:** See what is new.
  - **Given:** colleges have sent suggestions that nobody has looked at
  - **When:** I open the platform overview
  - **Then:** I see how many are New, with a link to that list
- **Scenario:** Find the important ones.
  - **Given:** suggestions of several colleges
  - **When:** I filter by status, kind, area or college, or search for a word
  - **Then:** the list shows the matching ones, newest first, 50 per page
- **Scenario:** Decide.
  - **Given:** a suggestion with the status New
  - **When:** I set it to Planned, Done or Not planned and write an answer
  - **Then:** the status, the answer and the date are saved, and the author and the college's admins can see them
- **Scenario:** Say no with a reason.
  - **Given:** a suggestion that will not be built
  - **When:** I choose Not planned without an answer
  - **Then:** it is refused with "Write a short reason for the college"
- **Scenario:** Keep a private note.
  - **Given:** I want to remember something for the team
  - **When:** I save an internal note
  - **Then:** only Super Admins see it, never the college
- **Scenario:** Delete.
  - **Given:** a suggestion that is no longer needed
  - **When:** I press Delete and confirm
  - **Then:** it is gone for me, the college and everybody who voted for it
- **Scenario:** Nobody else.
  - **Given:** I am a College Admin
  - **When:** I call the list of all colleges
  - **Then:** the server refuses it

### Notes
- Statuses: New, Under review, Planned, Done, Not planned. Any change between them is allowed; each is in the audit log with the old and new status.
- Suggestions are kept until the Super Admin deletes them. Nothing deletes them by age. The audit log records the deletion (number and college), not the text.
- Answer up to 1,000 characters, internal note up to 1,000.
- The text comes from outside, so it is shown as plain text and exported cells are protected like the other CSV files.
- Page: Platform -> Suggestions. In the app: the same list with status and answer.

---

## User Story US-118 (Pri P2)
- **Summary:** Hear what became of my college's suggestion.

### Use Case
- **As a** College Admin, Head of Department or faculty member
- **I want to** see the status of our suggestions and get the answer
- **so that** I know that we were heard and what we can count on

### Acceptance Criteria
- **Scenario:** Follow my suggestions.
  - **Given:** I have sent suggestions
  - **When:** I open Suggestions to MasterMinds
  - **Then:** I see each with its status, date and the answer
- **Scenario:** Follow the whole college.
  - **Given:** I am College Admin and my staff have sent suggestions
  - **When:** I open the page
  - **Then:** I see those of the whole college with their authors, while faculty see only their own
- **Scenario:** Get the answer by email.
  - **Given:** I sent a suggestion and email is set up
  - **When:** the Super Admin sets it to Planned, Done or Not planned
  - **Then:** I get one email with the title, the new status and the answer
- **Scenario:** Take it back.
  - **Given:** my suggestion still has the status New
  - **When:** I press Withdraw and confirm
  - **Then:** it leaves my college's list and the Super Admin's list
- **Scenario:** Other colleges stay separate.
  - **Given:** another college has sent a suggestion that is not shared (US-121)
  - **When:** I look at the lists or change the number in the address
  - **Then:** I never see it

### Notes
- Emails go through the existing outbox. Only the author gets one, and only while they are still staff there.
- When an author's account is deleted (US-105), the suggestion stays with the college and the author is shown as "Deleted user".

---

## User Story US-121 (Pri P3)
- **Summary:** See what other colleges ask for and vote for it.

### Use Case
- **As a** College Admin, Head of Department or faculty member
- **I want to** see ideas from other colleges and vote for those that I need too
- **so that** the MasterMinds team builds first what helps most colleges

### Acceptance Criteria
- **Scenario:** The Super Admin shares an idea.
  - **Given:** a suggestion that is useful for other colleges
  - **When:** the Super Admin checks its title and text, removes names, and presses Share with all colleges
  - **Then:** staff of every college see that text with its status, without the college or the author
- **Scenario:** Not shared by itself.
  - **Given:** a new suggestion
  - **When:** nobody has shared it
  - **Then:** no other college sees it
- **Scenario:** Vote.
  - **Given:** a shared idea with 4 votes
  - **When:** I press Vote
  - **Then:** it shows 5 votes, and pressing again takes my vote back
- **Scenario:** One person, one vote.
  - **Given:** I have voted, and I belong to two colleges
  - **When:** I switch the college and look at the idea
  - **Then:** my vote is already there and I cannot vote twice
- **Scenario:** What most colleges want.
  - **Given:** shared ideas with votes
  - **When:** the Super Admin sorts by votes
  - **Then:** each shows the number of votes and of different colleges
- **Scenario:** Finished ideas.
  - **Given:** a shared idea that is Done or Not planned
  - **When:** I look at it
  - **Then:** I see the status and the public answer, and cannot vote any more

### Notes
- Sharing needs a person, because a text can name a college, a student or a problem that is private.
- The shared text and the public answer are copies: the author's own text and the answer to the college stay as they are.
- Voters are never shown to other colleges; the Super Admin sees only numbers.
- The form in US-116 says that an idea may be shared with other colleges without names.

---

## Owner decisions (2026-12-30)
1. Faculty and Heads of Department can send suggestions too, not only College Admins.
2. Colleges can see and vote for each other's suggestions, without names (US-121).
3. Suggestions stay until the Super Admin deletes them.

## Left out on purpose
- A public list of planned features for people who are not signed in.
- Screenshots and other files.
- A live chat or support tickets with response times.
- Suggestions from students.
