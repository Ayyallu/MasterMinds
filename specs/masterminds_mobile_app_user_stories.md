# MasterMinds: user stories for the Android and iOS app

> Request (2026-12-27): user stories for an Android and iOS app that uses the existing API and covers all of the product's logic.
> Same format as `masterminds_college_user_stories.md`: Mike Cohn's use case plus Gherkin acceptance criteria. Numbering continues from US-65.
> **Pri** is the build priority: P1 is the first release. Status: US-66 to US-102, US-104, US-105 and B1 to B8 are built (`mobile/`). Of US-103 the version check and the release notes (`docs/MOBILE_RELEASE.md`) are built; the stores and real phones are open. The rest is proposed.
> Coverage: 40 stories. Of the API's 242 endpoints, 221 belong to a story and 21 stay on the website (listed at the end). In each **API** line, `{id}` is the college.

## Decisions (recommended defaults)

Change one here first, then the stories that depend on it.

| # | Topic | Decision |
|---|-------|----------|
| M1 | One app | One Flutter app for Android and iOS, in `mobile/` in this repository, with Riverpod for state and GoRouter for navigation. Versions are chosen and pinned when the build starts. |
| M2 | Rules stay on the server | The app never decides eligibility, time, score, budget or rights. It shows what the server says, including its messages, which are in English today. |
| M3 | How it connects | Through the website's `/api` address, like the browser. Called directly, the backend cannot see each student's own IP address: a whole college would share one sign-in limit, and the integrity record would be wrong. The app never contains the proxy secret. |
| M4 | First release | Students only. Staff keep using the website until the second release. |
| M5 | Offline | Only an exam that has already started works offline. Everything else shows the last loaded list or asks for a connection. |
| M6 | Answer keys | Never on the phone for students. Staff screens that show keys do not store them. |
| M7 | Not in scope | Payments, locking the phone, camera supervision and blocking screenshots. Leaving the app is recorded as evidence only, as on the website. |
| M8 | Looks | The website's design tokens (`docs/DESIGN_SYSTEM.md`), with each system's own behaviour for back, date pickers, sharing and text size. |

## Rules for every story

- **Errors:** no network, 408, 425, 429 and 5xx mean "try again later"; only safe or repeatable requests are retried by the app. 401 means refresh once. 403 means show the message and load `/auth/me` again. 404 and 409 mean show the message and load the item again. 400 and 422 mean show the message next to the entry.
- **Lists** show loading, empty, error and content states, and load page by page where the API has pages.
- **Destructive actions** (delete, close, cancel, retire, disable) ask for confirmation.
- **Tests:** each scenario has an automated test with synthetic data. The exam flow (US-74 to US-77) is also tested on real phones, including flight mode and a closed app.

## Backend and website changes the app needs

Everything else works with the API as it is.

| # | Change | Stories | Needed first? |
|---|---|---|---|
| B1 | Account deletion request: an endpoint, a list for the College Admin and a public web page | US-70, US-105 | Yes, before accounts can be created in the app |
| B2 | Two files on the website that let the phones trust its links (`assetlinks.json`, `apple-app-site-association`) | US-69 | No. Built; the owner sets the signatures |
| B3 | Phone registration for push and a push sender on the existing outbox | US-104 | No |
| B4 | Lowest supported app version, readable without signing in. Built: `GET /public/app` | US-103 | Recommended for the first release |
| B5 | Refresh: for 30 seconds, answer a repeated refresh with the same new token when the reply was lost. Built | US-67 | Recommended for the first release |
| B6 | The web proxy passes on `User-Agent`, so the integrity timeline can show the app or browser. Built | US-77 | Recommended for the first release |
| B7 | `GET /student/chat` names the AI provider, so the consent screen can say who receives the question. Built | US-80 | Yes, before the chatbot in the iOS app |
| B8 | Reporting a chatbot answer about the college. Built | US-81 | Yes, before the chatbot in the Android app |
| B9 | `GET /student/exams` adds the late-entry limit, so Start can be turned off in time | US-73, US-74 | No: the server refuses correctly today |

## Story map

| Epic | Stories |
|------|---------|
| N. App account and sign-in | US-66, US-67, US-68, US-69, US-70, US-71, US-72 |
| O. Student app | US-73, US-74, US-75, US-76, US-77, US-78, US-79, US-80, US-81 |
| P. Faculty and Head of Department | US-82, US-83, US-84, US-85, US-86, US-87, US-88, US-89, US-90, US-91, US-92 |
| Q. College Admin | US-93, US-94, US-95, US-96 |
| R. Super Admin and Central Reviewer | US-97, US-98, US-99, US-100, US-101 |
| S. Safety, stores and notifications | US-102, US-103, US-104, US-105 |

**Suggested order:**
1. **Release 1, students (P1):** US-66, US-67, US-68, US-72, US-102, then US-73 to US-78, then US-103. Build B4, B5 and B6 at the same time.
2. **Release 2, students and approvals (P2):**
   - Students: US-69, US-71, US-79, US-80, US-81.
   - Staff: US-82, US-83, US-85, US-86, US-89, US-93.
   - With backend work: US-70 together with US-105, and US-104.
3. **Release 3, full staff app (P3):** US-84, US-87, US-88, US-90, US-91, US-92, US-94, US-95, US-96.
4. **Release 4, platform (P3):** US-97 to US-101.

**Store rules checked on 2026-12-27:**
- [Apple](https://developer.apple.com/app-store/review/guidelines/) asks for account deletion in an app that lets people create an account (5.1.1(v)), and for clear information and permission before personal data goes to a third-party AI (5.1.2(i)).
- Google Play asks for [account deletion](https://support.google.com/googleplay/android-developer/answer/13327111?hl=en) in the app and on the web, and for a way to [report AI content](https://support.google.com/googleplay/android-developer/answer/13985936?hl=en) in the app.
- Read both again before sending the app for review.

---

## Epic N: App account and sign-in

### User Story US-66 (Pri P1)
- **Summary:** Sign in on the phone with the same account as the website.

#### Use Case
- **As a** student or staff member
- **I want to** sign in with my roll number or email and my password
- **so that** I can use MasterMinds without opening a browser

#### Acceptance Criteria
- **Scenario:** Find my college.
  - **Given:** I have never used the app on this phone
  - **When:** I type 3 or more letters of my college's name or city, or its exact code
  - **Then:** I can pick my college from up to 10 active colleges, each with its name and city, and its logo when it has one
- **Scenario:** Student signs in.
  - **Given:** I have chosen college "ABC"
  - **When:** I enter my roll number and the correct password
  - **Then:** I see the student home of that college
- **Scenario:** Staff sign in by email.
  - **Given:** I typed an identifier that contains "@"
  - **When:** I sign in
  - **Then:** no college is asked for and I see the home screen for my role
- **Scenario:** College is remembered.
  - **Given:** I signed in with a roll number before
  - **When:** I open the sign-in screen again
  - **Then:** my college is already chosen, with "Not your college?" to change it
- **Scenario:** Remembered college is gone.
  - **Given:** the remembered college has been disabled
  - **When:** I open the sign-in screen
  - **Then:** it is forgotten and I am asked to find my college
- **Scenario:** Wrong details.
  - **Given:** any sign-in form
  - **When:** the server answers 401 for a wrong password or an unknown account
  - **Then:** I see "Email/roll number or password is incorrect", without a hint about which one was wrong
- **Scenario:** Account waiting for approval.
  - **Given:** I registered and the college has not approved me yet
  - **When:** I sign in
  - **Then:** I see the server's message and stay on the sign-in screen
- **Scenario:** Too many tries.
  - **Given:** the server answers 429
  - **When:** I try again
  - **Then:** I see the server's message, and the app does not retry by itself
- **Scenario:** Role not in this release.
  - **Given:** the installed version supports only students and I am staff
  - **When:** I sign in
  - **Then:** I am told to use the website, with a button that opens it

**API:** `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `GET /public/colleges`, `GET /public/colleges/{code}`, `GET /public/colleges/{code}/logo`

### User Story US-67 (Pri P1)
- **Summary:** Stay signed in without losing work or safety.

> The app does not send `X-Refresh-Cookie`, so the refresh token comes in the JSON body. Each refresh token works once: using an old one again ends the session. If the answer to a refresh is lost on a bad network, the same request within 30 seconds gets the same new token (B5).

#### Use Case
- **As a** signed-in user
- **I want to** stay signed in between uses of the app
- **so that** I do not have to type my password every day

#### Acceptance Criteria
- **Scenario:** Open the app the next day.
  - **Given:** I signed in less than 7 days ago and did not sign out
  - **When:** I open the app
  - **Then:** I go straight to my home screen
- **Scenario:** Tokens are kept safely.
  - **Given:** I am signed in
  - **When:** the app stores the access and refresh tokens
  - **Then:** they are only in the phone's secure storage (Keychain or Keystore), never in logs, backups or crash reports
- **Scenario:** Only one refresh at a time.
  - **Given:** the access token (15 minutes) has expired
  - **When:** several requests get 401 together
  - **Then:** the app calls refresh once, stores the new refresh token, then repeats the waiting requests
- **Scenario:** Refresh fails because of the network.
  - **Given:** the phone is offline or the server answers 5xx
  - **When:** a refresh is needed
  - **Then:** I stay signed in and the app tries again later
- **Scenario:** Session has ended.
  - **Given:** the server refuses the refresh with 401 or 403
  - **When:** I use the app
  - **Then:** I see "Your session has expired" on the sign-in screen and return to the same page after signing in
- **Scenario:** Session ends during an exam.
  - **Given:** I have answers that are not saved on the server
  - **When:** my session ends
  - **Then:** the answers stay on the phone and are sent after I sign in again as the same student
- **Scenario:** Sign out.
  - **Given:** I am signed in
  - **When:** I sign out
  - **Then:** the server ends this session and the app deletes my tokens and stored data
- **Scenario:** Sign out with unsaved answers.
  - **Given:** an exam is in progress and answers are not saved yet
  - **When:** I sign out
  - **Then:** I am warned with the number of unsaved answers and must confirm

**API:** `POST /auth/refresh`

### User Story US-68 (Pri P1)
- **Summary:** Change, replace or recover a password in the app.

> The server ends every session except the one whose refresh token comes as the `mm_refresh` cookie. The app sends its refresh token that way on this one request, so this phone stays signed in.

#### Use Case
- **As a** user who forgot or must replace a password
- **I want to** set a new password on my phone
- **so that** I get back in without visiting the office

#### Acceptance Criteria
- **Scenario:** Change my password.
  - **Given:** I am signed in
  - **When:** I enter my current password and a new one of 8 to 128 characters
  - **Then:** the password is changed, other devices are signed out, and I stay signed in on this phone
- **Scenario:** A new password is required.
  - **Given:** an administrator reset my password
  - **When:** I sign in
  - **Then:** I see only the "Choose a new password" screen until I have changed it
- **Scenario:** Reset happens while I use the app.
  - **Given:** I am signed in and my password is reset
  - **When:** any request answers 403 and `/auth/me` shows `must_change_password`
  - **Then:** the app opens the "Choose a new password" screen
- **Scenario:** Forgot password.
  - **Given:** I am signed out and my account has an email
  - **When:** I ask for a reset
  - **Then:** I see the same message whether or not the email has an account
- **Scenario:** Student without an email.
  - **Given:** I signed in with a roll number and have no email on record
  - **When:** I open "Forgot password"
  - **Then:** I am told that my College Admin can reset it
- **Scenario:** Used or expired link.
  - **Given:** a reset link was already used
  - **When:** I open it
  - **Then:** I see that it no longer works and can ask for a new one

**API:** `POST /auth/password/reset-request`, `POST /auth/password/reset-confirm`, `POST /auth/password/change`

### User Story US-69 (Pri P2)
- **Summary:** Links in emails open the right screen in the app.

> Needs B2.

#### Use Case
- **As a** person who received a MasterMinds email
- **I want to** tap the link and land in the app
- **so that** I do not have to copy codes or search for the page

#### Acceptance Criteria
- **Scenario:** Set or reset a password.
  - **Given:** the app is installed
  - **When:** I tap a `/reset-password?token=` link
  - **Then:** the "Choose a password" screen opens with the token filled in
- **Scenario:** Exam or result email.
  - **Given:** the link is `/login?college=ABC&next=/student`
  - **When:** I tap it
  - **Then:** I see the student home when signed in, or the sign-in screen with college ABC chosen
- **Scenario:** Staff notice.
  - **Given:** the link points to an `/admin` page and my release supports it
  - **When:** I tap it
  - **Then:** the matching screen opens after sign-in
- **Scenario:** App not installed.
  - **Given:** I do not have the app
  - **When:** I tap the link
  - **Then:** the website opens, as today
- **Scenario:** Unknown or unsafe link.
  - **Given:** a link points to another site or an unknown page
  - **When:** the app receives it
  - **Then:** it opens my home screen and never the other site
- **Scenario:** Token is not kept.
  - **Given:** I opened a link with a token
  - **When:** the screen closes
  - **Then:** the token is not in history, logs or analytics

### User Story US-70 (Pri P2)
- **Summary:** Register or accept an invitation in the app.

> Needs B1. Both stores ask an app that lets people create an account to let them delete it too. The in-app forms ship together with US-105.

#### Use Case
- **As a** new student or invited faculty member
- **I want to** create my account in the app
- **so that** I can start without using a computer

#### Acceptance Criteria
- **Scenario:** Student registers.
  - **Given:** I chose my college
  - **When:** I enter my name, roll number, a password and an optional email
  - **Then:** I see that my college must approve me before I can sign in
- **Scenario:** Roll number or email already used.
  - **Given:** an account exists
  - **When:** I register
  - **Then:** I see the server's message and my other entries are kept
- **Scenario:** Accept an invitation.
  - **Given:** I opened a valid invitation link
  - **When:** I enter my name and password
  - **Then:** my account is ready and I can sign in
- **Scenario:** Invitation revoked or expired.
  - **Given:** the invitation is no longer valid
  - **When:** I submit
  - **Then:** I see the server's message and am told to ask the college for a new one
- **Scenario:** Before account deletion exists.
  - **Given:** US-105 is not live
  - **When:** I choose "Register"
  - **Then:** the website's registration page opens instead of a form in the app

**API:** `POST /invitations/accept`, `POST /students/self-register`

A person who already has an account of another college joins with it on the website (`POST /invitations/accept-signed-in`); the invitation screen of the app opens that page.

### User Story US-71 (Pri P2)
- **Summary:** Work in each college with the right role.

> Same rule as `scopeMe` on the web: use `roles_by_institution` and `hod_by_institution`, never the combined `roles` list.

#### Use Case
- **As a** person who belongs to more than one college
- **I want to** switch college in the app
- **so that** I see the right exams, people and rights

#### Acceptance Criteria
- **Scenario:** Switch college.
  - **Given:** I belong to colleges ABC and XYZ
  - **When:** I choose XYZ
  - **Then:** the choice is saved on my account and the home screen for my role in XYZ opens
- **Scenario:** Rights follow the college.
  - **Given:** I am College Admin in ABC and faculty in XYZ
  - **When:** I work in XYZ
  - **Then:** I see faculty screens only
- **Scenario:** One college.
  - **Given:** I belong to one college
  - **When:** I open the menu
  - **Then:** no switcher is shown
- **Scenario:** Student in one, staff in another.
  - **Given:** I am a student in ABC and faculty in XYZ
  - **When:** I switch to ABC
  - **Then:** I see the student home with ABC's exams only
- **Scenario:** Membership ended.
  - **Given:** my membership in XYZ ended
  - **When:** the app loads my account
  - **Then:** XYZ is gone from the list and another college is active
- **Scenario:** Not during an exam.
  - **Given:** I have an attempt open on screen
  - **When:** I look for the switcher
  - **Then:** it is not available until I leave the exam

**API:** `PUT /auth/me/college`

### User Story US-72 (Pri P1)
- **Summary:** Use the app in my language, theme and text size.

> Use the four existing catalogues (`frontend/messages/`) as the source, so web and app do not drift apart. Target: WCAG 2.1 AA, touch targets of at least 48 dp.

#### Use Case
- **As a** student
- **I want to** read the app in my language and in comfortable colours and sizes
- **so that** I can use it quickly, including with a screen reader

#### Acceptance Criteria
- **Scenario:** Follow the college's default.
  - **Given:** my college's default is Hindi and I chose nothing
  - **When:** I sign in
  - **Then:** the app is in Hindi
- **Scenario:** Choose a language.
  - **Given:** my college turned on English, Urdu and Spanish
  - **When:** I choose Urdu
  - **Then:** the app is in Urdu, laid out right to left, and the choice is saved on my account
- **Scenario:** Only languages that are on.
  - **Given:** my college turned Spanish off
  - **When:** I had chosen Spanish
  - **Then:** the app uses the college's default
- **Scenario:** Question text is not translated.
  - **Given:** a question was written in English
  - **When:** I use the app in Hindi
  - **Then:** the question stays in English
- **Scenario:** Missing translation.
  - **Given:** a text has no translation yet
  - **When:** the screen is shown
  - **Then:** I see it in English, never a blank or a key name
- **Scenario:** Theme.
  - **Given:** I have not chosen a theme
  - **When:** I change the phone to dark mode
  - **Then:** the app is dark too
- **Scenario:** Large text.
  - **Given:** the phone's text size is at its largest
  - **When:** I open any student screen
  - **Then:** all text is readable and no button is cut off
- **Scenario:** Screen reader.
  - **Given:** TalkBack or VoiceOver is on
  - **When:** I answer a question
  - **Then:** each option is read with its text and whether it is chosen

**API:** `PUT /auth/me/language`

---

## Epic O: Student app

### User Story US-73 (Pri P1)
- **Summary:** See my exams, results and profile at a glance.

#### Use Case
- **As a** student
- **I want to** open the app and see what needs my attention
- **so that** I do not miss an exam or a result

#### Acceptance Criteria
- **Scenario:** Exams by course.
  - **Given:** I have live and upcoming exams
  - **When:** I open the app
  - **Then:** they are grouped by course, with title, type, start and end time, duration and status
- **Scenario:** Times are clear.
  - **Given:** the exam starts at 10:00 in India and my phone uses another time zone
  - **When:** I read the card
  - **Then:** the time is in my phone's time zone with its name shown
- **Scenario:** Continue comes first.
  - **Given:** an attempt is in progress
  - **When:** I open the app
  - **Then:** that exam is at the top with "Resume"
- **Scenario:** Nothing left to start.
  - **Given:** I used all attempts and none is in progress
  - **When:** I look at the exam
  - **Then:** there is no Start button
- **Scenario:** Results.
  - **Given:** results were published
  - **When:** I open the app
  - **Then:** I see my marks out of the total for each attempt
- **Scenario:** Waiting for results.
  - **Given:** I submitted and results are not published
  - **When:** I look at the exam
  - **Then:** it says the result is not released, without any marks
- **Scenario:** My profile.
  - **Given:** I am a student of the college
  - **When:** I open "My profile"
  - **Then:** I see name, roll number, email, programme, batch, section and semester, read only
- **Scenario:** Pull to refresh.
  - **Given:** the list is on screen
  - **When:** I pull down
  - **Then:** the list is loaded again
- **Scenario:** No connection.
  - **Given:** the list was loaded before
  - **When:** I open the app offline
  - **Then:** I see the last list with the time it was loaded, and Start is off

**API:** `GET /student/exams`, `GET /student/profile`, `GET /student/internal-marks` (US-122), `GET /student/progress` (US-123), `GET /student/practice`, `GET /student/practice/mistakes`, `POST /student/practice/sessions`, `GET /student/practice/sessions/{session_id}`, `POST /student/practice/sessions/{session_id}/answers` (US-124, US-125), `GET /student/material`, `GET /student/material/{document_id}` (US-126), `GET /student/exams/{exam_id}/calendar.ics` (US-128), `POST /student/question-reports` (US-129), `GET /student/certificates` (US-130)

### User Story US-74 (Pri P1)
- **Summary:** Start or resume an exam safely.

> Questions kept on the phone are only those the student already received (never answer keys), are encrypted, and are deleted when the attempt ends. The first start always needs the server.

#### Use Case
- **As a** student
- **I want to** start my exam, or continue it after an interruption
- **so that** a call, a flat battery or a lost connection does not end my exam

#### Acceptance Criteria
- **Scenario:** Before I start.
  - **Given:** an exam is open
  - **When:** I tap Start
  - **Then:** I see the duration, the attempts allowed, and that leaving the app and the device used are recorded, and must confirm
- **Scenario:** Start.
  - **Given:** I confirmed and I am online
  - **When:** the server starts the attempt
  - **Then:** the questions open in the order the server sent
- **Scenario:** Double tap.
  - **Given:** I tap Start twice
  - **When:** both requests reach the server
  - **Then:** there is one attempt
- **Scenario:** Offline.
  - **Given:** the phone has no connection
  - **When:** I tap Start
  - **Then:** nothing starts and I am told a connection is needed
- **Scenario:** Late.
  - **Given:** late entry has closed
  - **When:** I tap Start
  - **Then:** I see "Late entry closed N minutes after the exam started"
- **Scenario:** Not allowed.
  - **Given:** the exam closed, or I am not registered, or I have no attempts left
  - **When:** I tap Start
  - **Then:** I see the server's message and the list is loaded again
- **Scenario:** Resume on this phone.
  - **Given:** the app was closed during an exam
  - **When:** I open the exam
  - **Then:** I see the same questions in the same order with my answers and the remaining time
- **Scenario:** Resume on another device.
  - **Given:** I started on a computer
  - **When:** I open the exam on my phone
  - **Then:** I continue the same attempt with the answers saved so far
- **Scenario:** Reopen without a connection.
  - **Given:** an attempt is in progress and the app was closed
  - **When:** I open it offline
  - **Then:** I can go on with the questions kept on the phone, and my answers are sent when the connection returns
- **Scenario:** Already submitted.
  - **Given:** the attempt ended while I was away
  - **When:** I open it
  - **Then:** I see that it was submitted, and no question can be changed

**API:** `POST /exams/{exam_id}/attempts/start`, `GET /attempts/{attempt_id}`

### User Story US-75 (Pri P1)
- **Summary:** Answer every question type, with every answer saved.

> Same rules as `frontend/lib/answerQueue.ts`. One difference: the server sends 400, not 422, for an invalid value, so the app must treat both as "correct this answer".

#### Use Case
- **As a** student
- **I want to** answer on my phone and know that my answers are saved
- **so that** I can think about the questions, not the connection

#### Acceptance Criteria
- **Scenario:** Single answer and true/false.
  - **Given:** a single-answer question
  - **When:** I choose another option
  - **Then:** only the new option is chosen
- **Scenario:** Several answers.
  - **Given:** a multiple-answer question
  - **When:** I tap options
  - **Then:** each one turns on or off separately
- **Scenario:** Number.
  - **Given:** a numerical question
  - **When:** I type "-0.5" or "1e3"
  - **Then:** it is accepted, on a keypad that has the minus sign and the decimal point
- **Scenario:** Not a number yet.
  - **Given:** I typed "3e"
  - **When:** I pause
  - **Then:** it is kept on the phone, marked as not complete and not sent
- **Scenario:** Clear an answer.
  - **Given:** I answered a question
  - **When:** I clear it
  - **Then:** it counts as not answered, on the phone and on the server
- **Scenario:** Formulas.
  - **Given:** a question contains LaTeX
  - **When:** I read it
  - **Then:** the formula is drawn, scrolls inside its own box when wide, and has a text form for screen readers
- **Scenario:** Autosave.
  - **Given:** I am online
  - **When:** I change an answer
  - **Then:** it is written to the phone at once, sent within about half a second, and "Saved" is shown after the server confirms
- **Scenario:** Lost connection.
  - **Given:** I am offline
  - **When:** I answer more questions
  - **Then:** I see "Saved on this device, will retry (n waiting)"
- **Scenario:** Connection returns.
  - **Given:** answers are waiting
  - **When:** the phone is online again or I return to the app
  - **Then:** they are sent without any action from me
- **Scenario:** Temporary failure.
  - **Given:** a save fails with no network, 408, 425, 429 or 5xx
  - **When:** the app retries
  - **Then:** it waits 1, 2, 4, 8 and then 15 seconds between tries
- **Scenario:** One refused answer.
  - **Given:** the server refuses one answer with 400 or 422
  - **When:** the queue continues
  - **Then:** that answer is marked for me to correct and all others are still saved
- **Scenario:** Attempt closed.
  - **Given:** a save gets 409
  - **When:** the app receives it
  - **Then:** it stops sending, loads the attempt again and shows that it has ended
- **Scenario:** App is closed by the phone.
  - **Given:** answers are waiting
  - **When:** the system closes the app
  - **Then:** they are still there when I open the exam again
- **Scenario:** Another student on the same phone.
  - **Given:** student A left unsaved answers
  - **When:** student B signs in
  - **Then:** B never sees or sends them
- **Scenario:** Flag for review.
  - **Given:** I am unsure about a question
  - **When:** I flag it
  - **Then:** it is marked in the question list on this phone only
- **Scenario:** Question list.
  - **Given:** the exam is open
  - **When:** I open "Questions"
  - **Then:** I see each question as answered, not answered or flagged, with counts, and can jump to it

**API:** `PUT /attempts/{attempt_id}/answers/{question_version_id}`, `GET /question-images/{image_id}` (US-12: question and option images, also on the result)

### User Story US-76 (Pri P1)
- **Summary:** Trust the clock and submit once.

> The deadline is always the server's. The app uses a clock that does not change when the phone's time is changed.

#### Use Case
- **As a** student
- **I want to** see the right time left and submit safely
- **so that** I use all my time and never lose or repeat a submission

#### Acceptance Criteria
- **Scenario:** Timer.
  - **Given:** an attempt is in progress
  - **When:** I am on any question
  - **Then:** the time left is always visible
- **Scenario:** Wrong phone clock.
  - **Given:** my phone's clock is one hour fast
  - **When:** I open the exam
  - **Then:** the time left is still right, because it counts down from the server's `seconds_remaining`
- **Scenario:** Return to the app.
  - **Given:** the app was in the background for 5 minutes
  - **When:** I return
  - **Then:** the timer is right at once and is checked with the server
- **Scenario:** Extra time.
  - **Given:** I have been given extra time
  - **When:** I start the exam
  - **Then:** the timer includes it, with nothing about it shown to others
- **Scenario:** Time warnings.
  - **Given:** 5 minutes and then 1 minute are left
  - **When:** the time is reached
  - **Then:** I get a short notice that does not cover the question, also through the screen reader
- **Scenario:** Submit.
  - **Given:** all answers are saved
  - **When:** I tap Submit
  - **Then:** I see how many questions are answered, not answered and flagged, and must confirm
- **Scenario:** Submit with answers waiting.
  - **Given:** answers are not saved on the server
  - **When:** I confirm
  - **Then:** the app sends them first and submits only when all are saved, and otherwise tells me how many are waiting
- **Scenario:** Submit answer lost.
  - **Given:** the server submitted but the reply did not reach the phone
  - **When:** I tap Submit again
  - **Then:** I see it as submitted once
- **Scenario:** Time is up.
  - **Given:** the timer reaches zero
  - **When:** the app is open and online
  - **Then:** it sends the waiting answers and submits by itself
- **Scenario:** Time is up offline.
  - **Given:** the deadline passed while I was offline
  - **When:** I am online again
  - **Then:** I see that the server submitted the answers it had, and how many on this phone arrived too late
- **Scenario:** College closes the exam.
  - **Given:** an admin closes the exam early
  - **When:** my next save or check reaches the server
  - **Then:** I see that the exam was submitted

**API:** `POST /attempts/{attempt_id}/submit`

### User Story US-77 (Pri P1)
- **Summary:** Leaving the app during an exam is recorded, as on the website.

> The API has one kind, `left_tab`; the app uses it for leaving the app. The device record needs B6, so that the web proxy passes on the app's name.

#### Use Case
- **As a** College Admin
- **I want to** have the app record when a student leaves the exam
- **so that** exams on phones and computers are treated the same

#### Acceptance Criteria
- **Scenario:** Leaves the app.
  - **Given:** an attempt is in progress
  - **When:** the student leaves the app for 3 seconds or more and returns
  - **Then:** one event with start time and length is stored on the phone and sent
- **Scenario:** Short interruption.
  - **Given:** a notification panel or a call banner takes less than 3 seconds
  - **When:** the student returns
  - **Then:** nothing is recorded
- **Scenario:** Phone locked.
  - **Given:** the screen is locked during the exam
  - **When:** the student unlocks it after 3 seconds or more
  - **Then:** it is recorded like leaving the app
- **Scenario:** Offline.
  - **Given:** events are waiting
  - **When:** the connection returns
  - **Then:** they are sent in groups of up to 50, each counted once
- **Scenario:** Wrong phone clock.
  - **Given:** the phone's clock is wrong
  - **When:** an event is sent
  - **Then:** its time is corrected with the server's time
- **Scenario:** Attempt over.
  - **Given:** the server answers 404, 409 or 422
  - **When:** the app sends events
  - **Then:** it deletes them and does not retry
- **Scenario:** No punishment.
  - **Given:** events were recorded
  - **When:** the exam is scored
  - **Then:** marks and attempt are unchanged, because only the college's administrators see the events
- **Scenario:** Student knows.
  - **Given:** I am a student
  - **When:** I start an exam
  - **Then:** the start screen says that this is recorded

**API:** `POST /attempts/{attempt_id}/integrity-events`

### User Story US-78 (Pri P1)
- **Summary:** See my result and my own answers after release.

#### Use Case
- **As a** student
- **I want to** open a released result
- **so that** I know how I did on each question

#### Acceptance Criteria
- **Scenario:** Released.
  - **Given:** results are published
  - **When:** I open the result
  - **Then:** I see my marks and the total, and for each question its text, my answer, its marks and whether it was right
- **Scenario:** Never the key.
  - **Given:** I answered wrongly
  - **When:** I read the question
  - **Then:** neither the correct answer nor an explanation is shown or present on the phone
- **Scenario:** Not answered.
  - **Given:** I skipped a question
  - **When:** I open the result
  - **Then:** it says "Not answered"
- **Scenario:** Not released.
  - **Given:** results are not published
  - **When:** I open an old link to the result
  - **Then:** I see that results are not released yet
- **Scenario:** Submitted but not scored.
  - **Given:** the server has no score
  - **When:** I open the result
  - **Then:** I see its message and no zero
- **Scenario:** Corrected.
  - **Given:** the college corrected my score
  - **When:** I open the result again
  - **Then:** I see the new marks

**API:** `GET /attempts/{attempt_id}/result`

### User Story US-79 (Pri P2)
- **Summary:** Be reminded before an exam starts.

> Works with today's API because the phone plans the reminders itself. It knows about a change only after the app has loaded the list again; US-104 removes that limit.

#### Use Case
- **As a** student
- **I want to** get a reminder on my phone before my exam
- **so that** I am ready on time even without email

#### Acceptance Criteria
- **Scenario:** Ask first.
  - **Given:** I have an upcoming exam
  - **When:** I turn on reminders
  - **Then:** the phone asks for permission, and never before that
- **Scenario:** Reminder.
  - **Given:** reminders are on
  - **When:** 24 hours and 15 minutes are left before the start
  - **Then:** I get a notification that opens the exam
- **Scenario:** Exam moved or cancelled.
  - **Given:** the app loaded the exam list after the change
  - **When:** the old time comes
  - **Then:** there is no reminder for it, and the new time has one
- **Scenario:** Notification text.
  - **Given:** the phone is locked
  - **When:** a reminder is shown
  - **Then:** it has the exam's title and time, and no marks or personal details
- **Scenario:** Permission refused.
  - **Given:** I refused permission
  - **When:** I open settings in the app
  - **Then:** it says how to turn it on, and everything else works
- **Scenario:** Sign out.
  - **Given:** reminders are planned
  - **When:** I sign out
  - **Then:** they are removed

### User Story US-80 (Pri P2)
- **Summary:** Ask the college chatbot from the phone.

> Needs B7. Do not turn this on for real students until a model meets the targets of the chatbot test (US-61).

#### Use Case
- **As a** student
- **I want to** ask about my course or college and get an answer with its source
- **so that** I can study where I am

#### Acceptance Criteria
- **Scenario:** Only where it is on.
  - **Given:** the Super Admin or my college has it off
  - **When:** I open the app
  - **Then:** there is no chatbot entry
- **Scenario:** Consent first.
  - **Given:** I open the chatbot for the first time
  - **When:** I see what is sent and that an outside AI provider answers
  - **Then:** nothing is sent until I agree
- **Scenario:** Ask.
  - **Given:** a course has shared material
  - **When:** I ask a question of up to 1,000 characters
  - **Then:** I get an answer with the document and page it came from, within 45 seconds
- **Scenario:** Ask about the college.
  - **Given:** the college published documents
  - **When:** I choose "My college" and ask
  - **Then:** the source shows the date it was published
- **Scenario:** Follow-up.
  - **Given:** I have an answered question
  - **When:** I ask again in the same chat
  - **Then:** the earlier questions are taken into account
- **Scenario:** Sending again.
  - **Given:** the reply was lost or the question failed
  - **When:** I tap "Try again"
  - **Then:** the same `client_id` is sent, so I get one answer and one question is counted
- **Scenario:** Refused.
  - **Given:** a limit is reached or the chatbot was turned off
  - **When:** I ask
  - **Then:** I see the message and my text is back in the box
- **Scenario:** Special replies.
  - **Given:** the reply is not found, declined, distress or personal
  - **When:** it is shown
  - **Then:** I see the app's fixed text for it, with the college's contact details for distress and for unknown college questions
- **Scenario:** App in the background.
  - **Given:** an answer is being written
  - **When:** I leave the app and return
  - **Then:** I see the answer or "Try again", never a second question
- **Scenario:** Notice.
  - **Given:** I use the chatbot
  - **When:** I look at the screen
  - **Then:** it says that AI can be wrong and that personal details should not be entered

**API:** `GET /student/chat`, `POST /student/chat/ask`, `GET /student/chat/threads`, `GET /student/chat/threads/{thread_id}`

### User Story US-81 (Pri P2)
- **Summary:** Keep chatbot rules on the phone: exam lock, limits, reports, delete.

> Needs B8. Reports exist for course answers only. Google Play expects a way to report AI content in the app, so B8 adds it for college answers.

#### Use Case
- **As a** student
- **I want to** see when and how I may use the chatbot, and correct or remove what is in it
- **so that** it is fair in exams and I stay in control

#### Acceptance Criteria
- **Scenario:** Locked in an exam.
  - **Given:** I have an exam in progress, or its window is open for that course
  - **When:** I open the chatbot
  - **Then:** questions and old chats are hidden, with the time it opens again when there is one
- **Scenario:** Exam starts while I read.
  - **Given:** a chat is on screen
  - **When:** the course is locked at the next check (on return to the app and every minute)
  - **Then:** the answers are removed from the screen
- **Scenario:** Nothing kept on the phone.
  - **Given:** I used the chatbot
  - **When:** I close the app
  - **Then:** no chat text is stored on the phone, so a locked chat cannot be read offline
- **Scenario:** Daily limit.
  - **Given:** I used all questions for today
  - **When:** I open the chatbot
  - **Then:** I see when I can ask again, and Ask is off
- **Scenario:** Report an answer.
  - **Given:** a course answer looks wrong
  - **When:** I report it with a reason of 3 to 500 characters
  - **Then:** I see exactly what is sent, and that my name is not
- **Scenario:** Correction.
  - **Given:** the faculty corrected a reported answer
  - **When:** I open the chat
  - **Then:** I see the correction under the answer
- **Scenario:** Delete a chat.
  - **Given:** I have an old chat
  - **When:** I delete it and confirm
  - **Then:** it is gone, and today's count is unchanged

**API:** `DELETE /student/chat/threads/{thread_id}`, `POST /student/chat/turns/{turn_id}/report`

---

## Epic P: Faculty and Head of Department

Rights are always decided by the server for the active college. The app hides what the user may not do, and still shows the server's message on a 403.

### User Story US-82 (Pri P2)
- **Summary:** Staff home: what needs me today.

#### Use Case
- **As a** faculty member, HoD or College Admin
- **I want to** see live exams, approvals and my courses when I open the app
- **so that** I can act from anywhere

#### Acceptance Criteria
- **Scenario:** Faculty.
  - **Given:** I teach courses
  - **When:** I open the app
  - **Then:** I see live and upcoming exams, my drafts, questions in review, my courses and this month's AI use
- **Scenario:** College Admin.
  - **Given:** I am College Admin
  - **When:** I open the app
  - **Then:** I also see students waiting for approval, exams waiting for approval and the AI budget
- **Scenario:** HoD.
  - **Given:** I head a department
  - **When:** I open the app
  - **Then:** exams of my department that wait for approval are listed
- **Scenario:** Open an item.
  - **Given:** a tile shows a number
  - **When:** I tap it
  - **Then:** the matching list opens, filtered the same way
- **Scenario:** Menu follows my role.
  - **Given:** I am faculty
  - **When:** I open the menu
  - **Then:** there are no College Admin items

**API:** `GET /institutions/{id}/profile`, `GET /institutions/{id}/logo`, `GET /institutions/{id}/dashboard` (`to_decide`: the exams this person may approve). The lists use the endpoints of US-83, US-85, US-86 and US-93, read only.

### User Story US-83 (Pri P2)
- **Summary:** Approve an exam or send it back.

#### Use Case
- **As a** HoD or College Admin
- **I want to** check an exam and decide on my phone
- **so that** exams are not held up when I am away from my desk

#### Acceptance Criteria
- **Scenario:** Preview.
  - **Given:** an exam waits for approval
  - **When:** I open it
  - **Then:** I see its settings, questions with tags but no answer keys, and the coverage of course outcomes and Bloom's levels when questions are chosen
- **Scenario:** Approve.
  - **Given:** there are enough approved questions
  - **When:** I approve
  - **Then:** the exam is approved and its settings are fixed
- **Scenario:** Not enough questions.
  - **Given:** the pool is too small
  - **When:** I approve
  - **Then:** nothing changes and I see which rule is short and by how much
- **Scenario:** Send back.
  - **Given:** the exam needs work
  - **When:** I reject it with a reason of 3 to 500 characters
  - **Then:** the author sees the reason
- **Scenario:** No reason.
  - **Given:** I leave the reason empty
  - **When:** I reject
  - **Then:** I see "A reason is required"
- **Scenario:** Another department.
  - **Given:** I am an HoD and the exam is not in my department
  - **When:** I open the exam
  - **Then:** there are no Approve or Reject buttons
- **Scenario:** Someone was faster.
  - **Given:** another person decided already
  - **When:** I decide
  - **Then:** I see the server's message and the exam's new status

**API:** `POST /institutions/{id}/exams/{exam_id}/approve`, `POST /institutions/{id}/exams/{exam_id}/reject`, `GET /institutions/{id}/exams/{exam_id}/preview`, `GET /institutions/{id}/exams/{exam_id}/coverage`

### User Story US-84 (Pri P3)
- **Summary:** Write and submit an exam.

#### Use Case
- **As a** faculty member
- **I want to** create an exam for a course I teach and send it for approval
- **so that** I can prepare it between classes

#### Acceptance Criteria
- **Scenario:** Create.
  - **Given:** I teach an offering
  - **When:** I enter title, type, weightage, duration, attempts, late entry, marking, release rule and question rules
  - **Then:** the draft is saved
- **Scenario:** Only my courses.
  - **Given:** I am faculty
  - **When:** I choose the offering
  - **Then:** I see only the ones I teach
- **Scenario:** Weightage.
  - **Given:** I chose an exam type
  - **When:** I enter 120 as weightage
  - **Then:** I see "Enter a weightage between 0 and 100"
- **Scenario:** Question rules.
  - **Given:** I add a rule
  - **When:** I set number, type, difficulty, Bloom's level or course outcome
  - **Then:** only outcomes of this exam's course can be chosen
- **Scenario:** Submit.
  - **Given:** the draft is complete
  - **When:** I submit
  - **Then:** it waits for approval and I cannot approve it myself
- **Scenario:** Sent back.
  - **Given:** my exam was rejected
  - **When:** I open it
  - **Then:** I see the reason and can edit it
- **Scenario:** Keep my typing.
  - **Given:** I filled part of the form
  - **When:** the phone closes the app
  - **Then:** my entries are still there when I return
- **Scenario:** Find an exam.
  - **Given:** there are many exams
  - **When:** I filter by status
  - **Then:** archived ones are hidden unless I ask for them

**API:** `GET POST /institutions/{id}/exams`, `GET PUT /institutions/{id}/exams/{exam_id}`, `POST /institutions/{id}/exams/{exam_id}/submit`

### User Story US-85 (Pri P2)
- **Summary:** Run an exam from start to finish.

#### Use Case
- **As a** College Admin
- **I want to** schedule, close, cancel, reopen and archive exams
- **so that** I can react quickly during exam days

#### Acceptance Criteria
- **Scenario:** Schedule.
  - **Given:** an exam is approved
  - **When:** I set start, end and time zone
  - **Then:** it is scheduled, and the screen shows the times in that zone and in mine
- **Scenario:** Close now.
  - **Given:** an exam is live
  - **When:** I close it and confirm
  - **Then:** all open attempts are submitted, and I am warned about that first
- **Scenario:** Cancel.
  - **Given:** the exam has not started
  - **When:** I cancel it with a reason of 3 to 500 characters
  - **Then:** students no longer see it
- **Scenario:** Cancel a live exam.
  - **Given:** the exam is live
  - **When:** I look for Cancel
  - **Then:** I am told to close it instead
- **Scenario:** Reopen.
  - **Given:** an approved exam must change
  - **When:** I reopen it
  - **Then:** it needs approval again
- **Scenario:** Archive.
  - **Given:** results are published
  - **When:** I archive it
  - **Then:** it leaves the list and students keep their results
- **Scenario:** Status is fresh.
  - **Given:** the start or end time passes while I look at it
  - **When:** the time comes or I pull down
  - **Then:** the status changes to live or closed

**API:** `POST /institutions/{id}/exams/{exam_id}/close`, `POST /institutions/{id}/exams/{exam_id}/cancel`, `POST /institutions/{id}/exams/{exam_id}/archive`, `POST /institutions/{id}/exams/{exam_id}/schedule`, `POST /institutions/{id}/exams/{exam_id}/reopen`

### User Story US-86 (Pri P2)
- **Summary:** Find and review questions.

#### Use Case
- **As a** College Admin or HoD
- **I want to** approve questions or send them back on my phone
- **so that** the question bank is ready for exams

#### Acceptance Criteria
- **Scenario:** Search.
  - **Given:** the bank has questions
  - **When:** I search and filter by status, course, outcome, Bloom's level, topic, type and difficulty
  - **Then:** I see matching questions, with answers marked for staff
- **Scenario:** Approve.
  - **Given:** the row says I may review it
  - **When:** I approve
  - **Then:** it can be used in exams
- **Scenario:** Send back.
  - **Given:** a question is wrong
  - **When:** I reject it with a reason of 3 to 500 characters
  - **Then:** the author sees the reason
- **Scenario:** HoD scope.
  - **Given:** a question belongs to another department
  - **When:** I open it
  - **Then:** there are no review buttons
- **Scenario:** Tags.
  - **Given:** I may edit the tags
  - **When:** I change the course outcome or Bloom's level
  - **Then:** they change without a new version, or I see why they cannot
- **Scenario:** Retire and restore.
  - **Given:** I am College Admin
  - **When:** I retire a question and confirm
  - **Then:** it leaves new exams, stays in existing ones and can be restored
- **Scenario:** Share.
  - **Given:** an approved question was made with AI
  - **When:** I share it as College Admin
  - **Then:** a copy without our college's name goes to the global reviewer

**API:** `GET /institutions/{id}/questions/{question_id}/versions`, `POST /institutions/{id}/versions/{version_id}/review`, `POST /institutions/{id}/questions/search`, `POST /institutions/{id}/questions/{question_id}/retire`, `POST /institutions/{id}/questions/{question_id}/restore`, `PUT /institutions/{id}/versions/{version_id}/tags`, `POST /institutions/{id}/versions/{version_id}/share-global`

### User Story US-87 (Pri P3)
- **Summary:** Write questions.

#### Use Case
- **As a** faculty member
- **I want to** write and edit questions with formulas
- **so that** I can capture an idea when I have it

#### Acceptance Criteria
- **Scenario:** Create.
  - **Given:** I choose one of the four types
  - **When:** I enter the text, options or number, marks and difficulty
  - **Then:** a draft is saved
- **Scenario:** Rules per type.
  - **Given:** a single-answer question has two correct options
  - **When:** I save
  - **Then:** I see what is wrong before anything is sent
- **Scenario:** Formula preview.
  - **Given:** my text contains LaTeX
  - **When:** I type
  - **Then:** I see how it will look
- **Scenario:** Edit.
  - **Given:** a question exists
  - **When:** I change it
  - **Then:** a new version is made and exams keep the old one
- **Scenario:** Submit.
  - **Given:** a draft is ready
  - **When:** I submit it
  - **Then:** it waits for review
- **Scenario:** Retired question.
  - **Given:** the question is retired
  - **When:** I edit it
  - **Then:** I am told to restore it first

**API:** `POST /institutions/{id}/topics`, `POST /institutions/{id}/objectives`, `POST /institutions/{id}/questions`, `POST /institutions/{id}/questions/{question_id}/versions`, `POST /institutions/{id}/versions/{version_id}/submit`, `POST /institutions/{id}/question-images` (US-12)

### User Story US-88 (Pri P3)
- **Summary:** Make questions with AI.

> The app sends an idempotency key with each request and uses the same one when it tries again.

#### Use Case
- **As a** faculty member
- **I want to** ask for questions for my course and check them
- **so that** I spend my time on checking and not on typing

#### Acceptance Criteria
- **Scenario:** Library first.
  - **Given:** approved global questions match my request
  - **When:** I start
  - **Then:** I can use those first and make only what is missing
- **Scenario:** Request.
  - **Given:** I teach the course
  - **When:** I choose type and number or a mix, difficulty, outcomes and up to 500 characters of instructions
  - **Then:** the questions wait for review after they are made
- **Scenario:** From the syllabus.
  - **Given:** the course has a readable syllabus
  - **When:** I choose pages up to the character limit
  - **Then:** each question names the page it came from
- **Scenario:** Budget used up.
  - **Given:** the request does not fit in the month's budget
  - **When:** I start it
  - **Then:** I see the server's message and nothing is made
- **Scenario:** Long wait.
  - **Given:** the request is running
  - **When:** I leave the app and return
  - **Then:** I can see whether the job finished, and am not charged twice
- **Scenario:** Which AI.
  - **Given:** I open the form
  - **When:** the status is loaded
  - **Then:** I see whether the test provider or a real one is used
- **Scenario:** Budget warning.
  - **Given:** 80% of the budget is used
  - **When:** I open the form
  - **Then:** I see a warning

**API:** `GET /ai/status`, `POST /institutions/{id}/ai/generate`, `GET /institutions/{id}/ai/budget`, `GET /institutions/{id}/ai/jobs`, `GET /institutions/{id}/ai/jobs/{job_id}`, `POST /institutions/{id}/ai/jobs/{job_id}/cancel`, `POST /institutions/{id}/ai/jobs/{job_id}/retry`, `POST /institutions/{id}/library/matches`, `POST /institutions/{id}/library/adopt`, `GET /institutions/{id}/library/stats`

### User Story US-89 (Pri P2)
- **Summary:** Read and publish results.

#### Use Case
- **As a** College Admin or faculty member
- **I want to** see, correct and publish exam results on my phone
- **so that** students get correct results quickly

#### Acceptance Criteria
- **Scenario:** Report.
  - **Given:** an exam was held
  - **When:** I open its results
  - **Then:** I see students with marks and status, and the absent students
- **Scenario:** Publish.
  - **Given:** the exam is closed and scored
  - **When:** I publish as College Admin and confirm
  - **Then:** students can see their results
- **Scenario:** Extra time still running.
  - **Given:** a student is still writing
  - **When:** I publish
  - **Then:** I see the server's message and nothing is published
- **Scenario:** Correct a score.
  - **Given:** I am College Admin
  - **When:** I enter new marks and a reason
  - **Then:** the score changes and the history shows who, when, before and after
- **Scenario:** Score again.
  - **Given:** results are not published
  - **When:** I score again
  - **Then:** corrected scores are kept, with their number shown
- **Scenario:** Integrity events.
  - **Given:** I am College Admin
  - **When:** I open a student's timeline
  - **Then:** I see each time the student left the exam and the devices used
- **Scenario:** Faculty view.
  - **Given:** I teach the course
  - **When:** I open the report
  - **Then:** I see no integrity column, no Correct and no Publish

**API:** `POST /institutions/{id}/exams/{exam_id}/score`, `POST /institutions/{id}/exams/{exam_id}/publish-results`, `POST /institutions/{id}/attempts/{attempt_id}/correct`, `GET /institutions/{id}/attempts/{attempt_id}/score-history`, `GET /institutions/{id}/exams/{exam_id}/report`, `GET /institutions/{id}/attempts/{attempt_id}/integrity`

### User Story US-90 (Pri P3)
- **Summary:** Analyse an exam and share the figures.

#### Use Case
- **As a** faculty member or HoD
- **I want to** see question analysis, internal marks and the mark sheet
- **so that** I can improve the course and hand in marks

#### Acceptance Criteria
- **Scenario:** Question analysis.
  - **Given:** the exam has closed
  - **When:** I open the analysis
  - **Then:** I see how hard each question was, the flags and how often each option was chosen
- **Scenario:** Attainment.
  - **Given:** the course has outcomes
  - **When:** I set the target percent
  - **Then:** I see attainment per outcome and Bloom's level
- **Scenario:** Too early.
  - **Given:** the exam is still open
  - **When:** I open the analysis
  - **Then:** I see that it is available after the exam closes
- **Scenario:** Internal marks.
  - **Given:** I teach the offering
  - **When:** I open internal marks
  - **Then:** I see each student's weighted marks, total and what was not counted
- **Scenario:** Share a CSV.
  - **Given:** I may export
  - **When:** I tap Export
  - **Then:** the phone's share menu opens with the file, and the app deletes its copy afterwards
- **Scenario:** Mark sheet.
  - **Given:** results exist
  - **When:** I choose Print
  - **Then:** the phone's print or PDF screen opens with the mark sheet
- **Scenario:** Enrolment on a date.
  - **Given:** I am College Admin
  - **When:** I choose a census date
  - **Then:** I see the enrolment report for that date

**API:** `GET /institutions/{id}/exams/{exam_id}/analysis`, `GET /institutions/{id}/exams/{exam_id}/analysis.csv`, `GET /institutions/{id}/exams/{exam_id}/report.csv`, `GET /institutions/{id}/reports/enrollment`, `GET /institutions/{id}/offerings/{offering_id}/internal-marks`, `GET /institutions/{id}/offerings/{offering_id}/internal-marks.csv`, `GET /institutions/{id}/offerings/{offering_id}/practice` (US-124), `PUT /institutions/{id}/courses/{course_id}/syllabus/{document_id}/reading` (US-126), `PUT /institutions/{id}/courses/{course_id}/syllabus/{document_id}/file` (US-134), `GET /institutions/{id}/question-reports`, `POST /institutions/{id}/question-reports/{question_id}` (US-129), `GET /institutions/{id}/exams/{exam_id}/certificates`, `POST /institutions/{id}/certificates/{certificate_id}/withdraw` (US-130, US-131)

`GET /public/certificates/{number}` (US-131) is only used by the website's public page, which the app opens in the browser.

### User Story US-91 (Pri P3)
- **Summary:** Look after my course.

#### Use Case
- **As a** faculty member
- **I want to** manage outcomes, syllabus and students of my course
- **so that** course information is right in exams and in the chatbot

#### Acceptance Criteria
- **Scenario:** My courses.
  - **Given:** I am faculty
  - **When:** I open Courses
  - **Then:** I see only offerings I teach, with their students
- **Scenario:** Set up an offering.
  - **Given:** I am College Admin
  - **When:** I choose course, term, sections, faculty and registration mode
  - **Then:** the offering is created and students of the sections are registered when the mode is "section"
- **Scenario:** Register students.
  - **Given:** the offering is for chosen students
  - **When:** I tick eligible students
  - **Then:** they are registered, and removing one keeps the history
- **Scenario:** Outcomes.
  - **Given:** I may manage the course
  - **When:** I add CO1 with its text
  - **Then:** it can be used in questions and exams
- **Scenario:** Upload a syllabus.
  - **Given:** I have a PDF or text file on the phone
  - **When:** I choose it
  - **Then:** it is uploaded with progress shown, or refused with the server's reason
- **Scenario:** Scanned file.
  - **Given:** the PDF has no readable text
  - **When:** it is uploaded
  - **Then:** I am told that AI and the chatbot cannot use it
- **Scenario:** Share with students.
  - **Given:** the text is readable
  - **When:** I confirm that it has no exam questions
  - **Then:** the chatbot can use it
- **Scenario:** Try the chatbot.
  - **Given:** I manage the course
  - **When:** I ask a test question
  - **Then:** I see the answer and its source, and it is not saved
- **Scenario:** Old records.
  - **Given:** an offering was moved from the old model
  - **When:** I open it
  - **Then:** it is read only

**API:** `GET POST /institutions/{id}/offerings`, `DELETE GET PUT /institutions/{id}/offerings/{offering_id}`, `GET /institutions/{id}/offerings/{offering_id}/eligible-students`, `POST /institutions/{id}/offerings/{offering_id}/registrations`, `POST /institutions/{id}/offerings/{offering_id}/registrations/sync-sections`, `DELETE /institutions/{id}/offerings/{offering_id}/registrations/{student_user_id}`, `GET POST /institutions/{id}/courses/{course_id}/outcomes`, `DELETE PUT /institutions/{id}/courses/{course_id}/outcomes/{outcome_id}`, `GET POST /institutions/{id}/courses/{course_id}/syllabus`, `GET /institutions/{id}/courses/{course_id}/syllabus/{document_id}/sections/{section_id}`, `GET /institutions/{id}/courses/{course_id}/syllabus/{document_id}/download`, `PUT /institutions/{id}/courses/{course_id}/syllabus/{document_id}/sharing`, `DELETE /institutions/{id}/courses/{course_id}/syllabus/{document_id}`, `POST /institutions/{id}/courses/{course_id}/chat/try`

### User Story US-92 (Pri P3)
- **Summary:** Correct reported chatbot answers.

#### Use Case
- **As a** faculty member who manages the course
- **I want to** see and correct reported answers
- **so that** students stop getting the wrong answer

#### Acceptance Criteria
- **Scenario:** List.
  - **Given:** students reported answers in my course
  - **When:** I open Reported answers
  - **Then:** I see question, answer, source and reason, and never who reported it
- **Scenario:** Correct.
  - **Given:** an answer is wrong
  - **When:** I write a correction
  - **Then:** the student sees it in their chat
- **Scenario:** Add to the material.
  - **Given:** I wrote a correction
  - **When:** I add it to the course material and confirm that it has no exam questions
  - **Then:** the chatbot uses it for everyone
- **Scenario:** Already added.
  - **Given:** the correction is in the material
  - **When:** I edit it
  - **Then:** I am told to delete it from the syllabus first
- **Scenario:** Not available.
  - **Given:** the chatbot is off for the college
  - **When:** I open the menu
  - **Then:** the item is not there

**API:** `GET /institutions/{id}/chat/reports`, `POST /institutions/{id}/chat/reports/{report_id}/correct`, `POST /institutions/{id}/chat/reports/{report_id}/course-material`

---

## Epic Q: College Admin

### User Story US-93 (Pri P2)
- **Summary:** Look after people.

#### Use Case
- **As a** College Admin
- **I want to** approve, add, correct and help students and staff
- **so that** problems at the exam door are solved in a minute

#### Acceptance Criteria
- **Scenario:** Approve students.
  - **Given:** students registered themselves
  - **When:** I approve or reject one
  - **Then:** the list is updated, and the student gets an email when email is set up
- **Scenario:** Find a student.
  - **Given:** I know a name or roll number
  - **When:** I search
  - **Then:** I see matching students, 50 per page, with programme, batch, section and semester
- **Scenario:** Add a student.
  - **Given:** the roll number is new
  - **When:** I enter the details and place
  - **Then:** the student is created, and a password link is emailed or shown to me once
- **Scenario:** Edit a student.
  - **Given:** the student moved to another section
  - **When:** I save the change
  - **Then:** I see which course registrations still need attention
- **Scenario:** Reset a password.
  - **Given:** a student cannot sign in
  - **When:** I choose a link or a new password and give a reason
  - **Then:** the old password stops working and the student must choose a new one
- **Scenario:** Reset during an exam.
  - **Given:** the student has an attempt in progress
  - **When:** I reset the password
  - **Then:** it is refused with the server's message
- **Scenario:** Show once.
  - **Given:** a link or password is shown
  - **When:** I leave the screen
  - **Then:** it cannot be shown again, and it is not in the app's stored data
- **Scenario:** Extra time.
  - **Given:** a student needs it
  - **When:** I set 1 to 200 percent for one or all exams
  - **Then:** it counts for attempts that start after that
- **Scenario:** Invite staff.
  - **Given:** I enter an email and a role
  - **When:** I send the invitation
  - **Then:** it is in the list, where I can send it again or revoke it

**API:** `GET POST /institutions/{id}/invitations`, `POST /institutions/{id}/invitations/{invitation_id}/revoke`, `POST /institutions/{id}/invitations/{invitation_id}/resend`, `POST /institutions/{id}/memberships/approve`, `GET /institutions/{id}/members`, `POST /institutions/{id}/memberships/reject`, `POST /institutions/{id}/members/{user_id}/access-link`, `GET POST /institutions/{id}/students`, `GET /institutions/{id}/students/options`, `PUT /institutions/{id}/students/{user_id}`, `POST /institutions/{id}/students/{user_id}/reset-password`, `GET PUT /institutions/{id}/accommodations`, `DELETE /institutions/{id}/accommodations/{accommodation_id}`

### User Story US-94 (Pri P3)
- **Summary:** Look after the academic structure.

#### Use Case
- **As a** College Admin
- **I want to** manage years, departments, programmes, courses, batches and sections
- **so that** small corrections do not wait for a computer

#### Acceptance Criteria
- **Scenario:** Create and edit.
  - **Given:** I open one of the lists
  - **When:** I save an item with valid values
  - **Then:** the list shows it
- **Scenario:** Duplicate code.
  - **Given:** a programme with the same code exists
  - **When:** I save
  - **Then:** I see "A programme with this code already exists" and my entries are kept
- **Scenario:** In use.
  - **Given:** a department, course or batch is used
  - **When:** I delete it
  - **Then:** it is refused and I see what still uses it
- **Scenario:** Courses by semester.
  - **Given:** a programme has semesters
  - **When:** I add an existing or a new course to one
  - **Then:** it is listed there, and one course can be in several programmes
- **Scenario:** Head of department.
  - **Given:** the person is an active faculty member
  - **When:** I choose them for a department
  - **Then:** they can approve that department's exams and questions
- **Scenario:** Promote a batch.
  - **Given:** the batch is in semester 3
  - **When:** I promote it and confirm
  - **Then:** its students move to semester 4, and a second tap does nothing
- **Scenario:** Old records.
  - **Given:** a programme or batch came from the old model
  - **When:** I open it
  - **Then:** it is read only

**API:** `GET POST /institutions/{id}/academic-years`, `GET POST /institutions/{id}/terms`, `GET POST /institutions/{id}/departments`, `GET POST /institutions/{id}/courses`, `PUT /institutions/{id}/departments/{department_id}/hod`, `DELETE PUT /institutions/{id}/academic-years/{obj_id}`, `DELETE PUT /institutions/{id}/terms/{obj_id}`, `DELETE PUT /institutions/{id}/departments/{obj_id}`, `DELETE PUT /institutions/{id}/courses/{obj_id}`, `GET POST /institutions/{id}/programmes`, `DELETE PUT /institutions/{id}/programmes/{programme_id}`, `GET POST /institutions/{id}/programmes/{programme_id}/courses`, `DELETE PUT /institutions/{id}/programmes/{programme_id}/courses/{placement_id}`, `GET POST /institutions/{id}/batches`, `DELETE PUT /institutions/{id}/batches/{batch_id}`, `POST /institutions/{id}/batches/{batch_id}/promote`, `POST /institutions/{id}/batches/{batch_id}/sections`, `DELETE PUT /institutions/{id}/batches/{batch_id}/sections/{section_id}`

### User Story US-95 (Pri P3)
- **Summary:** Import students from a file on the phone.

#### Use Case
- **As a** College Admin
- **I want to** import a CSV that I received on my phone
- **so that** I can finish an admission list without a computer

#### Acceptance Criteria
- **Scenario:** Choose a file.
  - **Given:** a CSV is in Files, Drive or an email
  - **When:** I open it with the app or choose it
  - **Then:** the app reads it and asks me to check it first
- **Scenario:** Check.
  - **Given:** the file is read
  - **When:** I tap Check
  - **Then:** I see how many rows are new, updated and refused, with a reason for each refused row
- **Scenario:** Import.
  - **Given:** the check is done
  - **When:** I confirm
  - **Then:** valid rows are saved and refused rows are listed
- **Scenario:** Same file twice.
  - **Given:** the file was imported before
  - **When:** I import it again
  - **Then:** students are updated and not doubled
- **Scenario:** Too large.
  - **Given:** the file is over the limit
  - **When:** I choose it
  - **Then:** I see the limit before anything is sent
- **Scenario:** No copy left.
  - **Given:** the import is finished
  - **When:** I leave the screen
  - **Then:** the file's content is deleted from the app

**API:** `POST /institutions/{id}/students/import`

### User Story US-96 (Pri P3)
- **Summary:** College settings.

#### Use Case
- **As a** College Admin
- **I want to** change languages, chatbot, AI keys and see AI use and the audit log
- **so that** I am in control of my college from my phone

#### Acceptance Criteria
- **Scenario:** Languages.
  - **Given:** at least one language stays on
  - **When:** I turn languages on and choose the default
  - **Then:** students can choose among them
- **Scenario:** Chatbot.
  - **Given:** the Super Admin allowed it
  - **When:** I turn it on, set limits or publish a college document
  - **Then:** the change counts at once
- **Scenario:** Chatbot not allowed.
  - **Given:** the Super Admin did not allow it
  - **When:** I open settings
  - **Then:** there is no chatbot item
- **Scenario:** AI key.
  - **Given:** own keys are allowed
  - **When:** I enter a key and test it
  - **Then:** I see whether it works, and later only its last 4 characters
- **Scenario:** Key is never kept.
  - **Given:** I typed a key
  - **When:** I save or leave
  - **Then:** it is not in the app's stored data, logs or screenshots of the app switcher
- **Scenario:** AI use.
  - **Given:** questions were made this month
  - **When:** I open AI usage
  - **Then:** I see spend per faculty member, course and chatbot, for the last 6 months
- **Scenario:** Audit log.
  - **Given:** I choose dates, action or person
  - **When:** I search
  - **Then:** I see the events in the college's time zone and can share them as CSV

**API:** `PUT /institutions/{id}/languages`, `GET /institutions/{id}/ai/usage`, `GET /institutions/{id}/audit-events`, `GET /institutions/{id}/audit-events.csv`, `GET /institutions/{id}/audit-events/filters`, `GET /institutions/{id}/ai/keys`, `DELETE PUT /institutions/{id}/ai/keys/{provider}`, `POST /institutions/{id}/ai/keys/{provider}/test`, `POST /institutions/{id}/ai/keys/{provider}/models`, `GET PUT /institutions/{id}/chat/settings`, `PUT /institutions/{id}/chat/limits`, `POST /institutions/{id}/chat/try`, `GET POST /institutions/{id}/chat/documents`, `DELETE PUT /institutions/{id}/chat/documents/{document_id}`, `GET PUT /institutions/{id}/student-settings` (US-122)

---

## Epic R: Super Admin and Central Reviewer

Lowest priority: these tasks are rare and mostly done at a desk. They are here so that every rule of the product is covered.

### User Story US-97 (Pri P3)
- **Summary:** Super Admin signs in with a second factor.

#### Use Case
- **As a** Super Admin
- **I want to** sign in with my authenticator code or a recovery code
- **so that** the most powerful account is safe on a phone

#### Acceptance Criteria
- **Scenario:** Code needed.
  - **Given:** my password is right
  - **When:** the server answers "MFA code required"
  - **Then:** the app asks for the 6-digit code
- **Scenario:** Recovery code.
  - **Given:** I lost my authenticator
  - **When:** I use a recovery code
  - **Then:** I am signed in and that code cannot be used again
- **Scenario:** Not set up.
  - **Given:** MFA is not set up
  - **When:** I sign in
  - **Then:** I see only the set-up screen, with a button that opens my authenticator app and the key to copy
- **Scenario:** Recovery codes.
  - **Given:** I turn MFA on
  - **When:** the 10 codes are shown
  - **Then:** I can save them, and they are shown only once
- **Scenario:** Used or wrong code.
  - **Given:** a code was used or is wrong
  - **When:** I sign in
  - **Then:** I see the server's message, and that tries are limited
- **Scenario:** Help a colleague.
  - **Given:** another Super Admin lost access
  - **When:** I reset their MFA with a reason
  - **Then:** they are signed out and must set it up again

**API:** `POST /auth/mfa/setup`, `POST /auth/mfa/enable`, `POST /auth/mfa/recovery-codes`, `GET /auth/super-admins`, `POST /auth/super-admins/{user_id}/mfa-reset`

### User Story US-98 (Pri P3)
- **Summary:** Manage colleges.

#### Use Case
- **As a** Super Admin
- **I want to** review requests and manage colleges
- **so that** a new college does not wait for me

#### Acceptance Criteria
- **Scenario:** Home.
  - **Given:** I am Super Admin
  - **When:** I open the app
  - **Then:** I see colleges by status, open requests, colleges above 80% of their AI budget and the latest platform events
- **Scenario:** Decide on a request.
  - **Given:** a college asked to join
  - **When:** I approve or reject it
  - **Then:** it is active with its first admin, or closed
- **Scenario:** Create or edit.
  - **Given:** I have the college's details
  - **When:** I save them
  - **Then:** the profile is updated, with a logo of up to 1 MB (PNG, JPEG or WebP)
- **Scenario:** First admin's access.
  - **Given:** email is not set up
  - **When:** a college is created
  - **Then:** the access details are shown to me once
- **Scenario:** Disable.
  - **Given:** a college must stop
  - **When:** I disable it and confirm
  - **Then:** its people cannot sign in and open sessions stop

**API:** `GET /admin/registrations`, `POST /admin/registrations/{request_id}/approve`, `POST /admin/registrations/{request_id}/reject`, `POST /admin/institutions/{id}/disable`, `POST /admin/institutions/{id}/enable`, `GET POST /admin/institutions`, `PUT /admin/institutions/{id}`, `DELETE PUT /institutions/{id}/logo`, `GET /admin/dashboard`

### User Story US-99 (Pri P3)
- **Summary:** Help any user.

#### Use Case
- **As a** Super Admin
- **I want to** find an account and fix access
- **so that** people can work again quickly

#### Acceptance Criteria
- **Scenario:** Search.
  - **Given:** I know a name, email or roll number
  - **When:** I type 2 or more characters
  - **Then:** I see matching accounts with their colleges, roles and status
- **Scenario:** Disable or enable.
  - **Given:** I give a reason
  - **When:** I disable an account
  - **Then:** its sessions stop at once
- **Scenario:** Access link or new password.
  - **Given:** the account is active and is not a Super Admin
  - **When:** I send a link or set a password with a reason
  - **Then:** the user can get in, and what is shown to me is shown once
- **Scenario:** Change roles.
  - **Given:** the person is staff
  - **When:** I change their college roles with a reason
  - **Then:** the change is saved, unless they are the last College Admin
- **Scenario:** Add a user.
  - **Given:** the college exists
  - **When:** I add staff or a student
  - **Then:** the account is created and gets a password link
- **Scenario:** Import a file.
  - **Given:** I have a CSV of students or staff
  - **When:** I check and then import it
  - **Then:** valid rows are saved and refused rows have a reason

**API:** `GET /admin/institutions/{id}/user-options`, `POST /admin/institutions/{id}/users`, `POST /admin/institutions/{id}/import`, `GET /admin/users`, `GET /admin/users/{user_id}`, `POST /admin/users/{user_id}/disable`, `POST /admin/users/{user_id}/enable`, `POST /admin/users/{user_id}/access-link`, `POST /admin/users/{user_id}/reset-password`, `PUT /admin/users/{user_id}/roles`

### User Story US-100 (Pri P3)
- **Summary:** Control AI cost and platform settings.

#### Use Case
- **As a** Super Admin
- **I want to** manage budgets, prices, keys and the chatbot switch, and read reports
- **so that** AI cost stays under control

#### Acceptance Criteria
- **Scenario:** Budgets.
  - **Given:** a college needs more
  - **When:** I change its budget or add a top-up with a reason
  - **Then:** the new amount counts at once
- **Scenario:** Prices.
  - **Given:** a model has no price
  - **When:** I add its price per million tokens
  - **Then:** colleges can use it again
- **Scenario:** Keys.
  - **Given:** I have a platform key
  - **When:** I save and test it
  - **Then:** I see whether it works and only its last 4 characters
- **Scenario:** Own keys.
  - **Given:** a college wants to use its own key
  - **When:** I allow or stop it
  - **Then:** the college sees or loses that setting
- **Scenario:** Chatbot switch.
  - **Given:** the chatbot is off for a college
  - **When:** I turn it on
  - **Then:** its College Admin can set it up
- **Scenario:** Reports.
  - **Given:** I open usage, the audit log or a college's exam report
  - **When:** I choose college and dates
  - **Then:** I see the figures, and am told that my access is recorded

**API:** `GET /admin/institutions/{id}/exams/{exam_id}/report`, `GET /admin/audit-events`, `GET /admin/audit-events.csv`, `GET /admin/audit-events/filters`, `GET /admin/ai/budgets`, `PUT /admin/ai/default-budget`, `PUT /admin/ai/budgets/{institution_id}`, `POST /admin/ai/budgets/{institution_id}/topups`, `GET /admin/ai/usage`, `PUT /admin/ai/global-budget`, `GET POST /admin/ai/prices`, `DELETE PUT /admin/ai/prices/{price_id}`, `GET /admin/ai/keys`, `PUT /admin/ai/keys/colleges/{institution_id}`, `DELETE PUT /admin/ai/keys/{provider}`, `POST /admin/ai/keys/{provider}/test`, `POST /admin/ai/keys/{provider}/models`, `GET /admin/chat/colleges`, `PUT /admin/chat/colleges/{institution_id}`

### User Story US-101 (Pri P3)
- **Summary:** Review the global library.

#### Use Case
- **As a** Central Academic Reviewer
- **I want to** review shared questions, and as staff use approved ones
- **so that** good questions are used by every college

#### Acceptance Criteria
- **Scenario:** Review.
  - **Given:** a question waits for review
  - **When:** I approve it, or reject it with a reason
  - **Then:** colleges can use it, or it stays out
- **Scenario:** No source shown.
  - **Given:** a college shared the question
  - **When:** I open it
  - **Then:** the college's name is not shown
- **Scenario:** Make questions.
  - **Given:** I am a reviewer
  - **When:** I ask the AI for global questions
  - **Then:** they wait for review
- **Scenario:** Use in my college.
  - **Given:** I am staff and a question is approved
  - **When:** I add it to my college
  - **Then:** it can be used in our exams
- **Scenario:** Remove.
  - **Given:** we no longer want it
  - **When:** I remove it
  - **Then:** new exams do not use it and existing ones keep it

**API:** `POST /global/ai/generate`, `GET /global/ai/jobs`, `POST /global/ai/jobs/{job_id}/cancel`, `POST /global/ai/jobs/{job_id}/retry`, `POST /global/questions/versions/{version_id}/review`, `POST /global/library/search`, `GET /institutions/{id}/library/adopted`, `DELETE /institutions/{id}/library/adopted/{version_id}`

---

## Epic S: Safety, stores and notifications

### User Story US-102 (Pri P1)
- **Summary:** My data is safe on the phone.

#### Use Case
- **As a** student or staff member
- **I want to** trust the app with my account and answers
- **so that** a lost or shared phone does not expose me

#### Acceptance Criteria
- **Scenario:** Only what is needed.
  - **Given:** I use the app
  - **When:** it stores data on the phone
  - **Then:** it is limited to tokens, the last exam list, the open attempt and settings, all encrypted or in the app's private storage
- **Scenario:** Wiped at sign-out.
  - **Given:** I sign out or another person signs in
  - **When:** the app opens again
  - **Then:** nothing of the earlier user can be seen
- **Scenario:** Secure connection only.
  - **Given:** someone tries to read the traffic
  - **When:** the app connects
  - **Then:** it uses HTTPS with normal certificate checks, and never falls back to HTTP
- **Scenario:** No secrets in the app.
  - **Given:** someone unpacks the app file
  - **When:** they search it
  - **Then:** they find no API key, proxy secret or server password
- **Scenario:** App switcher.
  - **Given:** an exam, result or key screen is open
  - **When:** I open the app switcher
  - **Then:** its picture does not show the content
- **Scenario:** Crash reports.
  - **Given:** the app crashes
  - **When:** a report is made
  - **Then:** it has no names, answers, chat text, tokens or web addresses with tokens
- **Scenario:** Permissions.
  - **Given:** I install the app
  - **When:** I use it normally
  - **Then:** it asks for nothing except notifications and a file I choose myself

### User Story US-103 (Pri P1)
- **Summary:** Install the app from the stores and keep it current.

> Needs B4. All scenarios but the last work with today's API. Supported system versions are fixed when the build starts, from the Flutter version chosen then.

#### Use Case
- **As a** student
- **I want to** install the app on an ordinary phone and be told when it is too old
- **so that** my exam does not fail because of the app

#### Acceptance Criteria
- **Scenario:** Supported phones.
  - **Given:** my phone runs a supported Android or iOS version
  - **When:** I open the store
  - **Then:** I can install the app
- **Scenario:** Low-cost phone.
  - **Given:** a phone with 3 GB of memory and a 100-question exam
  - **When:** I move between questions
  - **Then:** each opens in under 0.3 seconds and scrolling is smooth
- **Scenario:** Small screen.
  - **Given:** a screen 360 dp wide
  - **When:** I use any student screen
  - **Then:** nothing scrolls sideways
- **Scenario:** Exam day load.
  - **Given:** 1,000 students start within 60 seconds
  - **When:** they use the app
  - **Then:** it makes no more requests per student than the website
- **Scenario:** Test before release.
  - **Given:** a new version is ready
  - **When:** the release checks run
  - **Then:** the exam flow passes on a real Android phone and a real iPhone, including flight mode and a closed app
- **Scenario:** Store information.
  - **Given:** the app is sent for review
  - **When:** the store asks about data, AI and test access
  - **Then:** the privacy details are correct and a synthetic test college is provided
- **Scenario:** Version too old.
  - **Given:** a version can no longer be used safely
  - **When:** I open it
  - **Then:** I am asked to update, but never while an attempt is in progress

**API:** `GET /public/app`

### User Story US-104 (Pri P2)
- **Summary:** Push messages for exams, results and approvals.

> Needs B3. The email outbox (`notifications` table) already has the events, the single sending and the retries; push would be a second way to deliver them.

#### Use Case
- **As a** student or staff member
- **I want to** get a message on my phone when something changes
- **so that** I know at once, also without email

#### Acceptance Criteria
- **Scenario:** Exam scheduled or moved.
  - **Given:** I allowed notifications
  - **When:** an exam of mine is scheduled or its time changes
  - **Then:** I get a message that opens it
- **Scenario:** Result.
  - **Given:** my result is published
  - **When:** the message arrives
  - **Then:** it says that a result is ready, without the marks
- **Scenario:** Approval.
  - **Given:** an exam waits for me or mine was sent back
  - **When:** the message arrives
  - **Then:** it opens that exam
- **Scenario:** Quiet in an exam.
  - **Given:** I have an attempt open in the app
  - **When:** a message arrives
  - **Then:** it is not shown until I finish
- **Scenario:** Signed out.
  - **Given:** I signed out on this phone
  - **When:** something changes
  - **Then:** this phone gets no message
- **Scenario:** Choice.
  - **Given:** I turned one kind off
  - **When:** it happens
  - **Then:** I get no push for it, and email stays as it is

### User Story US-105 (Pri P2)
- **Summary:** Ask for my account to be deleted.

> Needs B1. What must be kept, and for how long, is a decision for the owner and the colleges. It also belongs to the data protection work (assumption A8).

#### Use Case
- **As a** student or staff member
- **I want to** ask in the app for my account and data to be deleted
- **so that** I decide about my data

#### Acceptance Criteria
- **Scenario:** Ask.
  - **Given:** I am signed in
  - **When:** I ask for deletion and confirm with my password
  - **Then:** my request goes to the college and I see its status
- **Scenario:** What is kept.
  - **Given:** I read the request screen
  - **When:** I look for the consequences
  - **Then:** I see what is deleted, what the college must keep (such as results) and for how long
- **Scenario:** During an exam.
  - **Given:** an attempt is in progress
  - **When:** I ask for deletion
  - **Then:** I am told to finish it first
- **Scenario:** From the website.
  - **Given:** I removed the app
  - **When:** I open the public deletion page
  - **Then:** I can make the same request

---

## Left on the website

| Endpoints | Why |
|---|---|
| `GET /health`, `POST /internal/scheduler/tick` | Server operation, not for users |
| `GET /auth/tenant/{institution_id}/context` | Technical check, not used by the website either |
| `POST /registrations` | A college applies once, on the public website |
| `POST /admin/institutions/{id}/password-resets/preview`, `GET POST /admin/institutions/{id}/password-resets`, `GET .../password-resets/{rid}`, `POST .../password-resets/{rid}/links` | Resetting a whole college is rare and has a wide effect; the Super Admin does it at a desk, where the list of links is also safer than on a phone (US-58) |
| `POST /institutions/{id}/exams/question-choices`, `POST /institutions/{id}/versions/set-course` | Going through a long list of questions is desk work; the app keeps the choice and shows how many were chosen (US-114, US-115) |
| `GET /institutions/{id}/deletion-requests`, `PUT .../deletion-requests/records-kept`, `POST .../deletion-requests/{rid}/complete`, `POST .../deletion-requests/{rid}/decline` | Deleting a person's data cannot be undone; the College Admin decides at a desk (US-105) |
| `GET POST /institutions/{id}/grade-levels`, `GET POST /institutions/{id}/class-groups`, `GET POST /institutions/{id}/teacher-assignments`, `POST /institutions/{id}/enrollments`, `POST /institutions/{id}/enrollments/transfer`, `POST /institutions/{id}/roster/import`, `DELETE PUT /institutions/{id}/grade-levels/{obj_id}`, `DELETE PUT /institutions/{id}/class-groups/{obj_id}`, `GET /institutions/{id}/class-groups/available-for-exam`, `DELETE /institutions/{id}/teacher-assignments/{assignment_id}` | Old class-group model. It stays on the website (owner decision 3); the app uses programmes, batches, sections and offerings |
| `POST GET /institutions/{id}/paper-imports`, `GET DELETE .../paper-imports/{pid}`, `PUT .../paper-imports/{pid}/questions/{no}`, `POST .../paper-imports/{pid}/save` | Comparing a question paper with what AI found needs a large screen (US-111) |
| `GET /institutions/{id}/exams/{eid}/live` | The live view is for the desk or the exam hall's computer; the app may follow. The app does send `POST /attempts/{id}/signal` every 30 seconds (US-112) |
| `POST /institutions/{id}/exams/{eid}/marking/{version_id}/suggestions`, `GET PUT /institutions/{id}/ai-marking` | Marking is on the website (US-113). The app shows students the notice (`ai_marking` in `GET /student/exams`) |
| `POST /institutions/{id}/versions/approve-many`, `POST /institutions/{id}/versions/submit-many` | Reviewing many questions is done on a large screen; the app approves one at a time (US-110) |
| `GET /institutions/{id}/questions/import/template`, `POST /institutions/{id}/questions/import` | A question spreadsheet is filled and corrected on a computer (US-109) |
| `GET /public/sso`, `POST /auth/sso/start`, `POST /auth/sso/finish`, `POST /auth/sso/second-factor`, `GET /institutions/{id}/sso`, `PUT /institutions/{id}/sso/{provider}` | Sign-in with Google or Microsoft needs the phone's browser and a return link, and Apple asks for a further option next to it. People sign in to the app with their password (US-53) |
| `POST /institutions/{id}/documents`, `GET /institutions/{id}/documents/{document_id}/download` | Old uploads, replaced by the course syllabus (US-43) |
