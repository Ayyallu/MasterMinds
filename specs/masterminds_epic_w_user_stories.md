# MasterMinds user stories: Epic W, AI generation in a queue (2026-12-30)

Owner request (2026-12-30): AI questions run in a queue, and the person sees the status. Status: built on 2026-12-30 (website and app).
Design: `docs/adr/0008-ai-generation-queue.md` (proposed).

| Order | Story | Pri | Effort | Builds on |
|---|---|---|---|---|
| 1 | US-119 Ask for AI questions, carry on working and see the status | P1 | L | AI generation (Phase 5, US-41), budgets (US-37) |
| 2 | US-120 Cancel a request or try it again | P2 | S | US-119 |

Lines marked "Proposed" are defaults for the owner to change.

---

## User Story US-119 (Pri P1)
- **Summary:** Ask for AI questions, carry on working and see the status.

### Use Case
- **As** Faculty
- **I want to** send my request for AI questions to a queue and see how far it is
- **so that** I can go on working, and know whether to wait, come back later or do something

### Acceptance Criteria
- **Scenario:** The request is accepted at once.
  - **Given:** I have filled in the form for 50 questions
  - **When:** I press Generate
  - **Then:** within 2 seconds I see my request with the status "Waiting", and I can leave the page
- **Scenario:** Waiting in line.
  - **Given:** other requests are ahead of mine
  - **When:** I look at my request
  - **Then:** it says "Waiting, 3 requests ahead of yours"
- **Scenario:** See the progress.
  - **Given:** my request is being worked on
  - **When:** I look at it
  - **Then:** it says "Making questions: 20 of 50", and the number changes without reloading the page
- **Scenario:** Finished.
  - **Given:** the AI is done
  - **When:** I open AI generation, also on another device
  - **Then:** the request says "Ready" with the number stored, duplicates and rejected, and a link to its questions in review
- **Scenario:** Only a part worked.
  - **Given:** the AI failed for some of the questions
  - **When:** the request ends
  - **Then:** it says "Partly ready: 40 of 50" and names what is missing
- **Scenario:** It failed.
  - **Given:** the AI company refuses or does not answer
  - **When:** all tries are used up
  - **Then:** it says "Failed" with a reason that I can act on, and the held budget is free again
- **Scenario:** No budget.
  - **Given:** my college's budget cannot cover the request
  - **When:** I press Generate
  - **Then:** I am told at once, and nothing is put in the queue
- **Scenario:** The server restarts.
  - **Given:** my request is waiting or being worked on
  - **When:** a new version of MasterMinds is released
  - **Then:** the request goes on by itself, and no question is stored twice
- **Scenario:** One college cannot block another.
  - **Given:** one college has 10 requests waiting
  - **When:** I send the first request of my college
  - **Then:** mine starts next, as soon as a place is free
- **Scenario:** Who sees what.
  - **Given:** requests of several people and colleges
  - **When:** I open the list
  - **Then:** as Faculty I see mine, as College Admin those of my college, and never those of another college

### Notes
- Statuses on screen: Waiting, Making questions, Ready, Partly ready, Failed, Cancelled.
- The list shows the last 30 days, newest first, with course, number of questions and time.
- The home screen shows "Questions ready" when a request finished since the last visit to the list. Proposed: no email.
- Proposed: at most 2 requests of a college run at the same time, and a person can have 5 unfinished ones. The limit of 10 requests an hour stays.
- If the AI key was removed while the request waited, it fails and says so.
- The Central Academic Reviewer's requests for the global library use the same queue and list.
- The app shows the same statuses. Paper import and mark suggestions keep their own screens for now.
- Every question still needs review; the queue changes nothing about that.

---

## User Story US-120 (Pri P2)
- **Summary:** Cancel a request or try it again.

### Use Case
- **As** Faculty
- **I want to** stop a request that I sent by mistake, or repeat one that failed
- **so that** I neither waste my college's budget nor fill in the form again

### Acceptance Criteria
- **Scenario:** Cancel while waiting.
  - **Given:** my request has the status "Waiting"
  - **When:** I press Cancel and confirm
  - **Then:** it says "Cancelled", the AI is never asked, and the held budget is free again
- **Scenario:** Cancel while it runs.
  - **Given:** the AI has made 20 of 50 questions
  - **When:** I press Cancel and confirm
  - **Then:** nothing more is asked, no question is stored, and only what the AI already used is charged
- **Scenario:** Cancelled just too late.
  - **Given:** the request finished a moment ago
  - **When:** I press Cancel
  - **Then:** I am told that it is already finished, and the questions stay
- **Scenario:** Try again.
  - **Given:** a failed request
  - **When:** I press Try again
  - **Then:** a new request with the same choices is in the queue, checked against the budget again
- **Scenario:** Not my request.
  - **Given:** a request of another faculty member
  - **When:** I try to cancel it
  - **Then:** the server refuses it; a College Admin of the college may cancel it

### Notes
- The confirmation for a running request says that part of the cost is already used.
- Audit: `ai.generation_cancelled` with the number of the request.

---

## Questions for the owner
1. Should faculty get a message on the phone when the questions are ready? Written here: only a note on the home screen.
2. When a running request is cancelled, should the finished questions be kept? Written here: no.

## Left out on purpose
- An exact time when a request will be ready; the AI company's speed varies too much.
- Changing the order of the queue by hand, and paying for a faster place.
- Making questions during a live exam for that exam.
