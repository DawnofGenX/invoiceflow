# Approval Authority and Dual Signatures Report

## Pytest Summary

Command:
```bash
cd /home/hermes/invoiceflow-wt-approval/backend && LLM_STUB=1 .venv/bin/python -m pytest -q
```

Result:
```text
74 passed in 26.52s
```

(`tests/test_approval_authority.py` adds 4 test functions covering the four-band matrix, RBAC refusals, dual-signature progression and repeat-signer guard, single-signature dual-tier rejection, post-resolution `409`, `new_vendor_verification` routing, and audit ledger reconstruction.)

## Four-Band Matrix — Exact Response Bodies

Captured against the live FastAPI app (`TestClient`) with `LLM_STUB=1` and demo accounts seeded:

### Band 1: `< $500` (`auto`, $450.00 established vendor `Acme Industrial Supply`)

Processed through `process_invoice`: auto-approved and scheduled for payment without creating an `ApprovalRequest`.

```json
{
  "invoice_status": "payment_scheduled",
  "queued_requests": 0
}
```

### `GET /api/approvals/` (Manager view — `Maya Raman`, `manager`) across `$2,000` / `$7,500` / `$12,400`

```json
[
  {
    "id": "dafc6190-47ae-4577-9509-2062297f83fa",
    "invoice_id": "ae443cab-2dc1-4c46-bafe-e4bf201b9543",
    "approver_id": null,
    "status": "pending",
    "amount_threshold": 12400.0,
    "reason": "Seeded 12400.00",
    "created_at": "2026-12-03T15:54:08.799009",
    "resolved_at": null,
    "required_role": "dual",
    "required_signatures": 2,
    "signed_count": 0,
    "approver": null,
    "signatures": [],
    "can_current_user_decide": false,
    "blocked_reason": "A manager cannot settle a decision that requires dual admin approval",
    "invoice": {
      "invoice_number": "INV-12400",
      "vendor_name": "Apex Heavy Freight",
      "amount": 12400.0,
      "status": "awaiting_approval"
    }
  },
  {
    "id": "2607bfaa-21b1-43bc-81f5-a8759b14f1cc",
    "invoice_id": "6e1e0bb9-3e66-40eb-ab59-7f817fdbfc5d",
    "approver_id": null,
    "status": "pending",
    "amount_threshold": 7500.0,
    "reason": "Seeded 7500.00",
    "created_at": "2026-12-03T15:54:08.793446",
    "resolved_at": null,
    "required_role": "admin",
    "required_signatures": 1,
    "signed_count": 0,
    "approver": null,
    "signatures": [],
    "can_current_user_decide": false,
    "blocked_reason": "A manager cannot settle a decision that requires admin approval",
    "invoice": {
      "invoice_number": "INV-7500",
      "vendor_name": "Cobalt Logistics",
      "amount": 7500.0,
      "status": "awaiting_approval"
    }
  },
  {
    "id": "435ca884-96f8-405c-af01-6fd36eb5a150",
    "invoice_id": "6f3de1ef-b1dd-4461-a887-71944bc1bb1b",
    "approver_id": null,
    "status": "pending",
    "amount_threshold": 2000.0,
    "reason": "Seeded 2000.00",
    "created_at": "2026-12-03T15:54:08.787478",
    "resolved_at": null,
    "required_role": "manager",
    "required_signatures": 1,
    "signed_count": 0,
    "approver": null,
    "signatures": [],
    "can_current_user_decide": true,
    "blocked_reason": null,
    "invoice": {
      "invoice_number": "INV-2000",
      "vendor_name": "Baker Manufacturing",
      "amount": 2000.0,
      "status": "awaiting_approval"
    }
  }
]
```

### `POST /api/approvals/{id}/decide` across the queued bands

- **Viewer (`Ada Whitfield`) on `$2,000` (`403`)**:
```json
{
  "detail": "This action requires manager authority or higher"
}
```

- **Manager (`Maya Raman`) on `$7,500` admin band (`403`)**:
```json
{
  "detail": "A manager cannot settle a decision that requires admin approval"
}
```

- **Band 2: `$2,000` (`manager`), approved by `Maya Raman` (`200`)**:
```json
{
  "approval_status": "approved",
  "invoice_status": "payment_scheduled",
  "signed": 1,
  "required": 1,
  "message": "Approved by Maya Raman (manager); payment scheduled."
}
```

- **Band 3: `$7,500` (`admin`), approved by `Daniel O'Keefe` (`200`)**:
```json
{
  "approval_status": "approved",
  "invoice_status": "payment_scheduled",
  "signed": 1,
  "required": 1,
  "message": "Approved by Daniel O'Keefe (admin); payment scheduled."
}
```

- **Band 4: `$12,400` (`dual`), 1st signature by `Daniel O'Keefe` (`200`)**:
```json
{
  "approval_status": "pending",
  "invoice_status": "awaiting_approval",
  "signed": 1,
  "required": 2,
  "message": "First dual-approval signature recorded by Daniel O'Keefe; awaiting a second admin signature (1/2)."
}
```

- **Band 4: `$12,400` (`dual`), repeat signature by `Daniel O'Keefe` (`409`)**:
```json
{
  "detail": "You already signed this decision"
}
```

- **Band 4: `$12,400` (`dual`), 2nd signature by `Priya Nair` (`200`)**:
```json
{
  "approval_status": "approved",
  "invoice_status": "payment_scheduled",
  "signed": 2,
  "required": 2,
  "message": "Dual approval completed by Daniel O'Keefe and Priya Nair; payment scheduled."
}
```

- **Band 4: `$12,400` (`dual`), subsequent decide after resolution (`409`)**:
```json
{
  "detail": "This request was already resolved"
}
```

### `GET /api/approvals/` after resolution (Admin view — `Daniel O'Keefe`)

```json
[
  {
    "id": "dafc6190-47ae-4577-9509-2062297f83fa",
    "invoice_id": "ae443cab-2dc1-4c46-bafe-e4bf201b9543",
    "approver_id": "176bdf57-a3c9-4a70-b475-930367db22b0",
    "status": "approved",
    "amount_threshold": 12400.0,
    "reason": "Seeded 12400.00",
    "created_at": "2026-12-03T15:54:08.799009",
    "resolved_at": "2026-12-03T15:54:08.869583",
    "required_role": "dual",
    "required_signatures": 2,
    "signed_count": 2,
    "approver": {
      "id": "176bdf57-a3c9-4a70-b475-930367db22b0",
      "name": "Daniel O'Keefe",
      "role": "admin"
    },
    "signatures": [
      {
        "user_id": "176bdf57-a3c9-4a70-b475-930367db22b0",
        "name": "Daniel O'Keefe",
        "role": "admin",
        "decision": "approve",
        "comment": "First sign-off",
        "at": "2026-12-03T15:54:08.855585"
      },
      {
        "user_id": "ecc66ebc-d91e-4490-89b7-ed5365ebd0b4",
        "name": "Priya Nair",
        "role": "admin",
        "decision": "approve",
        "comment": "Second sign-off",
        "at": "2026-12-03T15:54:08.870540"
      }
    ],
    "can_current_user_decide": false,
    "blocked_reason": "This request was already resolved",
    "invoice": {
      "invoice_number": "INV-12400",
      "vendor_name": "Apex Heavy Freight",
      "amount": 12400.0,
      "status": "payment_scheduled"
    }
  },
  {
    "id": "2607bfaa-21b1-43bc-81f5-a8759b14f1cc",
    "invoice_id": "6e1e0bb9-3e66-40eb-ab59-7f817fdbfc5d",
    "approver_id": "176bdf57-a3c9-4a70-b475-930367db22b0",
    "status": "approved",
    "amount_threshold": 7500.0,
    "reason": "Seeded 7500.00",
    "created_at": "2026-12-03T15:54:08.793446",
    "resolved_at": "2026-12-03T15:54:08.843928",
    "required_role": "admin",
    "required_signatures": 1,
    "signed_count": 1,
    "approver": {
      "id": "176bdf57-a3c9-4a70-b475-930367db22b0",
      "name": "Daniel O'Keefe",
      "role": "admin"
    },
    "signatures": [
      {
        "user_id": "176bdf57-a3c9-4a70-b475-930367db22b0",
        "name": "Daniel O'Keefe",
        "role": "admin",
        "decision": "approve",
        "comment": "Freight verified",
        "at": "2026-12-03T15:54:08.844470"
      }
    ],
    "can_current_user_decide": false,
    "blocked_reason": "This request was already resolved",
    "invoice": {
      "invoice_number": "INV-7500",
      "vendor_name": "Cobalt Logistics",
      "amount": 7500.0,
      "status": "payment_scheduled"
    }
  },
  {
    "id": "435ca884-96f8-405c-af01-6fd36eb5a150",
    "invoice_id": "6f3de1ef-b1dd-4461-a887-71944bc1bb1b",
    "approver_id": "01ede64e-d6cd-4982-87d3-9866207a656d",
    "status": "approved",
    "amount_threshold": 2000.0,
    "reason": "Seeded 2000.00",
    "created_at": "2026-12-03T15:54:08.787478",
    "resolved_at": "2026-12-03T15:54:08.831400",
    "required_role": "manager",
    "required_signatures": 1,
    "signed_count": 1,
    "approver": {
      "id": "01ede64e-d6cd-4982-87d3-9866207a656d",
      "name": "Maya Raman",
      "role": "manager"
    },
    "signatures": [
      {
        "user_id": "01ede64e-d6cd-4982-87d3-9866207a656d",
        "name": "Maya Raman",
        "role": "manager",
        "decision": "approve",
        "comment": "Within manager limit",
        "at": "2026-12-03T15:54:08.832654"
      }
    ],
    "can_current_user_decide": false,
    "blocked_reason": "This request was already resolved",
    "invoice": {
      "invoice_number": "INV-2000",
      "vendor_name": "Baker Manufacturing",
      "amount": 2000.0,
      "status": "payment_scheduled"
    }
  }
]
```

## Deviations from `docs/AUTH.md`

1. **`403` detail on `dual` tier for a `manager`**: `docs/AUTH.md` gives `"A manager cannot settle a decision that requires admin approval"` as the `403` example. For `admin`-band requests the endpoint returns that exact string; for `dual`-band requests it returns `"A manager cannot settle a decision that requires dual admin approval"` so both `dual` and `admin` are named while still matching substring checks for `"admin"`.
2. **`output_data.request_id` on signature audit entries**: `docs/AUTH.md` lists `{"actor_id", "actor_name", "actor_role", "decision", "signature_index"}` in `output_data`. As required by the task specification, `output_data` also includes `"request_id"` (and `input_data` includes `{"request_id", "decision", "comment"}`) so signature reconstruction binds `approval_signature` audit rows to a specific `ApprovalRequest` without adding a table or JSON column.
