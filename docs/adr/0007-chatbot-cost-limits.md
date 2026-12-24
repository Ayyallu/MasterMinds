# ADR-0007: Chatbot cost limits inside the college AI budget

## Status
Proposed (2026-12-24). Applies to US-63. Extends ADR-0002.

## Context
The AI budget (US-37) was made for a few large requests by faculty. Chat is many
small requests by students. Usage reports are built from generation jobs, and
jobs on a college's own key have no rupee cost (US-59).

## Decision
- **Three limits, checked in this order:** questions per student per day
  (default 20, college time zone), the chat share of the monthly budget
  (default 30%), then the college's whole AI budget.
- **Own key:** a monthly number of questions (default 2,000) replaces the rupee limits.
- **Reserve, then settle** as in ADR-0002, on the same locked monthly row. Chat
  has its own columns, included in the college totals, so the 80% warning still works.
- The reservation is the most the question can cost: text length plus the
  largest allowed answer.
- **Chat gets its own model setting.** Without a price for that model, chat on
  the platform key is paused, as for question generation.
- Counts per course and month are kept in `chat_usage` without student ids, so
  deleting chats does not change the reports.
- Failed questions do not count against the student.

## Alternatives considered
- **Store each question as a generation job:** reuses the reports, but mixes
  student text into staff job lists and retention rules.
- **A separate chat budget in rupees:** clear, but a second number to manage.
- **Daily limit only:** 60 students at 20 a day could still use a month's budget in a day.

## Consequences
- Positive: students cannot use up the budget faculty need; safe with parallel requests.
- Negative: all chat in a college briefly waits on one database row. The lock is
  held for a few milliseconds, never during an AI call.
