# ADR-0009: Sign-in with the college's Google or Microsoft account

## Status
Withdrawn (2027-01-01): the owner does not want it. It was accepted and built on
2026-12-31 (US-53) and removed before anybody used it; migration
`0058_remove_sso` drops its tables. The text below is kept as the record.

## Context
Many colleges give every student and employee a Google Workspace or Microsoft
365 account. The sign-in must lead to the existing MasterMinds account, never
create one, never open an account of another college, and must not weaken the
authenticator code of a Super Admin.

An email address alone proves little. A private Google account can carry a
college address, and any Microsoft directory can write any address into the
`email` claim of its tokens.

## Decision
- OpenID Connect, authorization code flow with PKCE, state and nonce, done by
  the server. The addresses of both companies are fixed in `app/sso.py`; a
  college cannot enter one. One registration of the platform with each company.
- **What a college turns on:** its domains (up to 5 per company, public mail
  domains refused) and for Microsoft also its directory (tenant) ID.
- **What is accepted:** Google only when the signed answer names the Workspace
  domain (`hd`) and a verified email. Microsoft only from the college's own
  tenant, by `preferred_username`; the `email` claim is never read, and guests
  of the tenant (`idp` names another directory) are refused.
- **Whose account:** the one with that email, if the person is an active member
  of a college that turned this on for the domain, or a Super Admin or reviewer.
- **The first sign-in connects** the company's own id of the person (`sub`,
  `oid`) with the account (`external_identities`). An address given to
  somebody else later does not open the old account. A password reset by an
  administrator removes the connection.
- A Super Admin gets a ticket for five minutes and must still give the
  authenticator or a recovery code. A person who must choose a new password
  does that first.
- State between leaving and coming back is a signed ticket held by the browser
  tab, so the server stores nothing and any instance can finish the sign-in.

## Alternatives considered
- **A sign-in service such as Auth0:** less code, but a monthly price per user
  and one more company that sees every student.
- **SAML:** some universities use it, but it is harder to run safely. Both
  companies offer OpenID Connect. Revisit when a college asks for it.
- **Matching by email only:** simpler, and unsafe for the reasons above.
- **Creating accounts at first sign-in:** refused by the story: roll number,
  batch and section would be missing.

## Consequences
- The owner registers the platform once with each company and keeps two
  secrets on the server.
- The Android and iOS app keeps its own sign-in for now. It would need the
  phone's browser and a return link, and Apple's rules ask for a further option
  next to these companies.
- Ending an account at Google or Microsoft does not end a running MasterMinds
  session (at most 7 days without use); disabling the account here does.
