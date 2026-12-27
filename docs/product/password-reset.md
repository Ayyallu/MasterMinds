# Capability: Super Admin password reset

Stories: US-57 (one user) and US-58 (a whole college) in `specs/masterminds_college_user_stories.md`. US-57 was built on 2026-12-24, US-58 on 2026-12-27.

## Capability
The Super Admin can end the current password of any non-Super-Admin user, or of everyone in one college, from the Users page. The owner of the account sets a new password through a one-time link. A forgotten or leaked password stops working at once, and the password the user ends up with is known only to them.

## Constraints
**Fixed (existing repository rules)**
- The Super Admin (with MFA) for any user; a College Admin only for students who belong solely to their college (owner decision, 2026-12-24).
- Super Admins are never reset here; they use the MFA reset by another Super Admin. Nor is the actor's own account.
- An administrator may set a password (owner decision, 2026-12-24), but the user must replace it before doing anything else. It is never emailed or logged. Links are stored only as hashes and work once.
- Audit detail holds ids, counts and the reason only.
- An account has one password for every college it belongs to, so a reset affects all of them and is audited in each.
- No schema change at startup; migrations only.

**Needed for a safe reset**
- **Never interrupt an exam.** A reset revokes the refresh token, so a student writing an exam would be signed out within 15 minutes and could not get back in. US-57 refuses while an attempt is in progress; US-58 also refuses when an exam is close.
- All password, session and link changes for one account happen in one transaction.
- Bulk emails need the outbox: sending inside the request would time out. The outbox stores ids only, so the link must be created when the email is sent, never kept in the row.
- Bulk is limited to one college at a time. There is no "every college" button.

## Implementation contract
**Actors and surfaces:** Super Admin; `/admin/users` row action (US-57) and the page `/admin/institutions/{id}/password-resets` (US-58).

**Account states:** active with password -> reset (password unusable, signed out, link open) -> active with a new password. If the link expires, the Super Admin resends it, or the user uses "Forgot password" when they have an email. Pending and disabled accounts do not change.

**Interfaces**
| Endpoint | Input | Result |
|---|---|---|
| `POST /admin/users/{uid}/reset-password` | reason (3 to 500), optional `new_password` | `email_sent`, `sent_to`, expiry; link only when not sent. 403 Super Admin, 400 self, 409 pending, disabled or writing an exam |
| `POST /institutions/{id}/students/{uid}/reset-password` | same | same; 404 not a student here, 403 account shared with another college |
| `POST /admin/institutions/{id}/password-resets/preview` | scope: all, students, staff | counts: to reset, without email, skipped by reason, blocking exams |
| `POST /admin/institutions/{id}/password-resets` | scope, reason, college code, TOTP code, idempotency key | the reset with its counts; the same key gives the first result |
| `GET /admin/institutions/{id}/password-resets` and `.../{rid}` | none | counts sent, waiting, failed |
| `POST /admin/institutions/{id}/password-resets/{rid}/links` | none | one-time CSV for users without email; the links are made at this moment. 409 the second time |

**Reuse:** `user_admin_service.issue_access_link`, `auth_service._revoke_all_user_tokens` (ends sessions and older links), `reserve_mfa_attempt`, `notification_service` outbox, the shared unusable password hash from bulk import, `audit_service._cell` for the CSV.

**Data:** US-57 adds `users.must_change_password`. US-58 adds the table `password_resets` (migration `0045_password_resets`) and the outbox kind `password_reset_bulk`.

**Audit:** `user.password_reset` per account (US-57); `users.password_reset_bulk` per run with scope, reason and counts (US-58).

**Limits:** 200 emails per scheduler tick (`CLAIM_LIMIT`), so a large college takes several minutes or more. The email provider's daily limit may be lower and must be checked.

## Non-goals
- Resetting several colleges in one action.
- Forced periodic password changes.
- Bulk reset for College Admins, or College Admins resetting staff.
- Changing Super Admin passwords or MFA.

## Questions (answered by building US-58 as the story says, owner request 2026-12-27)
1. "All users" is read as both: any one user (US-57) and everyone in one college (US-58). Yes, the bulk action is wanted.
2. Answered for US-57: the old password stops at once.
3. Students without an email are on a one-time CSV of links. It is sensitive: anyone holding it can take over those accounts, and the page says so before the download.
4. The protection window before an exam is 24 hours (`EXAM_WINDOW`).

## Handoff
- **US-57:** built.
- **US-58:** built.
