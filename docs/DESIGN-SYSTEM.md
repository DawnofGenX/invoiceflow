# InvoiceFlow Design System -- Security-Print Document Control

Contract source: `docs/DIRECTION.md` (locked 2026-12-02).

Thesis: the queue is a book of encoded instruments; every decision prints its own engraved seal, and the seal is the audit evidence.

## 1. Colour & Surface Tokens

Defined in `frontend/app/globals.css` as `:root` CSS custom properties and Tailwind v4 `@theme` colour tokens (`bg-*`, `text-*`, `border-*`, `stroke-*`).

| Token | Value | Tailwind Utility | Job |
|---|---|---|---|
| `--paper` | `#FBFBF6` | `paper` | Check-stock face: panels, table rows, detail sheets, cards |
| `--ground` | `#E8EFE6` | `ground` | Safety-paper tint: app background, gutters, empty areas |
| `--ink` | `#14110F` | `ink` | Magnetic ink: primary text |
| `--ink-2` | `#4A4239` | `ink-2` | Secondary text, labels, field names |
| `--ink-3` | `#7A7168` | `ink-3` | Meta, timestamps, disabled (never below 12px) |
| `--rule` | `#C9CFC2` | `rule` | 1px hairline on `--ground` |
| `--rule-paper` | `#DEDACA` | `rule-paper` | 1px hairline on `--paper` |
| `--structure` | `#1D4D43` | `structure` | Shell rail, primary action, focus ring, seal stroke |
| `--structure-ink` | `#F3F7F0` | `structure-ink` | Text and marks on `--structure` |
| `--settled` | `#2C6A57` | `settled` | Approved, auto-approved, scheduled, passed rule |
| `--settled-wash` | `#E2EDE5` | `settled-wash` | Settled row / token ground |
| `--hold` | `#96161C` | `hold` | Held, failed rule, rejected, blocked |
| `--hold-wash` | `#F6E7E4` | `hold-wash` | Hold row / token ground |
| `--caution` | `#855316` | `caution` | Awaiting a human, pending approval, degraded |
| `--caution-wash` | `#F7EEDD` | `caution-wash` | Caution row / change-tint ground |
| `--void` | `#625A52` | `void` | Rejected / void / error stamp, cancelled |
| `--guilloche` | `#1D4D43` | `guilloche` | Seal stroke (0.14-0.28 opacity only) |

`--caution` and `--void` were darkened to clear 4.5:1 contrast at 11px (measured, not guessed).

Contrast floor:
- Text on `--ground` or `--paper` uses `--ink`, `--ink-2`, `--hold`, `--settled`, or `--caution` (>= 4.6:1).
- `--ink-3` is never set below 12px.
- Never place white text on `--caution` or `--settled`.

Form & elevation:
- Radius: `2px` on panels, cards, inputs, stamped tokens; `3px` on buttons; `999px` only on `Lamp` indicators and seal cells.
- Rules: `1px` always (no `2px+` borders except the `2px` `--ink` left edge on a selected row and the `2px` `--hold` left edge on held panels).
- Shadows: none, except `inset 0 -1px 0 var(--rule)` on sticky table headers and `0 1px 0 rgba(20,17,15,.06)` on the 56px shell rail.

## 2. Typography & Scale

Loaded via `next/font/google` in `frontend/app/layout.tsx` (`--font-caslon`, `--font-inter`, `--font-dm-mono`) and exposed via Tailwind `@theme` in `frontend/app/globals.css`:

| Role | Face | Weights | CSS Variable | Tailwind Class |
|---|---|---|---|---|
| Display | `Libre Caslon Display` | `400` | `--font-display` | `font-display` |
| UI / Body | `Inter Tight` | `400`, `500`, `600` | `--font-ui` | `font-ui` / `font-sans` |
| Monospace | `DM Mono` | `400`, `500` | `--font-mono` | `font-mono` / `.num` |

Type scale:
- `11px` caps label (`+0.08em`, weight `600`, `.micro`)
- `12.5px` meta
- `13.5px` body (line-height `1.35`)
- `15px` lead
- `19px` section heading (`Inter Tight` 600, line-height `1.15`)
- `26px` page title (`Libre Caslon Display`, line-height `1.15`)
- `34px` headline number (`Libre Caslon Display`, line-height `1.05`)
- `44px` report billboard (`Libre Caslon Display`, line-height `1.05`)

Guardrails:
- Never use `Libre Caslon Display` below `20px`.
- Never use serif body text below `15px`.
- Numeric cells in tables use `DM Mono` with `font-variant-numeric: tabular-nums`, right-aligned, fixed width.

Layout grid & spacing:
- Base unit: `4px` (`4 / 8 / 12 / 16 / 24 / 32 / 48`).
- `.shell` container: max-width `1680px`, centred, `16px` side padding (`24px` at `>= 1280px`).
- Dense register row height: `44px`; approvals queue row height: `52px`.

## 3. Engraved Seal Specification (`Guilloche`)

Implementation: `frontend/components/Guilloche.tsx`.

Pure deterministic SVG generator with zero randomness, zero timers, zero `useEffect`, and zero animation so server render and client hydration match byte-for-byte.

### Input & Hash

Key string:

```text
`${rule ?? "none"}|${confidence !== null ? confidence.toFixed(2) : "na"}|${seed}`
```

32-bit FNV-1a hash `h` (`0x811c9dc5` offset basis, `0x01000193` prime, `>>> 0` unsigned).

### Seal Code (`sealCode`)

6-character Crockford base32 string (`0123456789ABCDEFGHJKMNPQRSTVWXYZ`):
1. Fold top 2 bits into the lower 30 bits: `folded = (h ^ (h >>> 30)) >>> 0`.
2. Extract 6 groups of 5 bits from MSB to LSB: `CROCKFORD[(folded >>> (i * 5)) & 31]` for `i = 5..0`.

### Hash-to-Geometry Mapping

| Parameter | Formula | Range |
|---|---|---|
| `rings` | `4 + (h & 3)` | `4..7` rings |
| `lobes` | `6 + ((h >>> 3) & 7)` | `6..13` lobes |
| `phase` | `(h >>> 6) % 360` | `0..359` deg |
| `ticks` | `24 + ((h >>> 12) & 31)` | `24..55` ticks |

Rendering inside `viewBox="0 0 100 100"`:
- Ring `i` (`0 <= i < rings`): base radius `r0 = 10 + i * 4.4`, radial wave `r(theta) = r0 + 1.6 * sin(lobes * theta + phaseRad)` sampled at `96` points, `strokeWidth = 0.7`, `strokeOpacity = min(0.28, 0.16 + 0.03 * i)`.
- Full variant (`size !== 16`): adds an outer guide ring (`r = 40.5`), `ticks` radial ticks from `r = 41.5` to `r = 45.5` (`strokeWidth = 0.6`, `strokeOpacity = 0.24`), and one centre dot (`r = 1.6`, `fillOpacity = 0.28`).
- Compact variant (`size === 16`): renders rings only (ticks and centre dot omitted) with an opacity floor of `0.22` for fast 200-row table rendering.
- Memoisation: computed ring/tick SVG path strings and `sealCode` are cached in a module-level `Map` bounded to `512` entries (FIFO eviction).
- Accessibility: `role="img"`, `aria-label="Decision seal <CODE>"`, and `<title>` containing code, rule, and confidence.

## 4. Component Inventory

### `Guilloche` & `sealCode` (`frontend/components/Guilloche.tsx`)

| Prop | Type | Default | Description |
|---|---|---|---|
| `rule` | `string \| null` | required | Rule identifier that fired |
| `confidence` | `number \| null` | required | Model/rule confidence (`0..1`) |
| `seed` | `string` | required | Stable identity seed (e.g. invoice id) |
| `size` | `number` | `40` | Render size (`16 \| 40 \| 96 \| 220`) |
| `tone` | `"structure" \| "hold" \| "void"` | `"structure"` | Stroke colour token |
| `className` | `string` | `undefined` | Optional utility classes |

### `PaperPanel` (`frontend/components/PaperPanel.tsx`)

| Prop | Type | Default | Description |
|---|---|---|---|
| `title` | `ReactNode` | `undefined` | Panel header title |
| `meta` | `ReactNode` | `undefined` | Secondary header metadata |
| `seal` | `ReactNode` | `undefined` | Leading seal slot in header |
| `actions` | `ReactNode` | `undefined` | Trailing header actions slot |
| `tone` | `"paper" \| "ground" \| "hold"` | `"paper"` | Surface background and rule tone |
| `children` | `ReactNode` | required | Panel body content |
| `className` | `string` | `undefined` | Optional container classes |
| `padded` | `boolean` | `true` | Applies `16px` body padding when true |

### `EncodedLine` (`frontend/components/EncodedLine.tsx`)

| Prop | Type | Default | Description |
|---|---|---|---|
| `fields` | `Array<{ label: string; value: ReactNode; w?: number }>` | required | Ordered encoded fields; `w` sets fixed pixel width |
| `sealCode` | `string` | `undefined` | Optional 6-char seal code pinned to the right |
| `tone` | `"structure" \| "hold" \| "void"` | `"structure"` | Accent tone for border and seal code |
| `size` | `"sm" \| "md"` | `"sm"` | Compact (`11px`) or medium (`12px`) density |

### `RuleTrace` (`frontend/components/RuleTrace.tsx`)

| Prop | Type | Default | Description |
|---|---|---|---|
| `rule` | `string \| null` | required | Fired rule identifier |
| `confidence` | `number \| null` | required | Confidence score (`0..1`) |
| `reasoning` | `string \| null` | `undefined` | Auditor/agent reasoning text |
| `dense` | `boolean` | `false` | Single-line mode (rule badge + bar only) |
| `decode` | `boolean` | `false` | Expands known rule id to plain-language sentence |

### `StatusToken` & `Lamp` (`frontend/components/StatusToken.tsx`)

Driven by `disposition(status)` in `frontend/lib/format.ts` (`SETTLED` / `SCHEDULED` / `HELD` / `REVIEW` / `VOID` / `ERROR` / `PRINTING`).

| Component | Prop | Type | Default | Description |
|---|---|---|---|---|
| `StatusToken` | `status` | `string` | required | Raw invoice/approval status |
| `StatusToken` | `invert` | `boolean` | `false` | Light-on-dark variant for dark selections |
| `Lamp` | `live` | `boolean` | required | Highlights unacknowledged state change |
| `Lamp` | `invert` | `boolean` | `false` | Light-on-dark border fallback |

Tone mapping inside `StatusToken`:
- `settled` -> `--settled` on `--settled-wash`
- `hold` -> `--hold` on `--hold-wash`
- `void` -> `--void` on tinted `--void` wash
- `live` -> `--structure` on `--ground`
- `neutral` -> `--ink-3` on `--ground`

### `Navbar` (`frontend/components/Navbar.tsx`)

- `56px` sticky `--structure` rail: `Guilloche` seal (`28px`) + `InvoiceFlow` wordmark (`20px` Caslon) + nav links (`Queue` `/`, `Upload` `/upload`, `Approvals` `/approvals`, `Transparency` `/audit`, active `2px` underline + `aria-current="page"`, inactive `70%` opacity) + live `QUEUE` and `HOLDS` counts + `32px` square `CLK` clerk plate.
- `40px` encoded pipeline strip directly below the rail, derived from `api.dashboard().by_status`:
  - `INTAKE = pending + extracting`
  - `EXTRACT = extracting`
  - `VALIDATE = validating`
  - `ROUTE = awaiting_approval`
  - `HOLD = needs_review`

## 5. Motion, Accessibility & Print

- Motion: `.row-changed` holds `--caution-wash` for `1200ms` then fades over `160ms`; disabled under `prefers-reduced-motion: reduce`. No looping animations.
- Focus: global `:focus-visible` ring (`2px solid var(--structure)`, `2px` offset) and skip link `#main-content` in `frontend/app/layout.tsx`.
- Print (`@media print` in `frontend/app/globals.css`): hides `header`, `nav`, `footer`, `.shell-rail`, `.shell-strip`, `.no-print`; forces `--paper` background; prevents page breaks inside `.paper-panel`.
