# ADR-0003: One login page and college identification

## Status
Proposed (2026-12-18). Stories US-47 to US-49.

## Context
There are two entry points today:
- `/admin`: email and password, for staff.
- `/student`: institution code, register number and password.

Roll numbers are unique only within a college, so a roll-number login must know
the college. The frontend also assumes one college per user
(`me.institution_ids[0]`, used in 12 places).

## Decision
- One page, `/login`, with a single "Email or roll number" field and a
  password. Input containing `@` is treated as an email; anything else is a
  roll number and needs a college.
- The college comes from, in order:
  1. the `?college=CODE` link;
  2. the last college used on this device (localStorage: code only, no personal data);
  3. "Find your college", a public search over active colleges by name or
     city, returning name, city and logo only, rate-limited.
- After login, the user's roles decide where they land.
  - **Choosing the college:** a user in several colleges picks one, and the
    choice is stored server-side as their last-used college.
  - **Keeping it per request:** the chosen college travels with each request
    as the existing institution ID in the URL path.
  - **Tenant check:** tenant scope is still enforced server-side.
- `/admin` and `/student` redirect to `/login` with a return URL.
- Error messages stay identical for unknown user and wrong password.
  Rate limiting (US-07) is unchanged.

## Alternatives considered
- **Subdomain per college** (`abc.masterminds…`): the nicest experience, but it
  needs wildcard DNS, a certificate per environment, and cookie scoping
  changes on Cloudflare. Revisit when there are many colleges.
- **Globally unique login IDs** (for example `ABC-23CS001`): no college
  lookup, but students don't know that ID; it is extra friction.
- **Keep two portals:** no change, and the confusion the users reported stays.

## Consequences
- Positive:
  - One place to sign in.
  - The college logo shows on a college's link.
  - Ready for Google/Microsoft sign-in (US-53, now ADR-0009).
- Negative:
  - The "Find your college" search reveals which colleges use MasterMinds.
    This is acceptable: it is public information on registration anyway.
- All 12 uses of `institution_ids[0]` move to a shared "current college" context.
