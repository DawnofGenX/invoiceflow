"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  api,
  ApiError,
  type AuditEntry,
  type ExceptionItem,
  type InvoiceDetail as InvoiceDetailType,
} from "@/lib/api";
import {
  agentLabel,
  fmtDate,
  fmtDateTime,
  fmtMoney,
  fmtStamp,
  resolveRuleTraceDisplay,
  shortRef,
} from "@/lib/format";
import AgentStream from "@/components/AgentStream";
import ConfirmationSlip, { slipReference } from "@/components/ConfirmationSlip";
import { EncodedLine } from "@/components/EncodedLine";
import { Guilloche, sealCode } from "@/components/Guilloche";
import { PaperPanel } from "@/components/PaperPanel";
import PipelineRoute from "@/components/PipelineRoute";
import { RuleTrace } from "@/components/RuleTrace";
import { StatusToken } from "@/components/StatusToken";
import {
  formatConfidenceOrVoid,
  isTerminalStatus,
  pickPrimaryEntry,
  sealToneForStatus,
} from "@/components/decisionHelpers";

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <>
      <dt className="micro self-center">{label}</dt>
      <dd className="min-w-0 break-words text-[13px] text-ink">{value}</dd>
    </>
  );
}

interface ValidationSpec {
  action: string;
  label: string;
}

const VALIDATION_SPECS: ValidationSpec[] = [
  { action: "po_match", label: "Purchase order match" },
  { action: "line_item_compare", label: "Line-item comparison" },
  { action: "invoice_identity", label: "Document identity" },
  { action: "duplicate_check", label: "Duplicate detection" },
  { action: "amount_verification", label: "Line-sum verification" },
  { action: "anomaly_check", label: "Anomaly & new-vendor check" },
];

const FAIL_RULES = new Set([
  "po_mismatch",
  "line_item_mismatch",
  "duplicate_detected",
  "line_sum_mismatch",
  "amount_3x_average",
  "invoice_identity_missing",
  "tax_not_applied_to_total",
]);

function classifyValidationEntry(
  entry: AuditEntry,
): "pass" | "caution" | "fail" {
  const sev =
    typeof entry.output_data?.severity === "string"
      ? entry.output_data.severity
      : null;
  if (sev === "high" || sev === "block") return "fail";
  if (entry.rule_fired && FAIL_RULES.has(entry.rule_fired)) return "fail";
  if (entry.rule_fired === "new_vendor" || sev === "info") return "caution";
  return "pass";
}

type DocState =
  | { status: "loading" }
  | { status: "ready"; url: string; totalPages: number }
  | { status: "missing"; message: string }
  | { status: "error"; message: string };

function SourceDocument({
  id,
  filename,
}: {
  id: string;
  filename: string | null;
}) {
  const [page, setPage] = useState(0);
  const [docState, setDocState] = useState<DocState>({ status: "loading" });
  const [opening, setOpening] = useState(false);

  useEffect(() => {
    let live = true;
    let objectUrl: string | null = null;

    api
      .fetchDocumentPreview(id, page)
      .then((doc) => {
        if (!live) {
          URL.revokeObjectURL(doc.url);
          return;
        }
        objectUrl = doc.url;
        setDocState({
          status: "ready",
          url: doc.url,
          totalPages: doc.totalPages,
        });
      })
      .catch((err) => {
        if (!live) return;
        if (err instanceof ApiError && err.status === 404) {
          setDocState({ status: "missing", message: err.detail });
        } else {
          setDocState({
            status: "error",
            message: err instanceof Error ? err.message : String(err),
          });
        }
      });

    return () => {
      live = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [id, page]);

  async function handleOpenOriginal() {
    setOpening(true);
    try {
      const orig = await api.fetchDocument(id);
      window.open(orig.url, "_blank", "noopener,noreferrer");
      window.setTimeout(() => URL.revokeObjectURL(orig.url), 60000);
    } catch {
      // Missing original is already reflected by preview status.
    } finally {
      setOpening(false);
    }
  }

  return (
    <div className="border-b border-rule-paper px-4 py-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-[11px] uppercase tracking-[0.08em] text-ink-2">
          Source document
        </span>
        <div className="flex flex-wrap items-center gap-2">
          {docState.status === "ready" && docState.totalPages > 1 && (
            <div className="inline-flex items-center gap-1.5 font-mono text-[11px] text-ink-2">
              <button
                type="button"
                disabled={page <= 0}
                onClick={() => {
                  setDocState({ status: "loading" });
                  setPage((p) => Math.max(0, p - 1));
                }}
                className="min-h-[28px] rounded-[2px] border border-rule px-2 py-0.5 text-ink hover:border-structure disabled:opacity-40"
              >
                Prev
              </button>
              <span className="num">
                Page {page + 1} / {docState.totalPages}
              </span>
              <button
                type="button"
                disabled={page + 1 >= docState.totalPages}
                onClick={() => {
                  setDocState({ status: "loading" });
                  setPage((p) => Math.min(docState.totalPages - 1, p + 1));
                }}
                className="min-h-[28px] rounded-[2px] border border-rule px-2 py-0.5 text-ink hover:border-structure disabled:opacity-40"
              >
                Next
              </button>
            </div>
          )}
          {docState.status === "ready" && (
            <button
              type="button"
              disabled={opening}
              onClick={() => void handleOpenOriginal()}
              className="min-h-[28px] font-mono text-[11px] uppercase tracking-[0.08em] text-ink underline decoration-rule underline-offset-4 hover:decoration-structure disabled:opacity-50"
            >
              {opening ? "Opening…" : "Open original"}
            </button>
          )}
        </div>
      </div>

      {docState.status === "loading" && (
        <p className="font-mono text-[12px] text-ink-2">
          Rendering document page…
        </p>
      )}

      {docState.status === "missing" && (
        <p className="text-[13px] text-ink-2">{docState.message}</p>
      )}

      {docState.status === "error" && (
        <p className="text-[13px] text-ink-2">{docState.message}</p>
      )}

      {docState.status === "ready" && (
        <div className="rounded-[2px] border border-rule-paper bg-paper p-2">
          {/* Blob URLs require authenticated fetch + createObjectURL; next/image cannot proxy blob: URLs. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={docState.url}
            alt={
              filename
                ? `${filename} (page ${page + 1})`
                : `Source document page ${page + 1}`
            }
            className="max-h-[440px] w-full bg-paper object-contain"
          />
        </div>
      )}
    </div>
  );
}

export default function InvoiceDetail({ id }: { id: string }) {
  const [invoice, setInvoice] = useState<InvoiceDetailType | null>(null);
  const [exceptionInfo, setExceptionInfo] = useState<ExceptionItem | null>(null);
  const [exReason, setExReason] = useState("");
  const [exActing, setExActing] = useState<"waive" | "reject" | null>(null);
  const [exError, setExError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api.getInvoice(id);
      setInvoice(data);
      setError(null);
      if (data.status === "needs_review") {
        try {
          const list = await api.listExceptions();
          setExceptionInfo(list.find((x) => x.invoice_id === id) ?? null);
        } catch {
          setExceptionInfo(null);
        }
      } else {
        setExceptionInfo(null);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [id]);

  useEffect(() => {
    let live = true;
    api
      .getInvoice(id)
      .then(async (data) => {
        if (!live) return;
        setInvoice(data);
        setError(null);
        if (data.status === "needs_review") {
          try {
            const list = await api.listExceptions();
            if (live) {
              setExceptionInfo(list.find((x) => x.invoice_id === id) ?? null);
            }
          } catch {
            if (live) setExceptionInfo(null);
          }
        } else {
          setExceptionInfo(null);
        }
      })
      .catch((e) => {
        if (!live) return;
        setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      live = false;
    };
  }, [id]);

  async function handleExceptionDecision(decision: "waive" | "reject") {
    setExActing(decision);
    setExError(null);
    try {
      await api.resolveException(id, decision, exReason.trim() || undefined);
      setExReason("");
      await load();
      window.dispatchEvent(new Event("invoiceflow:changed"));
    } catch (e) {
      setExError(
        e instanceof ApiError
          ? e.detail
          : e instanceof Error
            ? e.message
            : String(e),
      );
    } finally {
      setExActing(null);
    }
  }

  if (error) {
    return (
      <div className="mx-auto max-w-[1280px]">
        <div className="mb-4">
          <Link
            href="/"
            className="micro inline-flex min-h-[32px] items-center underline decoration-rule underline-offset-4 hover:text-ink"
          >
            ← Back to register
          </Link>
        </div>
        <PaperPanel
          tone="hold"
          seal={
            <Guilloche
              rule="error"
              confidence={null}
              seed={id}
              size={96}
              tone="hold"
            />
          }
          title="Instrument could not be read"
          meta="The API returned an error for this record."
          actions={
            <button
              type="button"
              onClick={load}
              className="min-h-[32px] rounded-[3px] border border-hold px-3 py-1.5 font-ui text-[12px] font-medium text-hold hover:bg-paper"
            >
              Retry
            </button>
          }
        >
          <pre className="num whitespace-pre-wrap text-[12px] text-hold">
            {error}
          </pre>
        </PaperPanel>
      </div>
    );
  }

  if (!invoice) {
    return (
      <div className="mx-auto max-w-[1280px]">
        <PaperPanel title="Loading instrument" meta={`Reference ${shortRef(id)}`}>
          <div className="space-y-2 py-4">
            <div className="h-4 w-48 rounded-[2px] bg-ground" />
            <div className="h-4 w-full rounded-[2px] bg-ground/70" />
            <div className="h-4 w-3/4 rounded-[2px] bg-ground/70" />
          </div>
        </PaperPanel>
      </div>
    );
  }

  const primary = pickPrimaryEntry(invoice.audit_entries);
  const primaryRule = primary?.rule_fired ?? null;
  const resolvedConf =
    invoice.confidence_score !== null && invoice.confidence_score !== undefined
      ? invoice.confidence_score
      : primary?.confidence ?? null;
  const tone = sealToneForStatus(invoice.status);
  const code = sealCode(primaryRule, resolvedConf, invoice.id);
  const refLabel = slipReference(invoice.invoice_number, invoice.id);
  // One sentence for the hero: keep the more specific of the decoded rule text
  // and the agent's own reasoning instead of printing both near-identically.
  const heroTrace = resolveRuleTraceDisplay(
    primaryRule,
    primary?.reasoning ?? null,
  );
  const validationEntries = invoice.audit_entries.filter(
    (e) => e.agent_name === "validation",
  );
  const poMismatchDetected = validationEntries.some(
    (e) => e.rule_fired === "po_mismatch" || e.rule_fired === "line_item_mismatch",
  );

  return (
    <div className="mx-auto max-w-[1280px] space-y-5">
      {/* Breadcrumb-free utility bar */}
      <div className="no-print flex flex-wrap items-center justify-between gap-3">
        <Link
          href="/"
          className="micro inline-flex min-h-[32px] items-center rounded-[3px] border border-rule bg-paper px-3 py-1.5 !text-ink hover:border-structure"
        >
          ← Decision register
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => window.print()}
            className="min-h-[32px] rounded-[3px] border border-rule bg-paper px-3 py-1.5 font-mono text-[11px] uppercase tracking-[0.08em] text-ink hover:border-structure"
          >
            Print dossier
          </button>
          <a
            href={api.exportUrl(id, "json")}
            className="inline-flex min-h-[32px] items-center rounded-[3px] bg-structure px-3 py-1.5 font-mono text-[11px] uppercase tracking-[0.08em] text-structure-ink hover:opacity-90"
          >
            Export JSON
          </a>
          <a
            href={api.exportUrl(id, "pdf")}
            className="inline-flex min-h-[32px] items-center rounded-[3px] bg-structure px-3 py-1.5 font-mono text-[11px] uppercase tracking-[0.08em] text-structure-ink hover:opacity-90"
          >
            Export PDF
          </a>
        </div>
      </div>

      {/* Hero Instrument Header Block with 220px seal cell */}
      <PaperPanel
        padded={false}
        className={tone === "hold" ? "border-l-2 border-l-hold" : undefined}
      >
        <div className="grid grid-cols-1 gap-4 p-4 sm:p-6 md:grid-cols-[minmax(0,1fr)_240px] md:items-center">
          <div className="min-w-0">
            <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2">
              INSTRUMENT / {shortRef(invoice.id)}
            </p>
            <div className="mt-1.5 flex flex-wrap items-center gap-3">
              <h1 className="font-display text-[26px] font-normal leading-[1.05] text-ink sm:text-[34px] break-all">
                {refLabel}
              </h1>
              <StatusToken status={invoice.status} />
            </div>

            <p className="mt-2 text-[15px] font-medium text-ink">
              {invoice.vendor_name || "Unread document"}
            </p>

            <div className="mt-4 flex flex-wrap items-baseline gap-x-6 gap-y-2 border-y border-rule-paper py-3">
              <div>
                <p className="micro">Instrument amount</p>
                <p className="mt-1 font-display text-[34px] leading-[1.05] tabular-nums text-ink">
                  {fmtMoney(invoice.amount, invoice.currency)}
                </p>
              </div>
              <div className="min-w-0 max-w-full flex-1">
                <p className="micro mb-1">Controlling decision</p>
                <RuleTrace
                  rule={primaryRule}
                  confidence={resolvedConf}
                  reasoning={heroTrace.reasoning}
                  decode={heroTrace.decode}
                />
              </div>
            </div>
          </div>

          {/* Dedicated seal cell: never behind text */}
          <div className="flex flex-col items-center justify-center rounded-[2px] border border-rule-paper bg-ground/35 p-3">
            <Guilloche
              rule={primaryRule}
              confidence={resolvedConf}
              seed={invoice.id}
              size={220}
              tone={tone}
              focusable
              className="h-auto w-[140px] sm:w-[196px]"
            />
            <span className="num mt-1.5 text-[11px] font-medium uppercase tracking-[0.12em] text-ink-2">
              SEAL {code}
            </span>
          </div>
        </div>

        <EncodedLine
          size="md"
          tone={tone}
          sealCode={code}
          fields={[
            { label: "REF", value: shortRef(invoice.id), w: 96 },
            { label: "VENDOR", value: invoice.vendor_name || "Unread document" },
            {
              label: "AMT",
              value: fmtMoney(invoice.amount, invoice.currency),
              w: 112,
            },
            { label: "PO", value: invoice.po_number || "none", w: 100 },
            {
              label: "CONF",
              value: formatConfidenceOrVoid(resolvedConf),
              w: 76,
            },
          ]}
        />
      </PaperPanel>

      {/* Live stream while pipeline is still running */}
      {!isTerminalStatus(invoice.status) && (
        <AgentStream invoiceId={id} onComplete={() => load()} />
      )}

      {/* Encoded Pipeline Route */}
      <PaperPanel
        title="Pipeline route"
        meta="Stage-by-stage passage from intake to final disposition"
      >
        <PipelineRoute
          mode="instrument"
          status={invoice.status}
          entries={invoice.audit_entries}
        />
      </PaperPanel>

      {/* Exception triage & disposition panel when held in needs_review */}
      {invoice.status === "needs_review" && (
        <PaperPanel
          tone="hold"
          title="Exception review & disposition"
          meta={
            exceptionInfo
              ? `Requires ${exceptionInfo.requires_admin_to_waive ? "admin" : "manager+"} authority to waive · post-waive tier: ${exceptionInfo.spend_role_after_waive}`
              : "Validation hold — review failed controls before waiving or voiding"
          }
        >
          <div className="space-y-3">
            {exceptionInfo?.triage_summary && (
              <div className="rounded-[2px] border border-caution/40 bg-caution-wash px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-[10.5px] font-medium uppercase tracking-[0.08em] text-caution">
                    AI triage brief
                  </span>
                  {exceptionInfo.triage_recommended_action && (
                    <span className="num rounded-[2px] border border-caution/40 bg-paper px-1.5 py-[1px] text-[10.5px] uppercase text-ink">
                      {exceptionInfo.triage_recommended_action.replace(/_/g, " ")}
                    </span>
                  )}
                </div>
                <p className="mt-1 text-[13px] leading-[1.45] text-ink">
                  {exceptionInfo.triage_summary}
                </p>
              </div>
            )}

            {exceptionInfo && exceptionInfo.failed_rules.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="micro">Failed controls</span>
                {exceptionInfo.failed_rules.map((r) => (
                  <span
                    key={r}
                    className="num rounded-[2px] border border-hold/40 bg-hold-wash px-1.5 py-[1px] text-[11px] text-hold"
                  >
                    {r}
                  </span>
                ))}
              </div>
            )}

            {exError && (
              <p className="num text-[12px] text-hold">{exError}</p>
            )}

            {exceptionInfo?.blocked_reason && (
              <p className="font-mono text-[11.5px] text-ink-2">
                {exceptionInfo.blocked_reason}
              </p>
            )}

            <div className="no-print space-y-2">
              <div className="flex items-center justify-between gap-2">
                <label
                  htmlFor={`ex-reason-${invoice.id}`}
                  className="micro"
                >
                  Audit justification (min 10 chars to waive)
                </label>
                <span className="num text-[11px] text-ink-2">
                  {exReason.trim().length} / 10+ chars
                </span>
              </div>
              <textarea
                id={`ex-reason-${invoice.id}`}
                rows={2}
                value={exReason}
                onChange={(e) => setExReason(e.target.value)}
                disabled={exActing !== null || (exceptionInfo != null && !exceptionInfo.can_current_user_reject)}
                placeholder="Document why this control exception is being waived or rejected…"
                className="w-full rounded-[2px] border border-rule bg-paper px-3 py-2 text-[13px] text-ink placeholder:text-ink-2 disabled:opacity-50"
              />
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={
                    exActing !== null ||
                    exReason.trim().length < 10 ||
                    (exceptionInfo != null && !exceptionInfo.can_current_user_waive)
                  }
                  onClick={() => void handleExceptionDecision("waive")}
                  className="min-h-[34px] rounded-[3px] bg-structure px-3.5 py-1.5 font-ui text-[12.5px] font-medium text-structure-ink hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
                >
                  {exActing === "waive" ? "Waiving…" : "Waive exception"}
                </button>
                <button
                  type="button"
                  disabled={
                    exActing !== null ||
                    (exceptionInfo != null && !exceptionInfo.can_current_user_reject)
                  }
                  onClick={() => void handleExceptionDecision("reject")}
                  className="min-h-[34px] rounded-[3px] border border-hold bg-paper px-3.5 py-1.5 font-ui text-[12.5px] font-medium text-hold hover:bg-hold-wash disabled:cursor-not-allowed disabled:opacity-45"
                >
                  {exActing === "reject" ? "Rejecting…" : "Reject / Void"}
                </button>
              </div>
            </div>
          </div>
        </PaperPanel>
      )}

      {/* Extracted fields against source + Confirmation slip */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="flex flex-col gap-5 lg:col-span-7">
          <PaperPanel
            title="Extracted fields"
            meta={`Received ${fmtStamp(invoice.created_at)}`}
          >
            <dl className="fieldgrid">
              <Field
                label="Invoice no"
                value={
                  <span className="num">
                    {invoice.invoice_number || "—"}
                  </span>
                }
              />
              <Field
                label="Vendor"
                value={
                  invoice.vendor_name ? (
                    <Link
                      href={`/vendors?name=${encodeURIComponent(invoice.vendor_name)}`}
                      className="font-medium text-structure underline decoration-rule-paper underline-offset-4 hover:decoration-structure"
                    >
                      {invoice.vendor_name}
                    </Link>
                  ) : (
                    "Unread document"
                  )
                }
              />
              <Field
                label="Vendor mail"
                value={
                  <span className="num">{invoice.vendor_email || "—"}</span>
                }
              />
              <Field
                label="Amount"
                value={
                  <span className="num font-medium">
                    {fmtMoney(invoice.amount, invoice.currency)}
                  </span>
                }
              />
              <Field
                label="Tax"
                value={
                  <span className="num">
                    {invoice.tax_amount != null
                      ? fmtMoney(invoice.tax_amount, invoice.currency)
                      : "—"}
                  </span>
                }
              />
              <Field
                label="Currency"
                value={<span className="num">{invoice.currency}</span>}
              />
              <Field
                label="PO number"
                value={
                  invoice.po_number ? (
                    <Link
                      href={`/vendors?tab=pos&po=${encodeURIComponent(invoice.po_number)}`}
                      className="num font-medium text-structure underline decoration-rule-paper underline-offset-4 hover:decoration-structure"
                    >
                      {invoice.po_number}
                    </Link>
                  ) : (
                    <span className="num">—</span>
                  )
                }
              />
              <Field
                label="Invoice date"
                value={
                  <span className="num">{fmtDate(invoice.invoice_date)}</span>
                }
              />
              <Field
                label="Due date"
                value={<span className="num">{fmtDate(invoice.due_date)}</span>}
              />
              <Field
                label="Confidence"
                value={
                  <span className="num">
                    {formatConfidenceOrVoid(invoice.confidence_score)}
                  </span>
                }
              />
              <Field
                label="Source file"
                value={<span className="num">{invoice.file_path || "—"}</span>}
              />
            </dl>
          </PaperPanel>

          <PaperPanel
            title="Source text (OCR)"
            meta="Raw text extracted from the uploaded instrument"
            padded={false}
            className="flex min-h-0 flex-1 flex-col"
          >
            <SourceDocument
              key={invoice.id}
              id={invoice.id}
              filename={invoice.file_path}
            />
            {invoice.raw_text ? (
              <details open className="group">
                <summary className="cursor-pointer select-none px-4 py-2.5 font-mono text-[11px] uppercase tracking-[0.08em] text-ink-2 hover:text-ink">
                  Toggle raw source text ({invoice.raw_text.length} chars)
                </summary>
                <pre className="max-h-[320px] overflow-auto border-t border-rule-paper bg-ground/35 px-4 py-3 font-mono text-[12px] leading-[1.55] whitespace-pre-wrap text-ink">
                  {invoice.raw_text}
                </pre>
              </details>
            ) : (
              <p className="px-4 py-4 text-[13.5px] text-ink-2">
                No source OCR text recorded on this instrument.
              </p>
            )}
          </PaperPanel>
        </div>

        <div className="lg:col-span-5">
          <ConfirmationSlip
            invoiceId={invoice.id}
            reference={refLabel}
            status={invoice.status}
            vendor={invoice.vendor_name}
            amount={invoice.amount}
            currency={invoice.currency}
            po={invoice.po_number}
            confidence={resolvedConf}
            received={invoice.created_at}
            entries={invoice.audit_entries}
            footer={
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="micro">
                  {invoice.line_items.length} line item
                  {invoice.line_items.length === 1 ? "" : "s"}
                </span>
                {(invoice.status === "awaiting_approval" ||
                  invoice.status === "needs_review") && (
                  <Link
                    href="/approvals"
                    className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-hold underline underline-offset-4"
                  >
                    Open in approval desk →
                  </Link>
                )}
              </div>
            }
          />
        </div>
      </div>

      {/* Line items table */}
      <PaperPanel
        title="Line items"
        meta={`${invoice.line_items.length} extracted line${invoice.line_items.length === 1 ? "" : "s"}`}
        padded={false}
      >
        {invoice.line_items.length === 0 ? (
          <p className="px-4 py-5 text-[13.5px] text-ink-2">
            No line items were extracted from this document.
          </p>
        ) : (
          <div
            className="w-full overflow-x-auto"
            tabIndex={0}
            role="region"
            aria-label="Line items, scrolls horizontally"
          >
            <table className="w-full min-w-[600px] border-collapse text-left">
              <caption className="sr-only">
                Extracted invoice line items and purchase order match status
              </caption>
              <thead className="bg-paper shadow-[inset_0_-1px_0_var(--rule)]">
                <tr>
                  <th scope="col" className="micro px-4 py-2.5">
                    Description
                  </th>
                  <th scope="col" className="micro w-[80px] px-4 py-2.5 text-right">
                    Qty
                  </th>
                  <th scope="col" className="micro w-[120px] px-4 py-2.5 text-right">
                    Unit price
                  </th>
                  <th scope="col" className="micro w-[120px] px-4 py-2.5 text-right">
                    Total
                  </th>
                  <th scope="col" className="micro w-[132px] px-4 py-2.5">
                    PO match
                  </th>
                </tr>
              </thead>
              <tbody>
                {invoice.line_items.map((li) => {
                  const matched = Boolean(li.matched_po_line_id);
                  return (
                    <tr
                      key={li.id}
                      className="h-[44px] border-b border-rule-paper last:border-b-0"
                    >
                      <td className="px-4 py-2 text-[13.5px] text-ink">
                        {li.description}
                      </td>
                      <td className="num px-4 py-2 text-right text-[12.5px] text-ink-2">
                        {li.quantity}
                      </td>
                      <td className="num px-4 py-2 text-right text-[12.5px] text-ink-2">
                        {fmtMoney(li.unit_price, invoice.currency)}
                      </td>
                      <td className="num px-4 py-2 text-right text-[12.5px] font-medium text-ink">
                        {fmtMoney(li.total, invoice.currency)}
                      </td>
                      <td className="px-4 py-2">
                        {matched ? (
                          <span className="inline-flex items-center gap-1 rounded-[2px] border border-settled/40 bg-settled-wash px-1.5 py-[2px] font-mono text-[11px] uppercase tracking-[0.06em] text-settled">
                            <span aria-hidden="true">✓</span> Matched
                          </span>
                        ) : (
                          <span
                            className={`inline-flex items-center gap-1 rounded-[2px] border px-1.5 py-[2px] font-mono text-[11px] uppercase tracking-[0.06em] ${
                              poMismatchDetected
                                ? "border-hold/40 bg-hold-wash text-hold"
                                : "border-rule-paper bg-ground/60 text-ink-2"
                            }`}
                          >
                            <span aria-hidden="true">✗</span> Unmatched
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </PaperPanel>

      {/* Six Validation Checks */}
      <PaperPanel
        title="Validation controls"
        meta="Six deterministic checks run in order before approval routing"
        padded={false}
      >
        <ol className="divide-y divide-rule-paper">
          {VALIDATION_SPECS.map((spec, idx) => {
            const matches = validationEntries.filter(
              (e) => e.action === spec.action,
            );

            if (matches.length === 0) {
              return (
                <li
                  key={spec.action}
                  className="grid grid-cols-1 gap-2 px-4 py-3 sm:grid-cols-[200px_minmax(0,1fr)_auto] sm:items-center"
                >
                  <div className="flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      className="inline-flex h-5 w-5 items-center justify-center rounded-[2px] border border-rule-paper bg-ground/60 font-mono text-[11px] text-ink-2"
                    >
                      —
                    </span>
                    <div>
                      <p className="text-[13px] font-medium text-ink">
                        {spec.label}
                      </p>
                      <p className="num text-[11px] text-ink-2">
                        {String(idx + 1).padStart(2, "0")} · {spec.action}
                      </p>
                    </div>
                  </div>
                  <p className="text-[12.5px] text-ink-2">
                    Not executed on this run.
                  </p>
                  <span className="num text-[11px] text-ink-2">NOT RUN</span>
                </li>
              );
            }

            return matches.map((entry, subIdx) => {
              const outcome = classifyValidationEntry(entry);
              const symbol =
                outcome === "pass" ? "✓" : outcome === "caution" ? "!" : "✗";
              const badgeClass =
                outcome === "pass"
                  ? "border-settled bg-settled-wash text-settled"
                  : outcome === "caution"
                    ? "border-caution bg-caution-wash text-caution"
                    : "border-hold bg-hold-wash text-hold";

              return (
                <li
                  key={entry.id}
                  className="grid grid-cols-1 gap-3 px-4 py-3 sm:grid-cols-[220px_minmax(0,1fr)_auto]"
                >
                  <div className="flex items-start gap-2.5">
                    <span
                      aria-label={outcome}
                      className={`mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-[2px] border font-mono text-[11px] font-medium ${badgeClass}`}
                    >
                      {symbol}
                    </span>
                    <div className="min-w-0">
                      <p className="text-[13px] font-medium text-ink">
                        {spec.label}
                      </p>
                      <p className="num text-[11px] text-ink-2">
                        {String(idx + 1).padStart(2, "0")}
                        {matches.length > 1 ? `.${subIdx + 1}` : ""} ·{" "}
                        {spec.action}
                      </p>
                    </div>
                  </div>

                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      {entry.rule_fired && (
                        <span className="num rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[1px] text-[11px] text-ink">
                          {entry.rule_fired}
                        </span>
                      )}
                      <span className="num text-[11px] text-ink-2">
                        conf {formatConfidenceOrVoid(entry.confidence)}
                      </span>
                    </div>
                    <p className="mt-1 whitespace-pre-wrap text-[13px] leading-[1.4] text-ink">
                      {entry.reasoning || "—"}
                    </p>
                  </div>

                  <div className="num shrink-0 text-right text-[11.5px] text-ink-2">
                    {entry.duration_ms} ms
                  </div>
                </li>
              );
            });
          })}
        </ol>
      </PaperPanel>

      {/* Full Chronological Audit Register */}
      <PaperPanel
        title="Full audit register"
        meta={`${invoice.audit_entries.length} chronological entries · verbatim from audit_logs`}
        padded={false}
      >
        {invoice.audit_entries.length === 0 ? (
          <p className="px-4 py-5 text-[13.5px] text-ink-2">
            No audit entries recorded for this instrument yet.
          </p>
        ) : (
          <div
            className="w-full overflow-x-auto"
            tabIndex={0}
            role="region"
            aria-label="Full audit register, scrolls horizontally"
          >
            <table className="w-full min-w-[780px] border-collapse text-left">
              <caption className="sr-only">
                Full chronological audit trail for this invoice
              </caption>
              <thead className="bg-paper shadow-[inset_0_-1px_0_var(--rule)]">
                <tr>
                  <th scope="col" className="micro w-[44px] px-3 py-2 text-center">
                    Seal
                  </th>
                  <th scope="col" className="micro w-[96px] px-3 py-2">
                    Time
                  </th>
                  <th scope="col" className="micro w-[108px] px-3 py-2">
                    Agent
                  </th>
                  <th scope="col" className="micro w-[148px] px-3 py-2">
                    Action
                  </th>
                  <th scope="col" className="micro w-[160px] px-3 py-2">
                    Rule
                  </th>
                  <th scope="col" className="micro w-[76px] px-3 py-2 text-right">
                    Conf
                  </th>
                  <th scope="col" className="micro min-w-[240px] px-3 py-2">
                    Reasoning
                  </th>
                  <th scope="col" className="micro w-[72px] px-3 py-2 text-right">
                    Dur
                  </th>
                </tr>
              </thead>
              <tbody>
                {invoice.audit_entries.map((entry) => {
                  const conf =
                    entry.confidence != null && !Number.isNaN(entry.confidence)
                      ? entry.confidence
                      : null;
                  return (
                    <tr
                      key={entry.id}
                      className="border-b border-rule-paper align-top last:border-b-0"
                    >
                      <td className="px-3 py-2.5 text-center">
                        <div className="flex justify-center pt-0.5">
                          <Guilloche
                            rule={entry.rule_fired}
                            confidence={conf}
                            seed={`${invoice.id}:${entry.id}`}
                            size={16}
                          />
                        </div>
                      </td>
                      <td className="num whitespace-nowrap px-3 py-2.5 text-[12px] text-ink-2">
                        {fmtDateTime(entry.created_at)}
                      </td>
                      <td className="px-3 py-2.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-ink">
                        {agentLabel(entry.agent_name)}
                      </td>
                      <td className="num px-3 py-2.5 text-[12px] text-ink">
                        {entry.action}
                      </td>
                      <td className="px-3 py-2.5">
                        {entry.rule_fired ? (
                          <span className="num inline-block rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[1px] text-[11px] text-ink">
                            {entry.rule_fired}
                          </span>
                        ) : (
                          <span className="num text-[12px] text-ink-2">—</span>
                        )}
                      </td>
                      <td className="num whitespace-nowrap px-3 py-2.5 text-right text-[12px] text-ink-2">
                        {formatConfidenceOrVoid(conf)}
                      </td>
                      <td className="min-w-[240px] px-3 py-2.5 text-[13px] leading-[1.4] text-ink whitespace-pre-wrap">
                        {entry.reasoning || "—"}
                      </td>
                      <td className="num whitespace-nowrap px-3 py-2.5 text-right text-[12px] text-ink-2">
                        {entry.duration_ms} ms
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </PaperPanel>
    </div>
  );
}
