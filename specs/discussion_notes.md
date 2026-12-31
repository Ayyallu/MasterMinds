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
