# Discussion notes (not yet a user story)

Collected from the owner's discussion. To be turned into one user story when the discussion ends. Nothing here is built yet.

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
