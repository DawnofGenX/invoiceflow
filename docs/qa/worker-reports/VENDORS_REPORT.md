# Vendor Profiles (A6) Verification Report

## Changes Made

- `backend/app/api/vendors.py:20-230`
  - Added `_summarize_vendor` (`backend/app/api/vendors.py:34-101`) to derive per-vendor metrics from `invoices` and `audit_logs` without adding tables or changing the schema.
  - Preserved all existing list keys (`vendor_name`, `invoice_count`, `settled_count`, `total_amount`, `avg_confidence`, `last_seen`, `has_history`) and extended each row in `GET /api/vendors` / `GET /api/vendors/` (`backend/app/api/vendors.py:105-146`) with `settled_amount`, `held_count` (`needs_review` + `awaiting_approval`), `rejected_count`, `avg_amount`, `first_seen`, `status` (`"established"` when `settled_count >= 1` else `"new"`), and `last_decision` (`{rule, decided_at}` from the newest audit row, nullable).
  - Added `GET /api/vendors/{vendor_name}` and `GET /api/vendors/{vendor_name}/` (`backend/app/api/vendors.py:149-230`), protected with `require_level(0)`, returning the profile fields plus `invoices` (newest first with `primary_rule` = last non-null `rule_fired`), `rule_counts`, `verification` (`{required, reason}`), and `totals` (`{invoice_count, total_amount, settled_amount, held_amount}`), and raising 404 `{"detail": "No invoices recorded for this vendor"}` when no invoices exist.
- `backend/tests/test_vendors.py:1-253`
  - Added 5 ORM-seeded API tests covering: established vendor profile + list fields (`test_vendor_established_profile_and_list_fields`), new vendor requiring verification (`test_vendor_new_requires_verification`), `settled_amount` excluding `needs_review` / `awaiting_approval` / `rejected` (`test_vendor_settled_amount_excludes_non_settled_statuses`), 404 on unknown vendor (`test_vendor_unknown_returns_404`), and 401 without session (`test_vendor_endpoints_require_auth`).
- `frontend/lib/api.ts:152-206,305-307`
  - Extended `VendorRow` with the derived fields, added `VendorLastDecision`, `VendorInvoiceItem`, `VendorRuleCount`, `VendorVerification`, `VendorTotals`, and `VendorDetail` types, and added `api.getVendor(name)` using `request<VendorDetail>()`.
- `frontend/components/InvoiceDetail.tsx:449-463`
  - Linked the dossier `Vendor` row to `/vendors?name=${encodeURIComponent(invoice.vendor_name)}` when `invoice.vendor_name` is present.
- `frontend/app/vendors/page.tsx:1-736`
  - Built the `/vendors` supplier register page inside `<Suspense>` (`useSearchParams` reads `?name=` to preselect), with summary counts (`Vendors`, `Established`, `New`), search input, responsive list/table rows, derived profile panel (`verification` notice when required, `totals`, newest-first invoice links to `/invoices/<id>`, and plain `rule_counts` with count + share), using only existing security-print tokens and components.

## Deliberately Not Done

- `frontend/components/Navbar.tsx`: A `"Vendors"` link was **not** added to `Navbar.tsx`. Browser verification at `390x844` with `"Vendors"` present produced horizontal overflow (`document.documentElement.scrollWidth = 417 > clientWidth = 390`, `navScrollWidth = 361 > navClientWidth = 318`) and clipped the `"Transparency"` nav item (`right = 417`), and also overflowed `<nav>` at `834x1100` (`navScrollWidth = 393 > navClientWidth = 342`). Per the task constraint, `Navbar.tsx` was left untouched; the `/vendors` page ships via direct route and the dossier vendor link.

## Verification Output

### 1. Backend Pytest (`cd backend && LLM_STUB=1 .venv/bin/python -m pytest -q`)

```text
/home/hermes/invoiceflow-wt-vendors/backend/.venv/lib/python3.12/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
........................................................................ [ 79%]
...................                                                      [100%]
91 passed in 34.64s
```

### 2. Frontend Typecheck & Lint (`cd frontend && npx tsc --noEmit && npm run lint`)

```text
> frontend@0.1.0 lint
> eslint
```
Exit code `0` (clean for both `tsc --noEmit` and `eslint`).

### 3. Live Probe (`127.0.0.1:8096`)

Seeded via `POST /api/seed/` (admin token `daniel.okeefe@invoiceflow.demo`), uploaded `sample-clean.pdf`, `sample-new-vendor.pdf`, and `sample-high-value.pdf` as manager (`maya.raman@invoiceflow.demo`).

`GET /api/vendors/` -> `200`:
```json
[
  {
    "vendor_name": "Cobalt Logistics",
    "invoice_count": 2,
    "settled_count": 1,
    "total_amount": 15750.0,
    "settled_amount": 7000.0,
    "held_count": 1,
    "rejected_count": 0,
    "avg_amount": 7875.0,
    "avg_confidence": 0.94,
    "first_seen": "2026-12-03T16:25:01.905396",
    "last_seen": "2026-12-03T16:25:02.103193",
    "has_history": true,
    "status": "established",
    "last_decision": {
      "rule": "admin",
      "decided_at": "2026-12-03T16:25:02.483903"
    }
  },
  {
    "vendor_name": "Baker Manufacturing",
    "invoice_count": 1,
    "settled_count": 1,
    "total_amount": 980.0,
    "settled_amount": 980.0,
    "held_count": 0,
    "rejected_count": 0,
    "avg_amount": 980.0,
    "avg_confidence": null,
    "first_seen": "2026-12-03T16:25:01.905392",
    "last_seen": "2026-12-03T16:25:01.905392",
    "has_history": true,
    "status": "established",
    "last_decision": null
  },
  {
    "vendor_name": "Acme Industrial Supply",
    "invoice_count": 2,
    "settled_count": 2,
    "total_amount": 850.0,
    "settled_amount": 850.0,
    "held_count": 0,
    "rejected_count": 0,
    "avg_amount": 425.0,
    "avg_confidence": 0.94,
    "first_seen": "2026-12-03T16:25:01.905384",
    "last_seen": "2026-12-03T16:25:02.071393",
    "has_history": true,
    "status": "established",
    "last_decision": {
      "rule": "auto_approve",
      "decided_at": "2026-12-03T16:25:02.437186"
    }
  },
  {
    "vendor_name": "Nova Robotics LLC",
    "invoice_count": 1,
    "settled_count": 0,
    "total_amount": 200.0,
    "settled_amount": 0.0,
    "held_count": 1,
    "rejected_count": 0,
    "avg_amount": 200.0,
    "avg_confidence": 0.94,
    "first_seen": "2026-12-03T16:25:02.087555",
    "last_seen": "2026-12-03T16:25:02.087555",
    "has_history": false,
    "status": "new",
    "last_decision": {
      "rule": "new_vendor_verification",
      "decided_at": "2026-12-03T16:25:02.404405"
    }
  }
]
```

`GET /api/vendors/Acme%20Industrial%20Supply` -> `200`:
```json
{
  "vendor_name": "Acme Industrial Supply",
  "invoice_count": 2,
  "settled_count": 2,
  "total_amount": 850.0,
  "settled_amount": 850.0,
  "held_count": 0,
  "rejected_count": 0,
  "avg_amount": 425.0,
  "avg_confidence": 0.94,
  "first_seen": "2026-12-03T16:25:01.905384",
  "last_seen": "2026-12-03T16:25:02.071393",
  "has_history": true,
  "status": "established",
  "last_decision": {
    "rule": "auto_approve",
    "decided_at": "2026-12-03T16:25:02.437186"
  },
  "invoices": [
    {
      "id": "55b0a5c1-1601-4cb6-bfb8-1f104b2844a3",
      "invoice_number": "INV-2024-001",
      "amount": 450.0,
      "status": "payment_scheduled",
      "confidence": 0.94,
      "created_at": "2026-12-03T16:25:02.071393",
      "primary_rule": "auto_approve"
    },
    {
      "id": "94c20640-b214-456a-9f9c-2f34bbabd434",
      "invoice_number": "INV-2024-900",
      "amount": 400.0,
      "status": "paid",
      "confidence": null,
      "created_at": "2026-12-03T16:25:01.905384",
      "primary_rule": null
    }
  ],
  "rule_counts": [
    {
      "rule": "auto_approve",
      "count": 2
    },
    {
      "rule": "line_items_match",
      "count": 1
    },
    {
      "rule": "po_match",
      "count": 1
    }
  ],
  "verification": {
    "required": false,
    "reason": "Vendor has 2 settled invoices on record; prior payment history is established."
  },
  "totals": {
    "invoice_count": 2,
    "total_amount": 850.0,
    "settled_amount": 850.0,
    "held_amount": 0.0
  }
}
```

`GET /api/vendors/Nova%20Robotics%20LLC` -> `200`:
```json
{
  "vendor_name": "Nova Robotics LLC",
  "invoice_count": 1,
  "settled_count": 0,
  "total_amount": 200.0,
  "settled_amount": 0.0,
  "held_count": 1,
  "rejected_count": 0,
  "avg_amount": 200.0,
  "avg_confidence": 0.94,
  "first_seen": "2026-12-03T16:25:02.087555",
  "last_seen": "2026-12-03T16:25:02.087555",
  "has_history": false,
  "status": "new",
  "last_decision": {
    "rule": "new_vendor_verification",
    "decided_at": "2026-12-03T16:25:02.404405"
  },
  "invoices": [
    {
      "id": "3d3fb740-727d-4bcf-a6e0-66e036b06d73",
      "invoice_number": "INV-2024-101",
      "amount": 200.0,
      "status": "awaiting_approval",
      "confidence": 0.94,
      "created_at": "2026-12-03T16:25:02.087555",
      "primary_rule": "new_vendor_verification"
    }
  ],
  "rule_counts": [
    {
      "rule": "new_vendor_verification",
      "count": 2
    },
    {
      "rule": "new_vendor",
      "count": 1
    }
  ],
  "verification": {
    "required": true,
    "reason": "No settled invoices on record for this vendor; manual verification is required before payment."
  },
  "totals": {
    "invoice_count": 1,
    "total_amount": 200.0,
    "settled_amount": 0.0,
    "held_amount": 200.0
  }
}
```

### 4. Browser Verification & Screenshots (`/usr/bin/python3` + Playwright)

- Signed in via `/login` demo-actor button (`Maya Raman`), opened `/vendors`, clicked `Nova Robotics LLC` at `1440x900` and `Acme Industrial Supply` at `390x844`, and verified navigating from `/invoices/<id>` vendor link to `/vendors?name=Acme%20Industrial%20Supply`.
- Layout metrics:
  - `1440x900`: `scrollWidth=1440 === clientWidth=1440`, `navOverflow=false`, `overlaps=[]`, `clipped=[]`
  - `834x1100`: `scrollWidth=834 === clientWidth=834`, `navOverflow=false`, `overlaps=[]`, `clipped=[]`
  - `390x844`: `scrollWidth=390 === clientWidth=390`, `navOverflow=false`, `overlaps=[]`, `clipped=[]`
- Screenshots:
  - `/home/hermes/.hermes/cache/scratch/vendors/vendors-1440.png`
  - `/home/hermes/.hermes/cache/scratch/vendors/vendors-390.png`
