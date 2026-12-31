# Discussion notes (not yet a user story)

Collected from the owner's discussion. Written up as user stories US-132 to US-136 in `masterminds_epic_y_user_stories.md`. Nothing here is built yet.

## 1. Practice questions stay in practice (2026-12-31)

Owner: questions taken or generated for practice must not come in exams; they are only for practice.

Today (checked in the code):
- A marked exam's question rules leave out questions marked "Allowed in practice".
- Faculty can still choose such a question by hand, with a warning.
- Removing the mark makes the question drawable by rules again.
- AI generation has no "for practice" choice and does not set the mark.

Open points for the story:
- Block choosing by hand in marked exams as well.
- Let AI generation make questions "for practice", marked automatically.
- Whether the mark can be removed once set (students may have seen the answer).
- What happens to marked exams that already hold such a question.

## 2. Practice questions are easy or medium (2026-12-31)

Owner: practice questions should be generated at low or medium level, never hard.

Today: nothing limits the difficulty of practice questions.

Open points for the story:
- Does "never hard" also stop staff from marking an existing hard question "Allowed in practice", or from writing one for practice?
- What happens to hard questions already marked for practice.

## 3. Once tagged for practice, only for practice (2026-12-31)

Owner: faculty can also prepare questions for practice (not only AI). Once a question has the practice tag it must not come in other exams.

This answers points in note 1: choosing such a question by hand in a marked exam is to be blocked, not warned.

Open points for the story:
- Can the tag be removed at all, for example when it was set by mistake and no student has seen the question?
- Whether the easy or medium rule of note 2 also applies to questions that faculty prepare.

## 4. Questions from a whole scanned textbook (2026-12-31)

Owner: for a course (example: Operating Systems), allow uploading the complete book, also as a scan. The faculty set the level (such as medium or high) and pick any of the 4 question types, and tell the system to use the course's PDF. The AI reads the whole PDF and takes questions only from it, never from outside.

Open points for the story:
- Scanned pages need text recognition (OCR): which service, its cost, which languages.
- File size limit for a whole book.
- Whole book or chosen chapters in one request, and how the AI budget covers it.
- How "only from the book" is checked, beyond asking the AI and faculty review.
- The college's right to upload the book and send its text to the AI provider.

## 5. Upload chapter by chapter (2026-12-31)

Owner: the college has the right to scan and use its books. Under a course keep chapters (Chapter 1, Chapter 2, ...) and upload each chapter as its own scan of about 15 to 20 pages. This is the way to do note 4, rather than one file for the whole book.

Effect on note 4:
- Each file is small, so the 10 MB limit is likely enough (depends on scan quality).
- Scans still need text recognition.
- A chapter of 15 to 20 pages is probably 30,000 to 60,000 characters (estimate), more than the 12,000 sent in one request today, so a chapter needs several requests or a higher limit.

## 6. Send a chapter in parts, and add OCR (2026-12-31)

Owner: do not raise the send limit. Send the chapter a little at a time, like a queue: the first part, and when it has succeeded the next one. Add OCR for the scans.

Today: AI question requests already wait in a queue (US-119), and question paper import already sends a long text in parts (US-111). Both can be a base.

Open points for the story:
- If one part fails: retry it, then stop or continue, keeping the questions already made.
- How the chosen number of questions is shared over the parts.
- Which OCR service, its cost and languages.

## 7. Ask how many questions (2026-12-31)

Owner: when a chapter is uploaded and questions are generated, ask the user how many. If they want 100 or 200 questions for a chapter, generate that many.

Added to US-136.

## 8. Reuse for new students (2026-12-31)

Owner: once these are kept for a college, they can be used again and again. New students come next semester and the same questions can be used for them.

Today (checked in the code): questions belong to the college and course, not to a batch, so they can already be reused. A marked exam's rule always takes the first matching questions (oldest first), so with a large bank the same ones are picked every time and the rest are only used if chosen by hand.

Open point: should rules pick at random, or prefer questions not used before?

## 9. No hard questions in practice, also from faculty (2026-12-31)

Owner: yes, block it. Added to US-133. This answers the open point of note 2.

## 10. Rules pick at random (2026-12-31)

Owner: the same questions must not come again and again; they must be picked at random. Written as US-137.
