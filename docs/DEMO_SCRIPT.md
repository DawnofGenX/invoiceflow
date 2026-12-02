# Demo video: shot list, narration, and how it is produced

Target length **2:50–3:10**, narrated, 1440p-class recording of the live
deployment. The narration lives in `scripts/demo_narration.txt`; this file
explains what each beat shows and how the four scripts turn it into an MP4.

Everything on screen is a real run. Nothing is mocked, no stock footage, no
motion graphics pretending to be the product. Two cards (title, problem) and two
outro-ish cards (architecture, outro) are typographic; the other eight segments
are screen recordings.

## The argument

Most AP tools answer "what happened". InvoiceFlow answers "why" in a form a
controller can sign and an auditor can re-derive:

- every agent decision stores the rule that fired, the confidence, the exact
  input snapshot, and the duration
- the disposition is printed on the document as a seal whose geometry is derived
  from that rule and confidence (same decision, same seal)
- the whole register is exportable as JSON or PDF

## Beats (line up 1:1 with `SCENES` in `scripts/record_demo.py`)

| # | key | source | what the viewer sees | narration lands on |
|---|-----|--------|----------------------|--------------------|
| 1 | `title` | card | wordmark, one-line thesis | the thesis sentence |
| 2 | `problem` | card | the audit framing | "reasoning, not outcomes" |
| 3 | `register` | `/` | register table: disposition + rule token + confidence per row | the five dispositions |
| 4 | `settle` | `/upload` | drop `sample-clean.pdf`, agent stream runs, record link appears | "four agents take it in turn" |
| 5 | `record` | `/invoices/<id>` | controlling decision, seal, reasoning sentence | "the seal is drawn from those values" |
| 6 | `lines` | `/invoices/<id>` | extracted lines vs PO, match column, totals with cents | "each row says whether it matched" |
| 7 | `duplicate` | `/upload` → record | `sample-duplicate.pdf` caught by the duplicate rule | "held for review, not silently paid" |
| 8 | `hold` | `/upload` | `sample-new-vendor.pdf` stream, hold reason | "a new vendor never settles on its own" |
| 9 | `held` | `/approvals` | human queue with the stopping sentence on each card | "the actual decision, in words" |
| 10 | `evidence` | `/audit` | KPI strip + rule table (counts, automation rate, mean confidence) | the accuracy sentence |
| 11 | `architecture` | card | LangGraph nodes, audit rows committed per node | "a failure halfway still leaves steps visible" |
| 12 | `outro` | card | repo URL, MIT, one call to action | the closing line |

The accuracy numbers spoken in beat 10 come from
`backend/demo-data/accuracy/scoreboard_v4.json` (40-document corpus) and
`backend/demo-data/generalization/scoreboard.json` (a separate 20-document set,
drawn after the fixes and never used for tuning). The claim spoken aloud is the
headline only — 40/40 decisions, 96.7 % of fields, and 20/20 on the second set.
The caveats (six documents that print no due date; one revised expectation; the
20-document sample size) live in `docs/ACCURACY_REPORT.md`, which is what a judge
should read, and are deliberately not read aloud to keep the beat inside 60 s.

## Production commands

Recording (against the live VM; browsers run headless, Playwright video):

```bash
cd /home/hermes/invoiceflow
/usr/bin/python3 scripts/record_demo.py \
    --base-url https://hermes-vm.tailfd1655.ts.net \
    --out /home/hermes/.hermes/cache/scratch/demo_take
```

Cards and narration:

```bash
/usr/bin/python3 scripts/make_cards.py
/home/hermes/.hermes/installs/019d0d114d22b7e6/environments/2a7750add83b4eb4b8e6dedd093666cc/venv/bin/python \
    scripts/make_narration.py --script scripts/demo_narration.txt \
    --out /home/hermes/.hermes/cache/scratch/demo_take/nar
```

Note: `edge-tts` must be the 7.3.x copy from the Hermes environment venv; the
older 7.2.7 copy fails with `WSServerHandshakeError 403`.

Assemble and verify:

```bash
/usr/bin/python3 scripts/build_demo_video.py
/usr/bin/python3 scripts/verify_demo_video.py \
    --video /home/hermes/.hermes/cache/scratch/demo_take/out/invoiceflow-demo.mp4
```

`build_demo_video.py` never cuts a sentence: if a recording is shorter than its
narration it pads with silence, if it is longer the builder extends the visual
hold. `verify_demo_video.py` checks duration, that every narration clip is
present and audible, and that no segment is frozen or black.

## Rules for re-takes

- Re-record after any UI change; a stale take is worse than no take.
- Keep the narration's claims to what the scoreboard and the on-screen DOM show.
- No "AI magic" language, no numbers that are not in the reports.
