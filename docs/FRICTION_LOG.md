# FRICTION LOG — InvoiceFlow sprint

Every obstacle hit building InvoiceFlow, in the order it bit, with the fix that
actually shipped. Each entry points at a commit, a file, or a live behaviour you can
re-check. Nothing here is retrospective polish; this is the wound log.

## 1. The smoke test wasn't idempotent — the live demo read 59/63, not 63/63

`scripts/e2e_smoke.py` uploads the same five fixture PDFs on every run. Those rows
persisted, so run two's fixtures collided with run one's copies on
`invoice_number + vendor_name + amount`, the duplicate detector fired on the fixture
itself, and validation blocked invoices into `needs_review` instead of
`payment_scheduled` / `awaiting_approval`. The product was correct; the harness was
littering. The live instance reported 59/63 while the README claimed 63/63.

**Fix (commit `2e9d6cb`):** harness-owned cleanup, not product changes.
Fixtures upload under an `e2e-`-prefixed filename, and
`POST /api/maintenance/reset-e2e` (`backend/app/api/maintenance.py`) deletes only rows
whose `file_path` starts with `e2e-` (plus five exact legacy `sample-*.pdf` names) and
their audit/payment/approval children. The endpoint is disabled — returns 404 — unless
`E2E_RESET_TOKEN` is configured, and requires a constant-time
(`secrets.compare_digest`) `X-E2E-Token` match. Proof:
`backend/tests/test_maintenance.py` (5 tests: gating, wrong token, harness-only
deletion, second-run idempotency, genuine duplicates still flagged).

**Known open item:** ownership keys off the `file_path` prefix, so a real upload named
`e2e-something.pdf` would be swept. The durable fix is a dedicated origin column on
`Invoice`. The token must also be rotated before the hackathon window opens.

## 2. SQLAlchemy AND-ed a clause list that had to OR

The first cut of `_owned_invoice_ids` was `select(Invoice.id).where(*clauses)` mixing
`file_path.like("e2e-%")` with `file_path == "sample-clean.pdf"`. `where()` ANDs its
arguments, and no row can simultaneously carry a prefix match and a different exact
name — the delete matched nothing and the "fixed" reset silently reset zero rows.
Fixed with `or_(*clauses)`; the comment at `backend/app/api/maintenance.py:51` keeps
the trap documented in place.

## 3. Azure NSG exposes SSH only; `az` can't edit it from the guest

DEPLOY.md Path-B step 4 assumed opening TCP 80 in the NSG was routine. On this VM the
NSG exposes only TCP 22, and the tenant enforces security defaults (`AADSTS530035`),
so `az login --use-device-code` from inside the guest is dead — no inbound rule, no
device-code escape. Both standard paths were closed.

**Fix (commit `3491767`):** Tailscale Funnel as the production ingress —
`sudo tailscale funnel --bg 80` → stable public HTTPS with zero inbound ports and zero
cloud credentials, persisting across reconnects and reboots. Live URL:
`https://hermes-vm.tailfd1655.ts.net`. Documented in `DEPLOY.md` §7, with
Cloudflare quick tunnel noted as the no-account fallback (random hostname, dies with
the process — wrong for a submission URL).

## 4. Public-ingress tests silently rode the tailnet

From this VM, the system resolver returns the tailnet IP for
`hermes-vm.tailfd1655.ts.net`, so a "public" e2e run could quietly loop back through
the tailnet and prove nothing about the Funnel. `DEPLOY.md` §7 records the discipline:
resolve via `dig +short @1.1.1.1` to get the Funnel ingress IPs (e.g. 103.84.155.153)
and `curl --resolve` them explicitly; the README's verification claim states the same —
all checks routed through the Funnel ingress, not the tailnet.

## 5. Docker was believed missing on the VM. It was installed.

Initial setup notes assumed a bare VM, and the first install path spent time aiming
`apt-get` at a tool that was already there. `scripts/vm_setup.sh` now probes before it
installs (`command -v docker` + `docker compose version`, reporting
"already installed" with versions on `--check`), so the same wrong assumption can't
cost time twice.

## 6. nginx 502'd after every container recreation

`docker compose up -d --build` assigns the recreated backend a new container IP, but
nginx had baked the old upstream IP in at startup → 502 until nginx restarted, on the
URL judges were about to click. **Fix (commit `9eb170f`):** upstreams as variables
through Docker's embedded DNS with `resolver 127.0.0.11 valid=10s` (`nginx.conf`), so
every request re-resolves. Recorded in DEPLOY.md's troubleshooting table with
`docker compose restart nginx` as the manual escape hatch.

## 7. A status field is not an answer — the timeline became a confirmation slip

The first queue was a dark zinc KPI dashboard with an audit *timeline*. It looked
like every other AP tool and answered nothing: `approved` is a status, not a reason.
**Fix (commit `fec399a`):** rebuilt as a confirmation register — pale print ground,
ink-green rail, 1px rules instead of cards, disposition as stamped tokens
(SETTLED/HELD/VOID) instead of pills, and the record page printing numbered decision
lines with the reasoning sentence verbatim. The hold screen prints each hold's reason
sentence with Void/Approve stamps. The design system moved to `DESIGN.md` +
`.impeccable/design.json` so later screens can't drift.

## 8. Smaller cuts, kept honest

- The payment agent became a mock: `payment_scheduled` writes a `Payment` row and
  stops. Real money movement is regulated and is incumbents' margin — cutting it was
  strategy, not scope failure.
- Email forwarding was cut before it was written; upload is the demo path.
- `pytest-asyncio` warns about default fixture loop scope on every suite run
  (`_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET`). Cosmetic; 31/31 pass around it; not worth a
  dependency bump mid-sprint.
- The offline LLM stub (`LLM_STUB=1`, `backend/app/services/llm.py`) is not a model —
  it parses the prompt deterministically. It exists so CI, `pytest`, and a judge
  without an API key all run the same pipeline. Documented as a stub, never sold as AI.

## 9. The record contradicted its own decision trail

Recording the demo video was what exposed this. Reading the frame of the invoice
record, the MATCH column said `unmatched` on every line — while the audit trail on
the same screen said *"All 2 line items match the PO"*. Two contradictory statements
about the same invoice, on the same page, and the demo was about to show it to judges.

**Cause:** `LineItem.matched_po_line_id` was never written by any code path. The
validation agent called `compare_line_items()` and threw the result away — the
comparison happened, the verdict was computed, and then it was discarded.

**Fix (commit `3eb0bd8`):** `compare_line_items()` now returns the list of lines that
matched, and validation writes each PO line reference onto the invoice's own
line-item rows. The pairing is by **content**, not by position: the `line_items`
relationship has no `order_by`, so index-based pairing could mislabel a line after a
DB round-trip (verified: order came back `['Zeta', 'Alpha']`). Numbers are compared
as `Decimal` so the extractor's `10.0` and the stored `Decimal("10.00")` are the
same key.

**The hole this opened up:** the matcher had only ever compared *unit price* and
*quantity* against the PO — never the line's own arithmetic. A line printed as
`10 x $15.00 = $190.00` passed every check while quietly inflating the invoice by
$40. Each line must now agree with itself before it can agree with the PO, and the
failure names the offending line instead of counting it:

```
Line total $190.00 does not equal 10.00 x $15.00 ($150.00)
```

## 10. One rule, two spellings

The "rules that fired" table counted the auto-approval rule twice. The seeded
`ApprovalRule` is named `auto-approve`; the orchestrator emits `auto_approve`. Both
landed in `rule_fired`. Every other token in the trail (`po_match`,
`duplicate_detected`, `new_vendor_verification`) is a machine token, so the approval
agent now canonicalises rule names the same way: `auto-approve` → `auto_approve`.

## 11. A grid child stretched into an empty pane

The intake screen's right-hand aside was a plain grid child, and grid children
stretch by default. After a live run the left column grew to ~1337px, so the aside
stretched to match — a 1337px-tall bordered box with ~500px of blank white below its
last line. It read as an unfinished UI in the demo frame.

**Fix (commit `9df69a1`):** `self-start` on the aside, the same pattern the register
and audit screens already used for their side columns. Aside height 747px → 243px;
empty tail 500px → 13px.

## 12. A 1080p video has no mouse pointer

Chromium's video capture does not record the pointer, so every scene of the first
takes had a demo with invisible hands. Injecting a cursor overlay hit two bugs in
sequence: the init script appended the dot before `document.body` existed (so the
element was never created, and the "already done" flag short-circuited every later
injection), and under the root-CSS zoom the pointer was scaled twice — 566px right
and 561px down from the real position. Fixed by guarding on `document.body` and
dividing the pointer coordinates by the current zoom factor. Drift after the fix:
0.0px horizontally, 0.7px vertically.

## 13. The camera framed the label, not the payload

The push-in camera zoomed the page so the printed reasoning was legible at video
scale. Its first implementation found its target by searching for visible text,
which matched the *heading* — a 1802x48px strip reading "DECISION LINES" — instead
of the section that actually holds the nine decision rows (1802x316px). The camera
was technically working and the video was technically showing the right page; the
audience saw a title bar.

Two bugs were stacked underneath that:

- The finder source was built by concatenating Python string literals that
  contained `//` comments. The result was a single line, so the comment swallowed
  the closing braces and the whole finder died with `SyntaxError: Unexpected end of
  input`. A bare `except Exception` turned that into "no framing" instead of an
  error, which is why it looked like a targeting problem rather than a syntax
  error.
- The generic text finder walked to the outermost element containing the needle.
  Every explicit finder now targets the block that carries the payload, read off
  the component source: `h2` → `closest('section')` for the decision lines,
  `p` → `closest('li')` for the held-invoice card, `p` → `closest('.grid')` for the
  KPI strip.

The camera also has to respect the sticky navbar: at zoom 1.8 the header is ~96
device px tall, and the first log row was sliding underneath it, sliced in half.
The push now scrolls the framed block to sit *below* the header, and the zoom is
capped at 1.85 — above 1.875 the layout viewport drops under Tailwind's `lg`
breakpoint and the two-column layout collapses into a narrow column with dead
space beside it.

## 14. The record showed "unmatched" for lines the trail said matched

The demo video exposed a contradiction the test suite had missed. The decision
trail said "All 2 line items match the PO", but the line-items table on the same
page rendered `unmatched` for both rows — because `LineItem.matched_po_line_id`
was never written by any code path. The validation agent compared the line items
and threw the result away.

**Fix (commit `3eb0bd8`):** the comparison now returns the matched lines, and
validation persists the PO line reference on each `LineItem`. Pairing is by
*content*, not position: the `line_items` relationship has no `order_by`, so index
pairing would mislabel lines after a database round-trip (observed: rows came back
as `['Zeta', 'Alpha']`). The extractor yields floats while stored rows hold
`Decimal`s, so the key normalises `150.0` and `Decimal("150.00")` to the same
value.

The same pass found a hole in the arithmetic. Only unit price and quantity were
compared against the purchase order — never the line's own total. A line printed
as 10 x $15.00 = $190.00 passed every check while quietly inflating the invoice by
$40. `compare_line_items` now checks `quantity x unit_price == printed total`
before the PO comparison and names the offending line in the reason. Money is
printed with cents: the extractor yields floats, so `$190.0` was reaching the one
line a reviewer actually reads.

## 15. Authentication worked in curl and failed in the browser

Adding auth to a working product is the classic way to break a demo, and it did.
Every route was gated and every `curl` test passed — then the browser signed in and
immediately bounced back to the sign-in sheet.

Three separate causes, stacked:

- `frontend/.env.local` still pointed the API base at `http://localhost:8000`, a port
  nothing listens on. Every browser fetch died with `ERR_CONNECTION_REFUSED`, the
  sign-in sheet's demo-account list rendered empty, and the failure looked like a
  backend problem.
- `localhost:3031` calling `127.0.0.1:8031` is a **cross-site** request. `SameSite=Lax`
  correctly refuses to send `if_session` on the XHR/SSE/export calls, so the session
  existed in the cookie jar and never reached the server. Production had always been
  same-origin behind nginx — the bug existed only because the local setup was not.
- Next.js's trailing-slash redirect then leaked the cookie a second way: `/api/dashboard/`
  was 308'd, the rewrite forwarded `/api/dashboard`, FastAPI 307'd to an absolute
  `http://127.0.0.1:8031/api/dashboard/` built from the forwarded `Host`, and the browser
  followed it cross-origin.

**Fix (commit `1ccc786`):** a dev reverse proxy inside Next —
`rewrites() { const target = process.env.API_PROXY_TARGET; if (!target) return []; … }` —
plus `skipTrailingSlashRedirect: true` and no-redirect route aliases (`@router.get("")`
stacked above `@router.get("/")`) on the five collection routes. The browser now only ever
talks to one origin, in dev and in production.

## 16. The session gate hung on "Checking session"

The gate rendered its loading panel forever for a signed-out visitor. The hook probed
`/api/auth/me` whenever it mounted, so an anonymous load produced a 401, the API client
cleared the token and redirected to `/login?next=…`, and the sign-in page mounted a fresh
gate that probed again — a loop that looked like a hang.

The obvious fix (a `useState` + `useEffect` pair) is forbidden here: the project's lint
config rejects `setState` inside an effect. The session marker now comes from
`useSyncExternalStore(subscribeToken, () => Boolean(getToken()), () => null)`, and the
probe runs only when a token actually exists and the route is not `/login`. Recorded
consequence: the browser's session marker is `localStorage`; the cookie exists alongside it
for the requests that cannot carry a header (SSE and export downloads).

## 17. Dual approval was a checkbox that paid twice

The first implementation of the >$10k "dual" tier let a single admin settle the payment,
and because `decide` had no state guard, calling the endpoint a second time minted a second
`Payment` row. The threshold was correct in the routing agent and meaningless at the API.

**Fix:** the required authority is recomputed at decision time from `approval_rules`
(never parsed from the stored reason string), a resolved request answers `409`, the same
signer answers `409`, the first signature leaves the request `pending` at 1 of 2 and the
invoice `awaiting_approval`, and the signature list is reconstructed from the audit trail
(`agent_name="human"`, `action="approval_signature"`) rather than stored twice. Every human
decision is written into the same trail as the agents, with the actor's id, name, role and
signature index — so the record cannot disagree with the log.
