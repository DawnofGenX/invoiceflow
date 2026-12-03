# InvoiceFlow — Manual 3-Minute Demo Recording Script

Target length: **2:45–3:15** against the local production stack (`http://localhost:8088`, cleanly seeded with 3 POs + 3 paid historical invoices).

## Pre-flight before hitting Record
1. Open `http://localhost:8088` in Chrome/Edge at 1920×1080 (or 1440×900).
2. Keep `backend/demo-data/sample_invoices/` open in your file picker:
   - `sample-clean.pdf` ($450 Acme, matches `PO-1042` → auto-approves)
   - `sample-duplicate.pdf` (duplicate of `INV-2024-000` → `needs_review` + AI Triage)
   - `sample-high-value.pdf` ($8,750 Cobalt → admin approval) or `high_value_02.pdf` ($12,600 → two-admin dual approval)

---

## Shot-by-Shot Walkthrough

### 0:00 – 0:25 | Sign-In & The Wedge (`/login` → `/`)
- **Action:** Show `/login` (`Security-Print` layout). Click **Daniel O'Keefe · admin** (1-click demo fill) → **Sign in**.
- **Say:** *"Existing AP tools tell you WHAT happened — approved, held, paid. Auditors need WHY. InvoiceFlow is an open-source, explainable multi-agent AP platform where every decision carries natural-language reasoning, confidence, and the exact rule that fired."*
- **Action:** Land on **Queue** (`/`). Point out the 3 seeded settled invoices, the deterministic `Guilloche` seal next to each row, and the top-rail live pipeline strip (`QUEUE / HOLDS`).

### 0:25 – 1:10 | Live Multi-Agent Stream & Dossier (`/upload` → `/invoices/[id]`)
- **Action:** Click **Upload** → drop `sample-clean.pdf`. Watch the **Live pipeline stream** print each agent (`Intake`, `Extraction`, `Validation`, `Approval`, `Orchestrator`) with sub-second timings and confidences. Click **Open dossier**.
- **Say:** *"Watch the LangGraph pipeline stream live: Intake classifies the document, Extraction pulls header fields and line items, Validation runs six deterministic checks, and Approval routes by policy — under $500 from an established vendor settles automatically."*
- **Action:** On `/invoices/[id]`:
  1. Show the **Confirmation Slip** and **Guilloche seal** (derived from rule + confidence).
  2. Point at **Source document** PNG page preview (and click `PO-1042` to show it links straight to `/vendors?tab=pos&po=PO-1042`, then hit browser Back).
  3. Scroll to **Line items** showing `✓ Matched` against `PO-1042` and the 6-row **Validation controls** breakdown.

### 1:10 – 2:00 | AI Exception Triage & Mandatory-Reason Waiver (`/upload` → `/approvals`)
- **Action:** Go to **Upload** → drop `sample-duplicate.pdf`. Watch `Validation` flag `duplicate_detected`, then **`Triage`** synthesize the **AI triage brief** before `Orchestrator` halts it in `REVIEW`.
- **Action:** Click **HOLDS** in the top rail → land on **Approvals** (`/approvals`).
- **Say:** *"When a control fails, our Exception Triage agent synthesizes a cited remediation brief. Notice `duplicate_detected` requires Admin authority to waive with a mandatory written justification — or one click to Reject / Void."*
- **Action:** Reject `sample-duplicate.pdf` (or waive with a 10+ char reason if demonstrating override, showing it still respects the spend ladder).

### 2:00 – 2:45 | Transparency, Reference Ledger & Audit Export (`/audit` + `/vendors`)
- **Action:** Click **Transparency** (`/audit`). Show the single shared automation definition (*"Automated = settled without a human signature"*), Rules Fired bar chart, and click **Export register PDF** (or **Export PDF** on an invoice).
- **Action:** Click **Vendors** (`/vendors`). Flip quickly across **Suppliers** (`ESTABLISHED` vs `NEW`), **Purchase orders** (`PO-1042`), and **Control rules** (the 4-tier authority ladder + 6 deterministic tolerances).
- **Say:** *"Every rule, tolerance, and human signature is inspectable and exportable as JSON or PDF — backed by 104 automated tests and 100% decision accuracy across our 60-document benchmark."*
