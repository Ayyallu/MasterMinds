# ADR-0006: The chatbot is locked by the exam clock

## Status
Accepted (2026-12-24); the lock is built (US-62). US-60 applies it to questions and old chats.

## Context
A chatbot in the same product as the exam must not help during it. Exams have a
window (`start_at` to `end_at`) that may be longer than the exam itself, extra
time may run past it (US-17), and a student may belong to two colleges.

## Decision
The server works out the lock for each request from the student's exams in
**all** their colleges:

| Situation | Locked |
|---|---|
| The student has an attempt in progress | Everything, until submitted or its deadline |
| An exam aimed at the student is inside its window | That course, started and submitted or not |
| The same, but the exam has no course or targets the whole college | Everything |
| Questions about the college itself (US-65), while only a course is locked | Nothing: college information stays open |
| Exam closed early by an admin | Unlocked, unless the student's attempt is still open |

- Locked means no new questions **and** no reading of old chats.
- It uses the clock and `exam_audience` rules, not only the saved exam status,
  which may be a few seconds late.
- It is checked before the AI call and again before the answer is returned.
- If the check itself fails, the chat is refused.

## Alternatives considered
- **Lock everything for the whole window:** simplest, but a quiz open for a week
  would remove the chatbot for a week.
- **Lock only during the attempt:** a student who has finished could look up
  answers for one who has not.
- **Lock in the browser:** easy to bypass.

## Consequences
- Positive: no exam setting to remember; extra time works by itself.
- Negative: a student who finished a course's exam waits for its window to end.
- Another course's material stays readable before the student starts. Accepted.
- It cannot stop other AI tools or a printed copy of old answers.
