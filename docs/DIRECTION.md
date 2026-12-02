# InvoiceFlow direction — Security-Print Document Control

Status: LOCKED 2026-12-02. Assigned direction (index 4 of the grounded list, order by audience resonance:
audit workpaper binder → bank proof-machine tape → plugboard control panel → **security-print check stock** →
revenue stamp → microfiche jacket → columnar ledger). Seed: seed:2a6916b47603eee4.
Chosen by the principal over the pick (workpaper binder), both competitive challengers, and canon.

Both design workers read this file first. It is the contract: tokens, primitive APIs, IA, and refusals are not
open to reinterpretation. If something is missing, take the smallest reading consistent with this page and note
it in your final report — do not invent a second world.

## 1. The world, and what it refuses

Bank check stock and security printing: safety paper, magnetic-ink encoding, guilloche engraving, encoded fields.
The product's claim is that an automated control is only defensible if each outcome carries its own proof. Security
print is the material that literally makes a document un-copyable, so every decision carries an engraved seal derived
from its own rule, confidence and identity. A duplicated or edited decision cannot produce the same seal.

THESIS: the queue is a book of encoded instruments; each decision prints its own engraved seal, and the seal is the
audit evidence.

REFUSED (hard):
- Real check imagery, photographed paper, torn or aged edges, watermark textures behind text, script signatures.
- "VOID" as decoration; a VOID stamp appears only on a rejected invoice.
- A literal MICR font as a gimmick. Encoded fields use a monospace with tabular figures and letterspacing.
- Payment execution affordances. The product stops at `payment_scheduled`; no "Pay now", no card or bank fields.
- Serif body text below 15px. Libre Caslon Display is display-only (titles and headline numbers).
- The rosette behind text. It lives in its own seal cell or margin, never as a background wash.
- KPI-card dashboards: no row of four rounded stat cards.

## 2. Tokens (worker 1 owns; worker 2 consumes only)

Colour — every colour has a job, no grey-only screen:

| token | value | job |
|---|---|---|
| `--paper` | `#FBFBF6` | check-stock face: panels, table rows, detail sheet, cards |
| `--ground` | `#E8EFE6` | safety-paper tint: app background, gutters, empty areas |
| `--ink` | `#14110F` | magnetic ink: all primary text |
| `--ink-2` | `#4A4239` | secondary text, labels, field names |
| `--ink-3` | `#7A7168` | meta, timestamps, disabled |
| `--rule` | `#C9CFC2` | 1px hairline on ground |
| `--rule-paper` | `#DEDACA` | 1px hairline on paper |
| `--structure` | `#1D4D43` | shell rail/header, primary action, focus ring, seal stroke |
| `--structure-ink` | `#F3F7F0` | text on `--structure` |
| `--settled` | `#2C6A57` | approved, auto-approved, passed rule |
| `--settled-wash` | `#E2EDE5` | settled row/badge ground |
| `--hold` | `#96161C` | held, failed rule, rejected, blocked |
| `--hold-wash` | `#F6E7E4` | hold row/badge ground |
| `--caution` | `#855316` | awaiting a human, pending approval, degraded |
| `--caution-wash` | `#F7EEDD` | caution row/badge ground |
| `--void` | `#625A52` | rejected/void stamp, cancelled |
| `--guilloche` | `#1D4D43` | seal stroke, used at 0.14–0.28 opacity only |

Contrast floor: any text on `--ground`/`--paper` uses `--ink`, `--ink-2`, `--hold`, `--settled`, `--caution` (all
≥4.6:1). Never set `--ink-3` below 12px. Never put white text on `--caution` or on `--settled`.

Form: radius 2px on panels/cards/inputs, 3px on buttons, 999px only on lamps and seal cells. No drop shadows; one
`inset 0 -1px 0 var(--rule)` on sticky table headers and a single `0 1px 0 rgba(20,17,15,.06)` on the shell rail.
Rules are 1px, always. No 2px+ borders except the 2px `--ink` left edge on a selected row.

Type (next/font/google, loaded in `app/layout.tsx`; CSS vars `--font-display`, `--font-ui`, `--font-mono`):
- `Libre Caslon Display` 400 — page titles 26px, headline numbers 34px, brand wordmark. Never below 20px.
- `Inter Tight` 400/500/600 — all UI text, labels, prose, buttons.
- `DM Mono` 400/500 — amounts, references, encoded fields, confidences, timestamps, seal codes, rule ids.

Scale: 11 caps label (+0.08em, 600) · 12.5 meta · 13.5 body · 15 lead · 19 section (Inter Tight 600) · 26 page title
(Caslon) · 34 headline number (Caslon) · 44 report billboard (Caslon). Line height 1.35 body, 1.15 headings, 1.05 display.
Numbers in tables are always DM Mono, `font-variant-numeric: tabular-nums`, right-aligned, fixed width.

Space: 4px base — 4/8/12/16/24/32/48. Table row height 44px (dense), 52px on the approvals queue. Gutter 16px.
Max content width 1680px, centred, 24px side padding ≥1280px.

## 3. Signature move — the engraved seal

`components/Guilloche.tsx` (worker 1). Pure, deterministic SVG; no `Math.random`, no `Date.now`, no animation.

```tsx
export function sealCode(rule: string | null, confidence: number | null, seed: string): string; // 6 chars, Crockford base32
export function Guilloche(props: {
  rule: string | null; confidence: number | null; seed: string;
  size?: number;        // 16 (row) | 40 (inline) | 96 (detail header) | 220 (report)
  tone?: "structure" | "hold" | "void";  // hold when the decision is held/rejected
  className?: string;
}): JSX.Element;
```

Geometry from a 32-bit FNV-1a hash of `${rule ?? "none"}|${confidence?.toFixed(2) ?? "na"}|${seed}`:
- rings = 4 + (h & 3); lobes = 6 + (h >>> 3 & 7); phase = (h >>> 6) % 360; ticks = 24 + (h >>> 12 & 31).
- viewBox `0 0 100 100`; ring i radius `10 + i*4.4`, wave `r(θ) = r0 + 1.6*sin(lobes·θ + phase)` sampled at 96 points,
  one `<path>` per ring, `stroke-width .7`, opacity `.16 + .03*i`, cap `--guilloche`. Outer tick ring + one centre dot.
- `role="img"`, `aria-label={`Decision seal ${sealCode(...)}`}`, `<title>` with rule and confidence.
- `size=16` renders rings only (ticks dropped, opacity floor .22) so a 200-row queue stays cheap. Memoise per key.
- Never animated; `prefers-reduced-motion` needs no branch because nothing moves.

Why it is a proof, not decoration: the same decision always renders the same seal, and the seal code is printed in
the encoded line next to it. Two identical invoices with different decisions must show different seals.

## 4. Primitive APIs (worker 1 builds, worker 2 consumes verbatim)

`components/PaperPanel.tsx`
```tsx
export function PaperPanel({ title, meta, seal, actions, tone = "paper", children, className, padded = true }: {
  title?: ReactNode; meta?: ReactNode; seal?: ReactNode; actions?: ReactNode;
  tone?: "paper" | "ground" | "hold"; children: ReactNode; className?: string; padded?: boolean;
}): JSX.Element;
```
`components/EncodedLine.tsx` — the ruled footer that closes a row/document (fixed columns, never reflows).
```tsx
export function EncodedLine({ fields, sealCode, tone = "structure", size = "sm" }: {
  fields: { label: string; value: ReactNode; w?: number }[];
  sealCode?: string; tone?: "structure" | "hold" | "void"; size?: "sm" | "md";
}): JSX.Element;   // fields render in declared order at declared px widths; overflow hidden, no wrap
```
`components/RuleTrace.tsx` — always-visible rule evidence (the Crouwel raise: never behind a drawer).
```tsx
export function RuleTrace({ rule, confidence, reasoning, dense = false, decode = false }: {
  rule: string | null; confidence: number | null; reasoning?: string | null;
  dense?: boolean;   // one line, rule id + confidence bar, reasoning hidden
  decode?: boolean;  // selected: rule id expands to its plain-language sentence
}): JSX.Element;
```
`components/StatusToken.tsx` — keep the existing exports `StatusToken({ status })` and `Lamp`, restyled: a stamped
token (uppercase mono, 11px, +0.08em, 1px current-colour border, 2px radius, tinted wash background). Tokens:
AUTO / REVIEW / APPROVAL / SCHEDULED / PAID / REJECT / ERROR, driven by `lib/format.ts statusLabel/statusTone`.
`components/Navbar.tsx` — the shell (see §5).
`app/layout.tsx` — fonts, `<body>` on `--ground`, skip link, `<Navbar/>` + `<main className="shell">`. Metadata title
`InvoiceFlow — explainable accounts payable`.

Worker 2 uses these five components and MUST NOT re-implement a seal, token, encoded line or rule trace inline.
`lib/api.ts`, `lib/format.ts`, `package.json` are read-only for both workers. No new dependencies.

## 5. IA map (unchanged routes, new shell)

Shell: 56px `--structure` rail, sticky, containing — seal + `InvoiceFlow` wordmark (Caslon, 19px, `--structure-ink`);
nav Queue · Upload · Approvals · Transparency (Inter Tight 13.5, active = 2px `--structure-ink` underline offset 4px,
inactive = 70% opacity); right side: open queue + hold counts in DM Mono with 11px caps labels, then a 32px square
"clerk" plate. Under the rail on every route: a 40px encoded strip showing the pipeline as encoded stage fields
(`INTAKE 03 · EXTRACT 03 · VALIDATE 03 · ROUTE 02 · HOLD 03`) — the register's running proof, mono 11px.
No sidebar. No breadcrumb. One `<h1>` per page in Caslon 26px with a mono 11px eyebrow above it (`QUEUE / 128 ITEMS`).

Routes and jobs:
1. `/` **Decision register** — the clerk's queue. Filter bar (status select, rule select, vendor search, amount
   min/max, "held only" toggle, reset) in one 40px row on `--ground`. Register table on `--paper`: columns
   seal(28) · reference(112) · vendor(fluid) · amount(132, right) · PO(96) · rule trace(240) · confidence(72) ·
   disposition(104) · age(64). Header sticky, sortable via existing handlers where present. Selected row: 2px `--ink`
   left edge + `--settled-wash` tint. Right column 420px, sticky, independent scroll: the selected invoice sheet
   (96px seal + encoded header + decision lines + actions). Under 1280px the sheet becomes a bottom drawer.
   Empty filter result: a paper panel with a 220px faint seal, "No instrument matches this filter", reset button.
2. `/upload` **Intake** — drop zone on `--paper` with a 1px dashed `--rule-paper` frame and a 220px seal watermark
   at 0.10 opacity in the corner (never behind text); file list as encoded rows with stage progress; batch result
   table with per-file disposition, seal and rule.
3. `/approvals` **Approval desk** — threshold bands ($500 / $5K / $10K) drawn as a fixed-scale amount ladder (one
   fixed scale, all amounts on a shared baseline); one card per pending request: vendor, amount at 34px Caslon, rule
   trace, reasoning sentence, seal, approve/reject buttons. Held requests carry `--hold` left edge.
4. `/audit` **Transparency report** — the aggregate proof: 44px billboard totals, decision mix as a fixed-width bar
   row (not donuts), rule table with counts and pass rate, vendor table, recent decisions with seals, export JSON/PDF
   buttons on `--structure`. Print stylesheet: hide nav, `--paper` background, page-break inside panels.
5. `/invoices/[id]` **Instrument** — 220px seal beside a Caslon invoice number, encoded header block, line-items
   table (fixed numeric columns, PO-match state per line as a tick/cross cell), the five validation rules as ticked
   evidence rows with reasoning and duration, pipeline route as encoded stages, full audit register (time · agent ·
   action · rule · confidence · reasoning), raw text in a collapsible paper panel.

## 6. State, motion, accessibility

- One motion: a row that changed state holds a `--caution-wash` tint for 1200ms then fades over 160ms. Nothing loops.
  `prefers-reduced-motion` → no tint animation (state change is shown by the token alone).
- Focus: 2px `--structure` ring, 2px offset, always visible on keyboard focus. All filter controls labelled; table is
  a real `<table>` with `<th scope>`; row selection is a `<tr>` with `aria-selected` and a keyboard handler.
- Hit targets ≥32px; icon-only buttons carry `aria-label`.
- No horizontal overflow at 390 / 834 / 1440. At 390 the register collapses to a stacked card list (seal + vendor +
  amount + trace + token), the sheet is a full-screen drawer, filters collapse into one select.
- Every page must be usable with JS-disabled skeletons absent — no blank flashes: render empty states explicitly.

## 7. Finish bar

Aligned to a 4px grid, consistent spacing, a real type scale, clear hierarchy; the seal adds to a screen that is
already clean and never substitutes for it. Ship with `docs/DESIGN.md` updated (tokens, seal spec, component
inventory, screenshots) and a written note of anything this contract did not cover.
