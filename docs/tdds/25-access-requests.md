# 25 — Landing page and Request access

Status: Implemented
Updated: 2026-11-28

## Purpose and scope

Accanto is moving from one owner to a closed beta. A signed-out visitor used to
see only a "Sign in" card. Now they see a short landing page that says what
Accanto does (an agent that does the budgeting busywork while the person approves
every change) and asks for their email to Request access. Agreed with the owner
on 2026-11-28 (headline "Budgeting, done for you. Decided by you." and the "Ask
it anything" section).

Excluded: invitations, approving requests in the app and emailing anyone. Those
come with the database allowlist (onboarding audit fix 11). Admission is still
`OIDC_ALLOWED_EMAILS`; a request admits no one.

## Workflows and domain rules

| Rule (domain name) | Authoritative source | Commands affected | Enforcement | Verification |
| --- | --- | --- | --- | --- |
| An Access request is an email only, stored once, lowercased | [CONTEXT.md](../../CONTEXT.md), Access request | request | DTO normalizes; unique column; `ON CONFLICT DO NOTHING` | Integration: `Visitor-x@Example.TEST` then `visitor-x@example.test` stores one row |
| The answer is the same for new, repeated and trapped requests, so the form reveals nothing about who uses Accanto | Constitution §6 | request | Router always returns `202 {"requested": true}` | Integration |
| A filled hidden `website` field is answered but not stored | Owner decision | request | Router | Integration |
| At most `ACCESS_REQUESTS_PER_HOUR` (default 100) new rows an hour, across everyone; past it, `429 too_many_requests` | Owner decision | request | Service counts the last hour before inserting | Integration |
| The email never reaches logs, spans or error messages | Constitution §6 | request | No span attribute or log field; fixed rejection text | `test_trace_privacy.py` canary |

## Implementation and data

- Migration `7d050` (after `7c049`): `access_request` (`id`, `uuid`, `email`
  unique, `created_at`).
- API: `POST /api/access-requests`, the one write that needs no sign-in
  ([docs/api.md](../api.md#request-access)).
- Operator: `python -m accanto.access_requests` prints the requests, oldest
  first, as JSON lines ([box operations](../technical/box-operations.md#adding-a-new-person)).
- UI: the signed-out screen in `routes/__root.tsx` renders `features/landing`.
  A person refused after Auth0 sees the same page with "Not in the beta yet".
- Agent tool catalog and MCP: left out. Requests come from people who cannot
  sign in, belong to no Entity, and agents act inside one Entity.

## Atomicity, concurrency, and retries

One insert per request; retries and duplicates are absorbed by the unique
email. The hourly count is read before the insert without a lock, so a burst of
concurrent requests can pass the cap by the number in flight. That bound is
acceptable for a spam brake.

## Verification

`tests/integration/test_access_requests.py` (real Postgres), the trace privacy
canary, frontend unit tests for the landing page and the e2e sign-in journey.
Every email is an invented `example.test` address.

## Alternatives and tradeoffs

- Per-IP rate limits: the Box sits behind a proxy and the app trusts no
  forwarded address today, so a global cap is the honest bound.
- Request access only after an Auth0 sign-in, using its verified email: no spam,
  but a visitor would need an Auth0 login before asking. The owner chose a plain
  email field.

## Delivery and compatibility

Additive. Reapply the runtime grants for `accanto_app` after upgrading: the new
table has an identity sequence.
