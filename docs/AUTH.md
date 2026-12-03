# Authentication and approval authority

Status: contract for the auth workstream. Anything not written here is a worker's
choice; anything written here is frozen once committed, because the frontend, the
smoke test, the accuracy harness and the demo recorder all depend on it.

## Why the design looks like this

The brief asks the project to close two review findings: no authentication anywhere,
and approval actions that anyone can perform. A financial product that accepts an
anonymous approval is the hole. At the same time this is a hackathon demo with a
public URL and a judge with thirty seconds, so the login must cost one click, not a
signup form.

Constraints that shaped the choice:

- `backend/requirements.txt` has no passlib, no bcrypt, no jose. Adding a dependency
  late in the sprint is avoidable risk, so hashing and tokens use the standard library
  (`hashlib.pbkdf2_hmac`, `hmac`, `secrets`).
- `users` already exists as a model and as a table (`backend/app/models/user.py`,
  with `role` and `password_hash`), and `approval_requests.approver_id` is already a
  foreign key to it. Nothing in the schema has to change; nothing ever wrote to them.
- Production is same-origin behind nginx (`nginx.conf` proxies `/api` to the backend,
  `frontend/Dockerfile` sets `NEXT_PUBLIC_API_URL=""`), so an httpOnly cookie works
  there. Development is cross-origin (`localhost:3031` -> `127.0.0.1:8031`), so the
  same endpoints also accept `Authorization: Bearer <token>`. The token is returned by
  `POST /api/auth/login` precisely so scripts never have to parse `Set-Cookie`.

## Roles and authority

`users.role` is one of `viewer`, `manager`, `admin`.

| role    | level | read | upload | decide < $5,000 | decide < $10,000 | sign a >= $10,000 decision | seed / maintenance |
|---------|-------|------|--------|-----------------|------------------|----------------------------|--------------------|
| viewer  | 0     | yes  | no     | no              | no               | no                         | no                 |
| manager | 1     | yes  | yes    | yes             | no               | no                         | no                 |
| admin   | 2     | yes  | yes    | yes             | yes              | yes (one of two)           | yes                |

Amounts are read from the invoice, and the required role is recomputed at decision
time from `approval_rules` (the same walk the approval agent performs in
`backend/app/agents/approval.py`), not taken from the stored `reason` string. A new
vendor always requires `manager`, matching the agent's own rule.

Dual approval means **two distinct authenticated admins**. One admin signing a
$12,400 invoice leaves the request `pending` with one signature recorded; a second,
different admin completes it. A third decision attempt is a `409`.

## Endpoints

All endpoints under `/api` require a session except `GET /api/health` and the three
below. Anything else returns `401 {"detail": "Not authenticated"}` without a valid
session, and `403 {"detail": "..."}` when the session is valid but the role is short.

### POST /api/auth/login

```json
{"email": "maya.raman@invoiceflow.demo", "password": "..."}
```

`200`:

```json
{
  "user": {"id": "…", "email": "…", "name": "Maya Raman", "role": "manager"},
  "authority": {"level": 1, "role": "manager", "max_single_approval": 4999.99,
                "can_sign_dual": false, "can_upload": true, "can_administer": false},
  "token": "…",
  "expires_at": "2026-12-04T09:00:00Z"
}
```

`401 {"detail": "Invalid email or password"}` for a bad pair, and for a user whose
`password_hash` is null (the account exists but was never provisioned). Sets
`if_session` (httpOnly) unless the client asks otherwise; the token in the body is the
same value, for `Authorization: Bearer`.

### POST /api/auth/logout

`204`, clears `if_session`. The token is stateless, so logout is client-side
invalidation plus cookie removal — see Threats.

### GET /api/auth/me

Same body as the login `user` + `authority`. `401` when unauthenticated.

### GET /api/auth/demo-users

Available only when `demo_users_enabled` is true (default true). Returns the seeded
accounts with their passwords, which is the whole point: the sign-in screen renders
them as one-click buttons and the Devpost page prints them. A production deployment
sets `DEMO_USERS_ENABLED=false` and this returns `404`.

## Session token

`v1.<base64url(payload)>.<base64url(hmac_sha256(payload, secret_key))>` where the
payload is `{"uid", "role", "exp", "jti"}` as compact JSON. Verified with
`hmac.compare_digest`. Expiry 12 hours, enforced on both sides of the signature check.

`secret_key` already exists in `backend/app/config.py` and defaults to `change-me`. The
backend refuses to start when `settings.production` is true and the key is still the
default, or shorter than 32 characters.

## Password storage

`pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>`, 16-byte salt from `secrets`,
600,000 iterations (OWASP 2023 guidance for PBKDF2-HMAC-SHA256), constant-time compare.
A stored hash that cannot be parsed verifies as false rather than raising.

## Demo accounts

Seeded idempotently at startup when the `users` table is empty and
`demo_users_enabled` is true. Password comes from `INVOICEFLOW_DEMO_PASSWORD`
(default `invoiceflow-demo-2026`), so the live URL can rotate it from the compose env
without a rebuild.

| email                          | name           | role    |
|--------------------------------|----------------|---------|
| maya.raman@invoiceflow.demo    | Maya Raman     | manager |
| daniel.okeefe@invoiceflow.demo | Daniel O'Keefe | admin   |
| priya.nair@invoiceflow.demo    | Priya Nair     | admin   |
| auditor@invoiceflow.demo       | Ada Whitfield  | viewer  |

Two admins on purpose: the dual tier cannot be demonstrated with one.

## GET /api/approvals/ — additive fields

Existing keys (`id`, `invoice_id`, `approver_id`, `status`, `amount_threshold`,
`reason`, `created_at`, `resolved_at`) keep their shape, because `scripts/e2e_smoke.py`
asserts on them. New keys:

```json
{
  "required_role": "dual",
  "required_signatures": 2,
  "signed_count": 1,
  "approver": {"id": "…", "name": "Daniel O'Keefe", "role": "admin"},
  "signatures": [{"user_id": "…", "name": "Daniel O'Keefe", "role": "admin",
                  "decision": "approve", "comment": "PO matches", "at": "…"}],
  "can_current_user_decide": true,
  "blocked_reason": null,
  "invoice": {"invoice_number": "INV-2024-030", "vendor_name": "Cobalt Logistics",
              "amount": 8750.00, "status": "awaiting_approval"}
}
```

`can_current_user_decide` and `blocked_reason` are computed for the calling session, so
the UI can disable a button with a truthful reason instead of letting the click 403.

## POST /api/approvals/{id}/decide

Body unchanged: `{"decision": "approve" | "reject", "comment": "…"}`. Response:

```json
{"approval_status": "approved", "invoice_status": "payment_scheduled",
 "signed": 2, "required": 2, "message": "…"}
```

An intermediate dual signature returns `approval_status: "pending"`, `signed: 1`,
`required: 2`, invoice status unchanged (`awaiting_approval`).

Errors: `404` unknown request, `409` when the request is not `pending` or the invoice is
no longer `awaiting_approval` ("This request was already resolved"), `403` insufficient
authority ("A manager cannot settle a decision that requires admin approval"),
`409` "You already signed this decision" for a repeat signer.

## Audit trail

Human decisions are recorded with `agent_name = "human"` and `rule_fired` one of
`human_approval`, `human_rejection`, `dual_signature_partial`, `dual_approval`. The
actor is in `output_data` as `{"actor_id", "actor_name", "actor_role", "decision",
"signature_index"}` and in the reasoning sentence, e.g.

    Maya Raman (manager) approved the invoice: PO matches the three line items

Frontend label maps and the audit page's agent filter gain `human`.

## Configuration added to backend/app/config.py

| key                   | default       | meaning                                              |
|-----------------------|---------------|------------------------------------------------------|
| `production`          | `false`       | turns on the secret-key startup refusal              |
| `cookie_secure`       | `false`       | set true on the VM (HTTPS behind the funnel)         |
| `cookie_samesite`     | `lax`         | set `none` in cross-origin dev, requires secure=true |
| `session_hours`       | `12`          | token lifetime                                       |
| `demo_users_enabled`  | `true`        | seed demo accounts, expose `/api/auth/demo-users`    |
| `demo_password`       | `invoiceflow-demo-2026` | seed password, env `INVOICEFLOW_DEMO_PASSWORD` |

## Scripts that must authenticate

`scripts/e2e_smoke.py`, `scripts/accuracy_run.py` and `scripts/record_demo.py` each
gain a login at start-up: `POST /api/auth/login` with the demo manager (or admin, where
the scenario needs a decision), then send `Authorization: Bearer`. Scene definitions
and scene keys in `record_demo.py` do not change; a sign-in beat is added as a new scene
because the login is now part of the product story.

## Threats this does not solve

- **No server-side revocation.** A stolen token is valid until `exp`. A `sessions` table
  would fix it and is deliberately out of scope for the freeze; it is documented here so
  the README does not overclaim.
- **CSRF.** Mutations are JSON-only and production cookies are `SameSite=Lax`; the
  cross-origin development mode uses `SameSite=None` and is therefore CSRF-permissive.
  Dev only.
- **Token in browser storage.** The frontend keeps the token in `localStorage` so dev
  and production behave identically; production also carries the httpOnly cookie. There
  are no HTML-injection sinks in the app (`dangerouslySetInnerHTML` appears nowhere),
  but an XSS bug would expose the token.
- **No rate limiting** on `/api/auth/login` beyond nginx defaults.
- **Demo passwords are published.** By design; `DEMO_USERS_ENABLED=false` removes both
  the seeding and the disclosure endpoint.
