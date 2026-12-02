---
version: 1
slug: "frontend-app-page-tsx"
primary_target: "frontend/app/page.tsx"
related_targets: ["frontend/app/audit/page.tsx","frontend/app/upload/page.tsx","frontend/app/approvals/page.tsx"]
---

# Surface: InvoiceFlow queue dashboard (/)

## Scope and mode

Operate. The clerk's working screen: the invoice queue, the selected invoice's confirmation slip, and
the routes that support it (upload, approvals, transparency report). Desktop web, daylight office, all-day use.

## Audience and job

An AP clerk working a queue. Job: decide, per invoice, whether the automation got it right, and move on.
Success: fewer re-reads, no invoice stranded, every outcome defensible afterwards.

## Chosen direction

Security-Print Document Control — the queue is a book of encoded instruments and every decision prints its own
engraved seal (guilloche, derived from rule + confidence + identity), so a copied or edited outcome cannot pass.
Memorable moment: a 96px seal engraves beside the invoice number and the same seal code appears in its encoded line.
Contract: `docs/DIRECTION.md` (tokens, primitives, IA, refusals).

## Direction contract

THESIS: The queue is a book of encoded instruments; every decision prints its own engraved seal and that seal is the
audit evidence. Refused: the KPI-card dashboard, and any payment-execution affordance.

OWN-WORLD: Safety-paper ground #E8EFE6 under premium check-stock panels #FBFBF6; magnetic ink #14110F; structural
green #1D4D43 (shell rail, primary action, seal); settled #2C6A57, hold #96161C, caution #B4762A as state colours only.
Libre Caslon Display at 20px and above for titles and headline numbers; Inter Tight for all UI; DM Mono with tabular
figures for amounts, references, encoded fields, confidences and seal codes. 1px rules, radius 2px, no shadows, no
texture behind text. A state is a stamped token (AUTO / REVIEW / APPROVAL / SCHEDULED / PAID / REJECT / ERROR).

STORY: The clerk reads the register (reference, vendor, amount, PO, fired rule, confidence, disposition, age), selects
a row, and sees the instrument's sealed sheet: encoded header, decision lines in fixed order — intake, extraction, five
validation rules, route — each with the rule that fired and the sentence explaining it. The transparency report reuses
the same seals and rule rows as aggregate evidence.

FIRST VIEWPORT: 56px structural-green rail: seal + wordmark, nav (Queue / Upload / Approvals / Transparency), live queue
and hold counts. Under it a 40px encoded pipeline strip. Page title in Caslon over a mono eyebrow. Then the register
table on paper stock (left, fluid) and the selected invoice sheet as a sticky 420px paper column with a 96px seal.

FORM: 4 of my grounded list (audit workpapers → proof-machine tape → plugboard panel → security-print check stock →
revenue stamp → microfiche → columnar ledger), ordered by audience resonance. Code-led.
seed: seed:2a6916b47603eee4
RAISES: rule trace stays on the register surface (Crouwel); a changed row holds its place and is lit in place
(split-flap); coded fields decode on selection (Saville); amounts render at one fixed scale on a shared baseline
(botanical folio).


FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict,
DESIGN.md, and every shipping raster carrying its provenance.

## Unresolved

Dark rail vs light rail for nav (build decides by render); whether the confirmation panel is a fixed
right column or a bottom drawer at <1280px.
