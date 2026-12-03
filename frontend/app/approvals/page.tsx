"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  api,
  ApiError,
  type ApprovalRequest,
  type AuditEntry,
  type ExceptionItem,
  type InvoiceSummary,
} from "@/lib/api";
import {
  fmtMoney,
  fmtStamp,
  resolveRuleTraceDisplay,
  shortRef,
} from "@/lib/format";
import { EncodedLine } from "@/components/EncodedLine";
import { Guilloche, sealCode } from "@/components/Guilloche";
import { PaperPanel } from "@/components/PaperPanel";
import { RuleTrace } from "@/components/RuleTrace";
import { Lamp, StatusToken } from "@/components/StatusToken";
import {
  formatConfidenceOrVoid,
  pickPrimaryEntry,
  sealToneForStatus,
} from "@/components/decisionHelpers";

/** Piecewise-linear position on the 4-band fixed-scale ladder ($500 / $5K / $10K). */
function amountLadderPercent(amount: number): number {
  const safe = Math.max(0, amount);
  if (safe < 500) return (safe / 500) * 25;
  if (safe < 5000) return 25 + ((safe - 500) / 4500) * 25;
  if (safe < 10000) return 50 + ((safe - 5000) / 5000) * 25;
  return Math.min(97, 75 + ((safe - 10000) / 40000) * 22);
}

const LADDER_BANDS = [
  { key: "auto", label: "AUTO", range: "< $500", left: "0%" },
  { key: "manager", label: "MANAGER", range: "$500 – $4,999", left: "25%" },
  { key: "admin", label: "ADMIN", range: "$5K – $9,999", left: "50%" },
  { key: "dual", label: "DUAL", range: "≥ $10,000", left: "75%" },
] as const;

export default function ApprovalsPage() {
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [exceptions, setExceptions] = useState<ExceptionItem[]>([]);
  const [invoices, setInvoices] = useState<Record<string, InvoiceSummary>>({});
  const [auditByInvoice, setAuditByInvoice] = useState<
    Record<string, AuditEntry[]>
  >({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [exNotes, setExNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [acting, setActing] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      const [apprs, excs, invs] = await Promise.all([
        api.listApprovals(),
        api.listExceptions(),
        api.listInvoices(),
      ]);
      setApprovals(apprs);
      setExceptions(excs);
      setInvoices(Object.fromEntries(invs.map((i) => [i.id, i])));
      setError(null);
      setLoaded(true);

      const uniqueIds = Array.from(new Set(apprs.map((a) => a.invoice_id)));
      const auditResults = await Promise.all(
        uniqueIds.map(async (id) => {
          try {
            const entries = await api.getAudit(id);
            return [id, entries] as const;
          } catch {
            return [id, []] as const;
          }
        }),
      );
      setAuditByInvoice(Object.fromEntries(auditResults));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    let live = true;
    Promise.all([api.listApprovals(), api.listExceptions(), api.listInvoices()])
      .then(async ([apprs, excs, invs]) => {
        if (!live) return;
        setApprovals(apprs);
        setExceptions(excs);
        setInvoices(Object.fromEntries(invs.map((i) => [i.id, i])));
        setError(null);
        setLoaded(true);

        const uniqueIds = Array.from(new Set(apprs.map((a) => a.invoice_id)));
        const auditResults = await Promise.all(
          uniqueIds.map(async (id) => {
            try {
              const entries = await api.getAudit(id);
              return [id, entries] as const;
            } catch {
              return [id, []] as const;
            }
          }),
        );
        if (live) setAuditByInvoice(Object.fromEntries(auditResults));
      })
      .catch((e) => {
        if (!live) return;
        setError(e instanceof Error ? e.message : String(e));
        setLoaded(true);
      });
    return () => {
      live = false;
    };
  }, []);

  async function decide(id: string, decision: "approve" | "reject") {
    setActing(id);
    setError(null);
    try {
      const comment = notes[id]?.trim() || undefined;
      await api.decide(id, decision, comment);
      setNotes((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
      await load();
      window.dispatchEvent(new Event("invoiceflow:changed"));
    } catch (e) {
      setError(
        e instanceof ApiError
          ? e.detail
          : e instanceof Error
            ? e.message
            : String(e),
      );
    } finally {
      setActing(null);
    }
  }

  async function resolveException(
    invoiceId: string,
    decision: "waive" | "reject",
  ) {
    setActing(invoiceId);
    setError(null);
    try {
      const reason = exNotes[invoiceId]?.trim() || undefined;
      await api.resolveException(invoiceId, decision, reason);
      setExNotes((prev) => {
        const next = { ...prev };
        delete next[invoiceId];
        return next;
      });
      await load();
      window.dispatchEvent(new Event("invoiceflow:changed"));
    } catch (e) {
      setError(
        e instanceof ApiError
          ? e.detail
          : e instanceof Error
            ? e.message
            : String(e),
      );
    } finally {
      setActing(null);
    }
  }

  const pending = approvals.filter((a) => a.status === "pending");
  const resolved = approvals.filter((a) => a.status !== "pending");
  const totalHeld = pending.length + exceptions.length;

  return (
    <div className="mx-auto max-w-[1280px] space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2">
            AUTHORISATION QUEUE / {pending.length} APPROVAL · {exceptions.length} EXCEPTION
          </p>
          <h1 className="mt-1 font-display text-[26px] font-normal leading-[1.15] text-ink">
            Approval desk
          </h1>
          <p className="mt-1 max-w-[66ch] text-[13.5px] text-ink-2">
            Every held instrument prints the routing rule, confidence, and
            reason that stopped it. Approving schedules payment; rejecting voids
            the instrument on the record.
          </p>
        </div>

        <div className="inline-flex min-h-[34px] items-center gap-2 rounded-[2px] border border-rule bg-paper px-3 py-1.5">
          <Lamp live={totalHeld > 0} />
          <span className="micro !text-ink">
            <span className="num">{totalHeld}</span> awaiting decision
          </span>
        </div>
      </div>

      {error && (
        <PaperPanel
          tone="hold"
          title="Authorisation request failed"
          actions={
            <button
              type="button"
              onClick={load}
              className="min-h-[32px] rounded-[3px] border border-hold px-3 py-1 font-ui text-[12px] font-medium text-hold hover:bg-paper"
            >
              Reload
            </button>
          }
        >
          <p className="num text-[12px] text-hold">{error}</p>
        </PaperPanel>
      )}

      {/* Fixed-scale threshold ladder ($500 / $5K / $10K) */}
      <PaperPanel
        title="Threshold ladder"
        meta="Fixed policy bands ($500 / $5K / $10K) — all pending instruments plotted on one baseline"
      >
        <div className="space-y-2">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {LADDER_BANDS.map((b) => (
              <div
                key={b.key}
                className="rounded-[2px] border border-rule-paper bg-ground/40 px-2.5 py-1.5"
              >
                <p className="micro">{b.label}</p>
                <p className="num mt-0.5 text-[12px] text-ink">{b.range}</p>
              </div>
            ))}
          </div>

          {/* Shared baseline */}
          <div
            className="relative mt-2 h-11 w-full rounded-[2px] border border-rule-paper bg-ground/30"
            role="region"
            aria-label="Pending approval amounts plotted on policy threshold ladder"
          >
            {/* Band dividers at 25%, 50%, 75% */}
            {[25, 50, 75].map((pct) => (
              <span
                key={pct}
                aria-hidden="true"
                style={{ left: `${pct}%` }}
                className="absolute inset-y-0 w-px bg-rule"
              />
            ))}
            {/* Baseline */}
            <span
              aria-hidden="true"
              className="absolute inset-x-3 top-1/2 h-px -translate-y-1/2 bg-ink-2/50"
            />
            {/* Plotted pending amounts */}
            {pending.map((a) => {
              const inv = invoices[a.invoice_id];
              const amount = inv?.amount ?? a.invoice?.amount;
              if (amount == null) return null;
              const vendor =
                inv?.vendor_name ||
                a.invoice?.vendor_name ||
                shortRef(a.invoice_id);
              const currency = inv?.currency ?? "USD";
              const pct = amountLadderPercent(amount);
              return (
                <a
                  key={a.id}
                  href={`#approval-${a.id}`}
                  style={{ left: `${pct}%` }}
                  title={`${vendor}: ${fmtMoney(amount, currency)}`}
                  aria-label={`Jump to ${vendor}, ${fmtMoney(amount, currency)}`}
                  className="absolute top-1/2 flex h-6 w-6 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-[999px] border border-hold bg-hold-wash font-mono text-[10px] font-medium text-hold hover:bg-hold hover:text-structure-ink"
                >
                  $
                </a>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-ink-2">
            <span>$0</span>
            <span>$500</span>
            <span>$5,000</span>
            <span>$10,000+</span>
          </div>
        </div>
      </PaperPanel>

      {/* Pending queue */}
      {loaded && pending.length === 0 ? (
        <PaperPanel>
          <div className="flex flex-col items-center px-4 py-10 text-center">
            <Guilloche
              rule={null}
              confidence={null}
              seed="approvals-empty"
              size={220}
              className="h-auto w-[160px] opacity-35 sm:w-[220px]"
            />
            <h2 className="mt-3 font-display text-[22px] text-ink">
              No instruments awaiting authorisation
            </h2>
            <p className="mt-1 max-w-[54ch] text-[13.5px] text-ink-2">
              Invoices under $500 from known vendors settle automatically.
              Higher threshold bands, new vendors, and validation holds stop
              here with their routing rule and reason.
            </p>
          </div>
        </PaperPanel>
      ) : (
        <ul className="space-y-4">
          {pending.map((a) => {
            const inv = invoices[a.invoice_id];
            const entries = auditByInvoice[a.invoice_id] ?? [];
            const primary = pickPrimaryEntry(entries);
            const routedRule = primary?.rule_fired ?? null;
            const conf =
              inv?.confidence_score !== undefined &&
              inv?.confidence_score !== null
                ? inv.confidence_score
                : primary?.confidence ?? null;
            const busy = acting === a.id;
            const code = sealCode(routedRule, conf, a.invoice_id);
            const reasonText =
              a.reason || primary?.reasoning || "Routed for human review.";
            const ruleTrace = resolveRuleTraceDisplay(routedRule, reasonText);
            const vendorName =
              inv?.vendor_name || a.invoice?.vendor_name || "Unread document";
            const invoiceNumber =
              inv?.invoice_number ||
              a.invoice?.invoice_number ||
              shortRef(a.invoice_id);
            const invoiceAmount = inv?.amount ?? a.invoice?.amount ?? null;
            const invoiceCurrency = inv?.currency ?? "USD";
            const invoiceStatus =
              inv?.status ?? a.invoice?.status ?? "awaiting_approval";
            const amountDisplay =
              invoiceAmount != null
                ? fmtMoney(invoiceAmount, invoiceCurrency)
                : a.amount_threshold != null
                  ? fmtMoney(a.amount_threshold, "USD")
                  : "—";
            const showThresholdFigure =
              a.amount_threshold != null &&
              invoiceAmount != null &&
              Math.abs(a.amount_threshold - invoiceAmount) > 0.005;
            const isDualTier =
              a.required_role === "dual" ||
              (a.required_signatures != null && a.required_signatures > 1);
            const hasDualCounts =
              isDualTier &&
              a.signed_count != null &&
              a.required_signatures != null;
            const signatures = Array.isArray(a.signatures) ? a.signatures : [];
            const canDecide = a.can_current_user_decide !== false;

            return (
              <li key={a.id} id={`approval-${a.id}`}>
                <PaperPanel
                  padded={false}
                  className="border-l-2 border-l-hold"
                  seal={
                    <Guilloche
                      rule={routedRule}
                      confidence={conf}
                      seed={a.invoice_id}
                      size={40}
                      tone="hold"
                    />
                  }
                  title={
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        href={`/invoices/${a.invoice_id}`}
                        className="text-[16px] font-semibold text-ink underline decoration-rule-paper underline-offset-4 hover:decoration-structure"
                      >
                        {vendorName}
                      </Link>
                      <span className="num text-[12px] font-normal text-ink-2">
                        {invoiceNumber}
                      </span>
                    </div>
                  }
                  meta={
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="num">
                        Raised {fmtStamp(a.created_at)}
                      </span>
                      {inv?.po_number && (
                        <span className="num">PO {inv.po_number}</span>
                      )}
                      <span className="num">SEAL {code}</span>
                    </div>
                  }
                  actions={<StatusToken status={invoiceStatus} />}
                >
                  <div className="grid grid-cols-1 gap-5 p-4 lg:grid-cols-[minmax(0,1fr)_280px] lg:items-start">
                    <div className="min-w-0 space-y-3">
                      <div className="flex flex-wrap items-baseline gap-x-6 gap-y-2 border-b border-rule-paper pb-3">
                        <div>
                          <p className="micro">Amount</p>
                          <p className="mt-1 font-display text-[34px] leading-[1.05] tabular-nums text-ink">
                            {amountDisplay}
                          </p>
                        </div>
                        <div>
                          <p className="micro">Confidence</p>
                          <p className="num mt-1 text-[15px] font-medium text-ink">
                            {formatConfidenceOrVoid(conf)}
                          </p>
                        </div>
                        {a.required_role && (
                          <div>
                            <p className="micro">Required authority</p>
                            <p className="num mt-1 text-[15px] font-medium uppercase text-ink">
                              {a.required_role}
                            </p>
                          </div>
                        )}
                        {hasDualCounts && (
                          <div>
                            <p className="micro">Signatures</p>
                            <p className="num mt-1 text-[15px] font-medium text-ink">
                              {a.signed_count} of {a.required_signatures}
                            </p>
                          </div>
                        )}
                        {showThresholdFigure && a.amount_threshold != null && (
                          <div>
                            <p className="micro">Threshold figure</p>
                            <p className="num mt-1 text-[15px] text-ink-2">
                              {fmtMoney(a.amount_threshold, invoiceCurrency)}
                            </p>
                          </div>
                        )}
                      </div>

                      <div>
                        <p className="micro mb-1.5">Routing rule & reason</p>
                        <RuleTrace
                          rule={routedRule}
                          confidence={conf}
                          reasoning={ruleTrace.reasoning}
                          decode={ruleTrace.decode}
                        />
                      </div>
                    </div>

                    <div className="flex flex-col gap-2.5 rounded-[2px] border border-rule-paper bg-ground/35 p-3">
                      {hasDualCounts && (
                        <div className="flex items-center justify-between border-b border-rule-paper pb-2 font-mono text-[11px] uppercase tracking-[0.06em] text-ink-2">
                          <span>Dual signatures</span>
                          <span className="num font-medium text-ink">
                            {a.signed_count} of {a.required_signatures}
                          </span>
                        </div>
                      )}
                      <label
                        htmlFor={`note-${a.id}`}
                        className="micro"
                      >
                        Clerk decision note (optional)
                      </label>
                      <input
                        id={`note-${a.id}`}
                        type="text"
                        value={notes[a.id] ?? ""}
                        onChange={(e) =>
                          setNotes((prev) => ({
                            ...prev,
                            [a.id]: e.target.value,
                          }))
                        }
                        placeholder="Add audit note…"
                        disabled={busy || !canDecide}
                        className="min-h-[34px] rounded-[2px] border border-rule bg-paper px-2.5 py-1.5 text-[13px] text-ink placeholder:text-ink-2 disabled:cursor-not-allowed disabled:opacity-60"
                      />
                      <div className="grid grid-cols-2 gap-2 pt-1">
                        <button
                          type="button"
                          onClick={() => decide(a.id, "reject")}
                          disabled={busy || !canDecide}
                          className="min-h-[38px] rounded-[3px] border border-hold bg-paper px-3 py-2 font-ui text-[12px] font-medium text-hold transition-colors duration-150 hover:bg-hold-wash disabled:cursor-not-allowed disabled:opacity-45"
                        >
                          {busy ? "Working…" : "Reject / Void"}
                        </button>
                        <button
                          type="button"
                          onClick={() => decide(a.id, "approve")}
                          disabled={busy || !canDecide}
                          className="min-h-[38px] rounded-[3px] bg-structure px-3 py-2 font-ui text-[12px] font-medium text-structure-ink transition-opacity duration-150 hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
                        >
                          {busy ? "Stamping…" : "Approve"}
                        </button>
                      </div>
                      {!canDecide && a.blocked_reason && (
                        <p className="text-[12px] leading-[1.35] text-hold">
                          {a.blocked_reason}
                        </p>
                      )}
                      {signatures.length > 0 && (
                        <div className="border-t border-rule-paper pt-2">
                          <p className="micro mb-1.5">Recorded signatures</p>
                          <ul className="space-y-1.5">
                            {signatures.map((sig, idx) => (
                              <li
                                key={`${sig.user_id}-${sig.at}-${idx}`}
                                className="rounded-[2px] border border-rule-paper bg-paper px-2.5 py-1.5 text-[12px]"
                              >
                                <div className="flex flex-wrap items-baseline justify-between gap-1">
                                  <span className="font-medium text-ink">
                                    {sig.name}{" "}
                                    <span className="font-mono text-[10.5px] uppercase text-ink-2">
                                      ({sig.role})
                                    </span>
                                  </span>
                                  <span className="num text-[11px] text-ink-2">
                                    {fmtStamp(sig.at)}
                                  </span>
                                </div>
                                {sig.comment && (
                                  <p className="mt-0.5 text-[12px] text-ink-2">
                                    {sig.comment}
                                  </p>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      <Link
                        href={`/invoices/${a.invoice_id}`}
                        className="text-center font-mono text-[11px] uppercase tracking-[0.08em] text-structure underline underline-offset-4"
                      >
                        Inspect full dossier →
                      </Link>
                    </div>
                  </div>

                  <EncodedLine
                    tone="hold"
                    sealCode={code}
                    fields={[
                      { label: "REF", value: shortRef(a.invoice_id), w: 92 },
                      { label: "RULE", value: routedRule ?? "none" },
                      {
                        label: "CONF",
                        value: formatConfidenceOrVoid(conf),
                        w: 72,
                      },
                    ]}
                  />
                </PaperPanel>
              </li>
            );
          })}
        </ul>
      )}

      {/* Exception review queue (needs_review validation holds) */}
      {exceptions.length > 0 && (
        <PaperPanel
          tone="hold"
          title="Exception review queue"
          meta={`${exceptions.length} validation hold${exceptions.length === 1 ? "" : "s"} — waive with written justification or reject/void`}
          padded={false}
        >
          <ul className="divide-y divide-rule-paper">
            {exceptions.map((ex) => {
              const reasonVal = exNotes[ex.invoice_id] ?? "";
              const busy = acting === ex.invoice_id;
              return (
                <li key={ex.invoice_id} className="space-y-3 px-4 py-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link
                          href={`/invoices/${ex.invoice_id}`}
                          className="font-display text-[19px] text-ink underline decoration-rule-paper underline-offset-4 hover:decoration-structure"
                        >
                          {ex.vendor_name || "Unread document"}
                        </Link>
                        <StatusToken status="needs_review" />
                        <span className="num text-[11.5px] text-ink-2">
                          {ex.invoice_number || shortRef(ex.invoice_id)}
                        </span>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        {ex.failed_rules.map((r) => (
                          <span
                            key={r}
                            className="num rounded-[2px] border border-hold/40 bg-hold-wash px-1.5 py-[1px] text-[11px] text-hold"
                          >
                            {r}
                          </span>
                        ))}
                        <span className="font-mono text-[11px] uppercase tracking-[0.06em] text-ink-2">
                          · {ex.requires_admin_to_waive ? "Admin to waive" : "Manager+ to waive"} → post-waive: {ex.spend_role_after_waive}
                        </span>
                      </div>
                    </div>
                    <div className="text-right">
                      <p className="font-display text-[22px] leading-none tabular-nums text-ink">
                        {fmtMoney(ex.amount, ex.currency)}
                      </p>
                      <p className="num mt-1 text-[11px] text-ink-2">
                        {fmtStamp(ex.created_at)}
                      </p>
                    </div>
                  </div>

                  {ex.triage_summary && (
                    <div className="rounded-[2px] border border-caution/40 bg-caution-wash px-3 py-2">
                      <p className="font-mono text-[10.5px] font-medium uppercase tracking-[0.08em] text-caution">
                        AI triage brief
                        {ex.triage_recommended_action
                          ? ` · ${ex.triage_recommended_action.replace(/_/g, " ")}`
                          : ""}
                      </p>
                      <p className="mt-1 text-[13px] leading-[1.45] text-ink">
                        {ex.triage_summary}
                      </p>
                    </div>
                  )}

                  {ex.blocked_reason && (
                    <p className="font-mono text-[11.5px] text-ink-2">
                      {ex.blocked_reason}
                    </p>
                  )}

                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    <label
                      htmlFor={`ex-note-${ex.invoice_id}`}
                      className="sr-only"
                    >
                      Justification for {ex.invoice_number || ex.invoice_id}
                    </label>
                    <input
                      id={`ex-note-${ex.invoice_id}`}
                      type="text"
                      value={reasonVal}
                      disabled={busy || !ex.can_current_user_reject}
                      onChange={(e) =>
                        setExNotes((prev) => ({
                          ...prev,
                          [ex.invoice_id]: e.target.value,
                        }))
                      }
                      placeholder="Written justification (min 10 chars to waive)…"
                      className="min-h-[34px] flex-1 rounded-[2px] border border-rule bg-paper px-3 py-1.5 text-[13px] text-ink placeholder:text-ink-2 disabled:opacity-50"
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        disabled={
                          busy ||
                          !ex.can_current_user_waive ||
                          reasonVal.trim().length < 10
                        }
                        onClick={() =>
                          void resolveException(ex.invoice_id, "waive")
                        }
                        className="min-h-[34px] rounded-[3px] bg-structure px-3.5 py-1.5 font-ui text-[12.5px] font-medium text-structure-ink hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        {busy ? "Working…" : "Waive exception"}
                      </button>
                      <button
                        type="button"
                        disabled={busy || !ex.can_current_user_reject}
                        onClick={() =>
                          void resolveException(ex.invoice_id, "reject")
                        }
                        className="min-h-[34px] rounded-[3px] border border-hold bg-paper px-3.5 py-1.5 font-ui text-[12.5px] font-medium text-hold hover:bg-hold-wash disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        Reject / Void
                      </button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </PaperPanel>
      )}

      {/* Resolved approvals ledger (52px row height) */}
      {resolved.length > 0 && (
        <PaperPanel
          title="Resolved decisions"
          meta={`${resolved.length} completed authorisation${resolved.length === 1 ? "" : "s"}`}
          padded={false}
        >
          <div
            className="w-full overflow-x-auto"
            role="region"
            aria-label="Resolved decisions, scrolls horizontally"
            tabIndex={0}
          >
            <table className="w-full min-w-[780px] border-collapse text-left">
              <caption className="sr-only">
                Previously resolved approval requests
              </caption>
              <thead className="bg-paper shadow-[inset_0_-1px_0_var(--rule)]">
                <tr>
                  <th scope="col" className="micro w-[44px] px-3 py-2 text-center">
                    Seal
                  </th>
                  <th scope="col" className="micro w-[104px] px-3 py-2">
                    Ref
                  </th>
                  <th scope="col" className="micro px-3 py-2">
                    Vendor
                  </th>
                  <th scope="col" className="micro w-[124px] px-3 py-2 text-right">
                    Amount
                  </th>
                  <th scope="col" className="micro w-[120px] px-3 py-2">
                    Disposition
                  </th>
                  <th scope="col" className="micro min-w-[220px] px-3 py-2">
                    Decision
                  </th>
                  <th scope="col" className="micro w-[132px] px-3 py-2 text-right">
                    Resolved
                  </th>
                </tr>
              </thead>
              <tbody>
                {resolved.map((a) => {
                  const inv = invoices[a.invoice_id];
                  const entries = auditByInvoice[a.invoice_id] ?? [];
                  const primary = pickPrimaryEntry(entries);
                  const status = inv?.status ?? a.invoice?.status ?? a.status;
                  const vendorName =
                    inv?.vendor_name ||
                    a.invoice?.vendor_name ||
                    "Unread document";
                  const resolvedAmount = inv?.amount ?? a.invoice?.amount ?? null;
                  const resolvedCurrency = inv?.currency ?? "USD";
                  const isDualTier =
                    a.required_role === "dual" ||
                    (a.required_signatures != null && a.required_signatures > 1);
                  const hasDualCounts =
                    isDualTier &&
                    a.signed_count != null &&
                    a.required_signatures != null;
                  const signatures = Array.isArray(a.signatures)
                    ? a.signatures
                    : [];

                  return (
                    <tr
                      key={a.id}
                      className="h-[52px] border-b border-rule-paper last:border-b-0 hover:bg-ground/50"
                    >
                      <td className="px-3 py-2 text-center">
                        <div className="flex justify-center">
                          <Guilloche
                            rule={primary?.rule_fired ?? null}
                            confidence={inv?.confidence_score ?? null}
                            seed={a.invoice_id}
                            size={16}
                            tone={sealToneForStatus(status)}
                          />
                        </div>
                      </td>
                      <td className="num px-3 py-2 text-[12px] text-ink-2">
                        {shortRef(a.invoice_id)}
                      </td>
                      <td className="px-3 py-2 text-[13.5px]">
                        <Link
                          href={`/invoices/${a.invoice_id}`}
                          className="font-medium text-ink underline decoration-rule-paper underline-offset-4 hover:decoration-structure"
                        >
                          {vendorName}
                        </Link>
                      </td>
                      <td className="num px-3 py-2 text-right text-[12.5px] font-medium text-ink">
                        {resolvedAmount != null
                          ? fmtMoney(resolvedAmount, resolvedCurrency)
                          : "—"}
                      </td>
                      <td className="px-3 py-2">
                        <StatusToken status={status} />
                      </td>
                      <td className="px-3 py-2 align-top">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="num text-[12px] uppercase text-ink-2">
                            {a.status}
                          </span>
                          {hasDualCounts && (
                            <span className="num text-[11px] text-ink-2">
                              ({a.signed_count} of {a.required_signatures})
                            </span>
                          )}
                        </div>
                        {signatures.length > 0 ? (
                          <ul className="mt-1 space-y-1">
                            {signatures.map((sig, idx) => (
                              <li
                                key={`${sig.user_id}-${sig.at}-${idx}`}
                                className="text-[12px] leading-[1.3] text-ink-2"
                              >
                                <span className="font-medium text-ink">
                                  {sig.name}
                                </span>{" "}
                                <span className="font-mono text-[10.5px] uppercase">
                                  ({sig.role})
                                </span>
                                <span className="num ml-1.5 text-[11px]">
                                  {fmtStamp(sig.at)}
                                </span>
                                {sig.comment && (
                                  <span className="block text-[11.5px] text-ink-2">
                                    {sig.comment}
                                  </span>
                                )}
                              </li>
                            ))}
                          </ul>
                        ) : a.approver ? (
                          <p className="mt-1 text-[12px] text-ink-2">
                            <span className="font-medium text-ink">
                              {a.approver.name}
                            </span>{" "}
                            <span className="font-mono text-[10.5px] uppercase">
                              ({a.approver.role})
                            </span>
                          </p>
                        ) : null}
                      </td>
                      <td className="num px-3 py-2 text-right text-[12px] text-ink-2">
                        {fmtStamp(a.resolved_at ?? a.created_at)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </PaperPanel>
      )}
    </div>
  );
}
