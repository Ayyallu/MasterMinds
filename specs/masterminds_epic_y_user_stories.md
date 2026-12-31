# MasterMinds user stories: Epic Y, practice questions and questions from textbook chapters (2026-12-31)

Owner request (2026-12-31), collected in `specs/discussion_notes.md`. **Status: US-132, US-133, US-134 (migration `0055_practice_and_chapters`), US-135 (migration `0056_read_scans`), US-136 and US-137 are built.** The "Proposed" lines of the built stories were built as written.

| Step | Story | Effort | Builds on |
|---|---|---|---|
| 1 | US-132 Practice questions stay in practice | M | Practice tests (US-106), self-practice (US-124), choosing by hand (US-115) |
| 2 | US-133 Generate practice questions, easy or medium | S | US-132, AI generation (US-40, US-41), queue (US-119) |
| 3 | US-134 Upload a course's textbook chapter by chapter | M | Syllabus files (US-43) |
| 4 | US-135 Read scanned pages (OCR) | L | US-134 |
| 5 | US-136 Generate questions from a whole chapter, part by part | M | US-135, US-119, paper import (US-111) |
| 6 | US-137 Exam rules pick questions at random | S | Exam approval (US-32), choosing by hand (US-115) |

Steps 1, 2 and 6 need no OCR and can be released first.

**For all stories**
- Chapters and their approved questions belong to the college's course and are used again in later semesters for new students.
- Questions made by AI still need review and approval before use.
- The correct answers of a marked exam are never shown to students.
- Lines marked "Proposed" were not said by the owner. They are defaults to change.

---

### User Story US-132: Practice questions stay in practice

- **As a** faculty member
- **I want** a question tagged for practice to be used only for practice
- **so that** students never meet a practice question, whose answer they may have seen, in an exam that counts

**Acceptance criteria**
- **Given** a question is tagged "Allowed in practice", **when** a marked exam is drawn by its rules, **then** that question is not picked (built with US-124).
- **Given** the same question, **when** someone tries to choose it by hand for a marked exam, **then** it cannot be chosen.
- **Given** a draft or waiting exam already holds it, **when** it is approved, **then** approval is refused and names the question.
- **Given** faculty write or import a question themselves, **when** they save it, **then** they can tag it for practice.
- Proposed: exams already approved keep their frozen questions.
- Proposed: the tag can be removed only while no student has been shown the question; after that it stays.
- Proposed: a question used in an exam whose results are published may still be tagged for practice later.

### User Story US-133: Generate practice questions, easy or medium

- **As a** faculty member
- **I want** to ask the AI for questions for practice
- **so that** students get easy and medium questions to practise, without me tagging each one

**Acceptance criteria**
- **Given** the AI generation form, **when** I choose "For practice", **then** only easy and medium can be chosen, never hard.
- **Given** a request for practice, **when** the questions are stored, **then** each is already tagged for practice and still waits for review.
- **Given** a request for practice, **when** I choose types, **then** only the four objective types are offered.
- **Given** the AI returns a hard question for practice, **when** it is checked, **then** it is rejected.
- **Given** a hard question, also one that faculty wrote or imported, **when** someone tries to tag it for practice, **then** it is refused (owner decision 2026-12-31).
- Proposed: hard questions already tagged for practice are no longer used in practice; those a student has seen also stay out of marked exams.

### User Story US-134: Upload a textbook chapter by chapter

- **As a** faculty member
- **I want** to add chapters to a course and upload each chapter's scan
- **so that** questions can be made from the college's own book

**Acceptance criteria**
- **Given** a course I manage, **when** I add "Chapter 1" with a PDF of about 15 to 20 scanned pages, **then** it is listed under the course in chapter order.
- **Given** an uploaded chapter, **when** I upload a new scan for it, **then** it replaces the old one and existing questions are kept.
- **Given** a file over the size limit (10 MB today), **when** I upload it, **then** I am told the limit.
- Proposed: the uploader confirms that the college has the right to use the book and to send its text to the AI provider.
- Proposed: students cannot open a chapter unless faculty allow it, as for other course files.

### User Story US-135: Read scanned pages

- **As a** faculty member
- **I want** the text of a scanned chapter to be read
- **so that** the AI can use it

**Acceptance criteria**
- **Given** a scanned PDF, **when** it is uploaded, **then** its text is read in the background and I see "Reading", "Ready" or "Could not read".
- **Given** the text is ready, **when** I open the chapter, **then** I can check it page by page.
- **Given** a page cannot be read, **when** reading ends, **then** I am told which pages.
- Owner decision 2026-12-31: the college's AI provider reads the pages, so pictures of them leave our server and the cost comes from the AI budget. The text is copied in the language of the page.
- As built: a chapter is read right after its upload; at most 60 pages at once; only pages that were not read are sent again. A wrongly read page cannot be corrected by hand: scan it again and replace the file.
- Still to do before release: try it with real scans and a real model.

### User Story US-136: Generate questions from a whole chapter

- **As a** faculty member
- **I want** to choose chapters, levels and question types and get questions only from that text
- **so that** I can prepare questions from the whole chapter in one request

**Acceptance criteria**
- **Given** a ready chapter, **when** I ask for questions, **then** the text is sent in parts within today's limit, one after another: the next part only after the last one succeeded.
- **Given** a ready chapter, **when** I start a request, **then** I am asked how many questions to generate, for example 100 or 200.
- **Given** I asked for that number, **when** the request ends, **then** that many questions are stored. Duplicates and invalid ones are replaced by further tries; if the chapter cannot give that many, I am told how many were made and why.
- **Given** a number of questions, **when** the chapter has several parts, **then** the number is spread over the parts.
- Today one request is limited to 50 questions (`AI_MAX_POOL_SIZE`); this must be raised for chapter requests. Proposed: at most 200 in one request.
- **Given** the request is running, **when** I look at it, **then** I see how many parts are done.
- **Given** a part fails after retries, **when** the request stops, **then** the questions already made are kept and I am told which part failed.
- **Given** a generated question, **when** it is stored, **then** it names the chapter and page it came from, and one without a source is rejected.
- **Given** the AI is told to use only the chapter, **when** faculty review the questions, **then** they check this; the system cannot guarantee it.
- **Given** a college's AI budget, **when** the request is made, **then** the cost of all parts is reserved first.
- Proposed: a failed part can be tried again without repeating the finished ones.
- As built: up to 20 chapters in one request; further tries ask for at most half more questions than requested, and their cost is held too. Cancelling keeps the questions of finished parts.

### User Story US-137: Exam rules pick questions at random

- **As a** faculty member
- **I want** an exam's rules to pick questions at random
- **so that** new students do not get the same questions every semester

**Acceptance criteria**
- **Given** more matching questions than a rule needs, **when** the exam is approved, **then** they are picked at random, not oldest first (owner decision 2026-12-31).
- **Given** questions chosen by hand, **when** the exam is approved, **then** they are kept as chosen and the rules fill the rest at random.
- **Given** an approved exam, **when** students take it, **then** all have the same set of questions, as today.
- Proposed: questions not used in an earlier exam of the course are picked first, at random among them, so repeats come only when the unused ones run out.
- Proposed: the college's own questions are still picked before shared ones, as today. As built: an unused shared question comes before an own one that was used already.
