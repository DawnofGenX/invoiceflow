"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  api,
  AUTOMATION_DEFINITION_FALLBACK,
  type AuditEntry,
  type AuditSummary,
  type InvoiceSummary,
  type VendorRow,
} from "@/lib/api";
import {
  agentLabel,
  fmtDateTime,
  fmtMoney,
  fmtStamp,
  shortRef,
  statusLabel,
} from "@/lib/format";
import { Guilloche } from "@/components/Guilloche";
import { RuleToken } from "@/components/RuleTrace";
import { PaperPanel } from "@/components/PaperPanel";
import {
  formatConfidenceOrVoid,
  sealToneForStatus,
} from "@/components/decisionHelpers";

/** Instrument chooser label: short ref · trimmed vendor · amount. Native
 *  <select> cannot ellipsize, so the vendor is capped to keep the option legible
 *  inside the control; the full vendor name remains in the detail panel. */
function instrumentOptionLabel(inv: InvoiceSummary): string {
  const ref = inv.invoice_number || shortRef(inv.id);
  const vendorFull = inv.vendor_name || "Unread document";
  const vendor =
    vendorFull.length > 16 ? `${vendorFull.slice(0, 15).trimEnd()}…` : vendorFull;
  return `${ref} · ${vendor} · ${fmtMoney(inv.amount, inv.currency)}`;
}

function BillboardCell({
  label,
  value,
  sub,
  caption,
}: {
  label: string;
  value: string;
  sub?: string;
  caption?: string;
}) {
  return (
    <div className="min-w-0 px-4 py-4">
      <p className="micro">{label}</p>
      <p className="mt-2 font-display text-[36px] leading-[1.05] tabular-nums text-ink sm:text-[44px]">
        {value}
      </p>
      {sub && <p className="num mt-1.5 text-[12px] text-ink-2">{sub}</p>}
      {caption && (
        <p className="mt-1 font-mono text-[11px] leading-[1.3] text-ink-2">
          {caption}
        </p>
      )}
    </div>
  );
}

function BarRow({
  label,
  count,
  max,
  sharePct,
}: {
  label: string;
  count: number;
  max: number;
  sharePct?: string;
}) {
  const pct = max > 0 ? Math.max((count / max) * 100, count > 0 ? 3 : 0) : 0;
  return (
    <div className="grid grid-cols-[minmax(120px,190px)_minmax(0,1fr)_auto] items-center gap-3 border-b border-rule-paper px-4 py-2.5 last:border-b-0">
      <span className="num break-words text-[12px] leading-[1.3] text-ink">
        <RuleToken text={label} />
      </span>
      <span
        className="flex h-[7px] items-center"
        role="presentation"
        aria-hidden="true"
      >
        <span className="h-[7px] w-full rounded-[1px] bg-ground">
          <span
            className="block h-[7px] rounded-[1px] bg-structure"
            style={{ width: `${pct}%` }}
          />
        </span>
      </span>
      <span className="num whitespace-nowrap text-right text-[12px] text-ink-2">
        <span className="font-medium text-ink">{count}</span>
        {sharePct ? <span className="ml-2">{sharePct}</span> : null}
      </span>
    </div>
  );
}

const STATUS_MIX_COLOR: Record<string, string> = {
  paid: "bg-settled",
  payment_scheduled: "bg-settled",
  approved: "bg-settled",
  awaiting_approval: "bg-caution",
  needs_review: "bg-hold",
  rejected: "bg-void",
  error: "bg-hold",
  pending: "bg-structure",
  extracting: "bg-structure",
  validating: "bg-structure",
};

export default function TransparencyPage() {
  const [summary, setSummary] = useState<AuditSummary | null>(null);
  const [vendors, setVendors] = useState<VendorRow[]>([]);
  const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
  const [selectedInvoiceId, setSelectedInvoiceId] = useState<string>("");
  const [invoiceAudit, setInvoiceAudit] = useState<AuditEntry[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);

  const [tab, setTab] = useState<"per_invoice" | "recent">("per_invoice");
  const [agentFilter, setAgentFilter] = useState("all");
  const [ruleFilter, setRuleFilter] = useState("all");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, v, invs] = await Promise.all([
        api.auditSummary(),
        api.vendors(),
        api.listInvoices(),
      ]);
      setSummary(s);
      setVendors(v);
      setInvoices(invs);
      setSelectedInvoiceId((cur) => cur || invs[0]?.id || "");
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    let live = true;
    Promise.all([api.auditSummary(), api.vendors(), api.listInvoices()])
      .then(([s, v, invs]) => {
        if (!live) return;
        setSummary(s);
        setVendors(v);
        setInvoices(invs);
        setSelectedInvoiceId((cur) => cur || invs[0]?.id || "");
        setError(null);
      })
      .catch((e) => {
        if (live) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedInvoiceId) return;
    let live = true;
    api
      .getAudit(selectedInvoiceId)
      .then((entries) => {
        if (live) {
          setInvoiceAudit(entries);
          setAuditLoading(false);
        }
      })
      .catch(() => {
        if (live) {
          setInvoiceAudit([]);
          setAuditLoading(false);
        }
      });
    return () => {
      live = false;
    };
  }, [selectedInvoiceId]);

  const selectedInvoice = useMemo(
    () => invoices.find((i) => i.id === selectedInvoiceId) ?? null,
    [invoices, selectedInvoiceId],
  );

  const filteredInvoiceAudit = useMemo(() => {
    return invoiceAudit.filter((e) => {
      if (agentFilter !== "all" && e.agent_name !== agentFilter) return false;
      if (ruleFilter !== "all" && e.rule_fired !== ruleFilter) return false;
      return true;
    });
  }, [invoiceAudit, agentFilter, ruleFilter]);

  const filteredRecent = useMemo(() => {
    return (summary?.recent ?? []).filter((d) => {
      if (agentFilter !== "all" && d.agent !== agentFilter) return false;
      if (ruleFilter !== "all" && d.rule_fired !== ruleFilter) return false;
      return true;
    });
  }, [summary, agentFilter, ruleFilter]);

  const availableAgents = useMemo(() => {
    const seen = new Set<string>(["human", ...Object.keys(summary?.by_agent ?? {})]);
    invoiceAudit.forEach((e) => seen.add(e.agent_name));
    return ["all", ...Array.from(seen).sort()];
  }, [summary, invoiceAudit]);

  const availableRules = useMemo(() => {
    const seen = new Set<string>(
      (summary?.rules_fired ?? []).map((r) => r.rule),
    );
    invoiceAudit.forEach((e) => {
      if (e.rule_fired) seen.add(e.rule_fired);
    });
    return ["all", ...Array.from(seen).sort()];
  }, [summary, invoiceAudit]);

  if (error) {
    return (
      <PaperPanel
        tone="hold"
        seal={
          <Guilloche
            rule="error"
            confidence={null}
            seed="audit-error"
            size={96}
            tone="hold"
          />
        }
        title="Transparency report unavailable"
        meta="The audit summary endpoint did not answer."
        actions={
          <button
            type="button"
            onClick={load}
            className="min-h-[32px] rounded-[3px] border border-hold px-3 py-1 font-ui text-[12px] font-medium text-hold hover:bg-paper"
          >
            Retry
          </button>
        }
      >
        <pre className="num whitespace-pre-wrap text-[12px] text-hold">
          {error}
        </pre>
      </PaperPanel>
    );
  }

  const maxRule = Math.max(
    1,
    ...(summary?.rules_fired.map((r) => r.count) ?? [0]),
  );
  const totalRuleCount = (summary?.rules_fired ?? []).reduce(
    (acc, r) => acc + r.count,
    0,
  );
  const maxAgent = Math.max(
    1,
    ...Object.values(summary?.by_agent ?? { _: 0 }),
  );
  const statusEntries = Object.entries(summary?.by_status ?? {}).filter(
    ([, count]) => count > 0,
  );
  const totalStatusCount = statusEntries.reduce((acc, [, c]) => acc + c, 0);

  return (
    <div className="space-y-5">
      {/* Header + print/export controls */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2">
            TRANSPARENCY REPORT / AUDIT LEDGER
          </p>
          <h1 className="mt-1 font-display text-[26px] font-normal leading-[1.15] text-ink">
            Transparency report
          </h1>
          <p className="mt-1 max-w-[68ch] text-[13.5px] text-ink-2">
            Every decision across the ledger, verbatim from the audit log:
            which agent ran, which rule fired, its confidence, and its full
            reasoning.
          </p>
        </div>

        <div className="no-print flex max-w-full flex-col items-start gap-2 sm:items-end">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => window.print()}
              className="min-h-[34px] rounded-[3px] border border-rule bg-paper px-3 py-1.5 font-mono text-[11px] uppercase tracking-[0.08em] text-ink hover:border-structure"
            >
              Print report
            </button>
            {selectedInvoiceId && (
              <>
                <a
                  href={api.exportUrl(selectedInvoiceId, "json")}
                  className="inline-flex min-h-[34px] items-center rounded-[3px] bg-structure px-3 py-1.5 font-mono text-[11px] uppercase tracking-[0.08em] text-structure-ink hover:opacity-90"
                >
                  Export JSON
                </a>
                <a
                  href={api.exportUrl(selectedInvoiceId, "pdf")}
                  className="inline-flex min-h-[34px] items-center rounded-[3px] bg-structure px-3 py-1.5 font-mono text-[11px] uppercase tracking-[0.08em] text-structure-ink hover:opacity-90"
                >
                  Export PDF
                </a>
              </>
            )}
          </div>

          <div className="flex max-w-full flex-wrap items-center gap-2 rounded-[2px] border border-rule-paper bg-paper px-3 py-2">
            <div className="mr-1 min-w-0">
              <p className="micro">Register export</p>
              <p className="text-[11.5px] text-ink-2">
                Full portfolio &amp; rules
              </p>
            </div>
            <a
              href={api.exportRegisterUrl("json")}
              className="inline-flex min-h-[32px] items-center rounded-[3px] border border-rule bg-ground/60 px-2.5 py-1 font-mono text-[11px] uppercase tracking-[0.08em] text-ink hover:border-structure"
            >
              Register JSON
            </a>
            <a
              href={api.exportRegisterUrl("pdf")}
              className="inline-flex min-h-[32px] items-center rounded-[3px] bg-structure px-2.5 py-1 font-mono text-[11px] uppercase tracking-[0.08em] text-structure-ink hover:opacity-90"
            >
              Register PDF
            </a>
          </div>
        </div>
      </div>

      {/* 44px Billboard totals in a ruled PaperPanel */}
      <PaperPanel padded={false}>
        <div className="grid grid-cols-1 divide-y divide-rule-paper sm:grid-cols-2 sm:divide-x lg:grid-cols-4 lg:divide-y-0">
          <BillboardCell
            label="Total decisions"
            value={summary ? String(summary.total_decisions) : "—"}
            sub={
              summary
                ? `${summary.decisions_per_invoice.toFixed(1)} per invoice`
                : undefined
            }
          />
          <BillboardCell
            label="Automation rate"
            value={
              summary ? `${Math.round(summary.automation_rate * 100)}%` : "—"
            }
            sub={
              summary
                ? `${summary.automated_invoices} of ${summary.total_invoices} settled automatically`
                : undefined
            }
            caption={
              summary?.automation_definition ?? AUTOMATION_DEFINITION_FALLBACK
            }
          />
          <BillboardCell
            label="Avg confidence"
            value={formatConfidenceOrVoid(summary?.avg_confidence)}
            sub={
              summary
                ? `${summary.human_review_invoices} routed to human`
                : undefined
            }
          />
          <BillboardCell
            label="Low confidence"
            value={summary ? String(summary.low_confidence_count) : "—"}
            sub={
              summary
                ? `below ${Math.round(summary.low_confidence_threshold * 100)}% threshold`
                : undefined
            }
          />
        </div>
      </PaperPanel>

      {/* Decision mix as fixed-width bar row (not donuts) */}
      <PaperPanel
        title="Decision mix"
        meta="Distribution of instruments by current status"
      >
        {totalStatusCount === 0 ? (
          <p className="text-[13.5px] text-ink-2">
            No instruments on the ledger yet.
          </p>
        ) : (
          <div className="space-y-3">
            <div
              className="flex h-4 w-full overflow-hidden rounded-[2px] border border-rule-paper bg-ground"
              role="img"
              aria-label={statusEntries
                .map(([s, c]) => `${statusLabel(s)}: ${c}`)
                .join(", ")}
            >
              {statusEntries.map(([status, count]) => {
                const widthPct = (count / totalStatusCount) * 100;
                return (
                  <div
                    key={status}
                    style={{ width: `${widthPct}%` }}
                    title={`${statusLabel(status)}: ${count}`}
                    className={`h-full border-r border-paper last:border-r-0 ${
                      STATUS_MIX_COLOR[status] ?? "bg-ink-2"
                    }`}
                  />
                );
              })}
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
              {statusEntries.map(([status, count]) => (
                <span
                  key={status}
                  className="inline-flex items-center gap-1.5 font-mono text-[11.5px] text-ink"
                >
                  <span
                    aria-hidden="true"
                    className={`inline-block h-2.5 w-2.5 rounded-[1px] ${
                      STATUS_MIX_COLOR[status] ?? "bg-ink-2"
                    }`}
                  />
                  <span className="uppercase tracking-[0.06em] text-ink-2">
                    {statusLabel(status)}
                  </span>
                  <span className="font-medium text-ink">{count}</span>
                </span>
              ))}
            </div>
          </div>
        )}
      </PaperPanel>

      {/* Rule table + Decisions by agent */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <PaperPanel
          title="Rules that fired"
          meta="Verbatim rule tokens counted across audit_logs (count & share)"
          padded={false}
        >
          {(summary?.rules_fired ?? []).length === 0 ? (
            <p className="px-4 py-5 text-[13.5px] text-ink-2">
              No rules have fired yet.
            </p>
          ) : (
            <div>
              {(summary?.rules_fired ?? []).map((r) => {
                const share =
                  totalRuleCount > 0
                    ? `${Math.round((r.count / totalRuleCount) * 100)}%`
                    : undefined;
                return (
                  <BarRow
                    key={r.rule}
                    label={r.rule}
                    count={r.count}
                    max={maxRule}
                    sharePct={share}
                  />
                );
              })}
            </div>
          )}
        </PaperPanel>

        <PaperPanel
          title="Decisions by agent"
          meta="Audit entries written per pipeline stage"
          padded={false}
        >
          {Object.keys(summary?.by_agent ?? {}).length === 0 ? (
            <p className="px-4 py-5 text-[13.5px] text-ink-2">
              No agent activity recorded yet.
            </p>
          ) : (
            <div>
              {Object.entries(summary?.by_agent ?? {}).map(([agent, count]) => (
                <BarRow
                  key={agent}
                  label={agentLabel(agent)}
                  count={count}
                  max={maxAgent}
                />
              ))}
            </div>
          )}
        </PaperPanel>
      </div>

      {/* Transparency trail: per-invoice chronological + recent across book */}
      <PaperPanel
        title="Audit trail"
        meta="Full chronological reasoning — selectable text, never truncated"
        padded={false}
        actions={
          <div
            role="tablist"
            aria-label="Audit trail view"
            className="no-print inline-flex rounded-[2px] border border-rule bg-ground p-0.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={tab === "per_invoice"}
              onClick={() => setTab("per_invoice")}
              className={`min-h-[28px] rounded-[2px] px-2.5 font-mono text-[11px] uppercase tracking-[0.06em] ${
                tab === "per_invoice"
                  ? "bg-paper font-medium text-ink"
                  : "text-ink-2 hover:text-ink"
              }`}
            >
              Per-invoice
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "recent"}
              onClick={() => setTab("recent")}
              className={`min-h-[28px] rounded-[2px] px-2.5 font-mono text-[11px] uppercase tracking-[0.06em] ${
                tab === "recent"
                  ? "bg-paper font-medium text-ink"
                  : "text-ink-2 hover:text-ink"
              }`}
            >
              Recent book
            </button>
          </div>
        }
      >
        {/* Filter controls */}
        <div className="no-print flex flex-wrap items-center gap-2 border-b border-rule-paper bg-ground/40 px-4 py-2.5">
          {tab === "per_invoice" && (
            <div className="flex w-full min-w-0 flex-col items-stretch gap-1 sm:w-auto sm:flex-row sm:items-center sm:gap-2 sm:flex-initial">
              <label htmlFor="audit-invoice-select" className="micro shrink-0">
                Instrument
              </label>
              <select
                id="audit-invoice-select"
                value={selectedInvoiceId}
                onChange={(e) => {
                  setAuditLoading(true);
                  setSelectedInvoiceId(e.target.value);
                }}
                className="h-[32px] w-full min-w-[180px] flex-1 rounded-[2px] border border-rule bg-paper pl-2 pr-7 text-[12.5px] text-ink sm:w-auto sm:min-w-0 sm:max-w-[340px]"
              >
                {invoices.length === 0 ? (
                  <option value="">No invoices available</option>
                ) : (
                  invoices.map((inv) => (
                    <option key={inv.id} value={inv.id}>
                      {instrumentOptionLabel(inv)}
                    </option>
                  ))
                )}
              </select>
            </div>
          )}

          <div className="flex items-center gap-2">
            <label htmlFor="audit-agent-filter" className="micro">
              Agent
            </label>
            <select
              id="audit-agent-filter"
              value={agentFilter}
              onChange={(e) => setAgentFilter(e.target.value)}
              className="h-[32px] rounded-[2px] border border-rule bg-paper px-2 text-[12.5px] text-ink"
            >
              {availableAgents.map((a) => (
                <option key={a} value={a}>
                  {a === "all" ? "All agents" : agentLabel(a)}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="audit-rule-filter" className="micro">
              Rule
            </label>
            <select
              id="audit-rule-filter"
              value={ruleFilter}
              onChange={(e) => setRuleFilter(e.target.value)}
              className="h-[32px] max-w-[180px] rounded-[2px] border border-rule bg-paper px-2 font-mono text-[12px] text-ink"
            >
              {availableRules.map((r) => (
                <option key={r} value={r}>
                  {r === "all" ? "All rules" : r}
                </option>
              ))}
            </select>
          </div>

          {selectedInvoice && tab === "per_invoice" && (
            <Link
              href={`/invoices/${selectedInvoice.id}`}
              className="ml-auto font-mono text-[11px] uppercase tracking-[0.08em] text-structure underline underline-offset-4"
            >
              Open dossier →
            </Link>
          )}
        </div>

        {tab === "per_invoice" ? (
          auditLoading ? (
            <p className="px-4 py-6 text-[13.5px] text-ink-2">
              Loading chronological entries…
            </p>
          ) : filteredInvoiceAudit.length === 0 ? (
            <p className="px-4 py-6 text-[13.5px] text-ink-2">
              {invoices.length === 0
                ? "No invoices recorded yet. Send an invoice through intake to start the trail."
                : "No audit entries match the current filter for this instrument."}
            </p>
          ) : (
            <ol className="divide-y divide-rule-paper">
              {filteredInvoiceAudit.map((entry, idx) => {
                const conf =
                  entry.confidence != null && !Number.isNaN(entry.confidence)
                    ? entry.confidence
                    : null;
                return (
                  <li key={entry.id} className="px-4 py-3">
                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                      <span className="num text-[11px] text-ink-2">
                        {String(idx + 1).padStart(2, "0")}
                      </span>
                      <Guilloche
                        rule={entry.rule_fired}
                        confidence={conf}
                        seed={`${selectedInvoiceId}:${entry.id}`}
                        size={16}
                        tone={
                          selectedInvoice
                            ? sealToneForStatus(selectedInvoice.status)
                            : "structure"
                        }
                      />
                      <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-ink">
                        {agentLabel(entry.agent_name)}
                      </span>
                      <span className="num text-[12px] text-ink">
                        {entry.action}
                      </span>
                      {entry.rule_fired ? (
                        <span className="num rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[1px] text-[11px] text-ink">
                          {entry.rule_fired}
                        </span>
                      ) : (
                        <span className="num text-[11px] text-ink-2">
                          no_rule
                        </span>
                      )}
                      <span className="num ml-auto whitespace-nowrap text-[11.5px] text-ink-2">
                        {formatConfidenceOrVoid(conf)} · {entry.duration_ms} ms
                        · {fmtDateTime(entry.created_at)}
                      </span>
                    </div>
                    <p className="mt-1.5 whitespace-pre-wrap text-[13.5px] leading-[1.45] text-ink">
                      {entry.reasoning || "—"}
                    </p>
                  </li>
                );
              })}
            </ol>
          )
        ) : filteredRecent.length === 0 ? (
          <p className="px-4 py-6 text-[13.5px] text-ink-2">
            No recent decisions match the current filter.
          </p>
        ) : (
          <ol className="divide-y divide-rule-paper">
            {filteredRecent.map((d) => {
              const conf =
                d.confidence != null && !Number.isNaN(d.confidence)
                  ? d.confidence
                  : null;
              return (
                <li key={d.id} className="px-4 py-3">
                  <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                    <Guilloche
                      rule={d.rule_fired}
                      confidence={conf}
                      seed={`${d.invoice_id}:${d.id}`}
                      size={16}
                    />
                    <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-ink">
                      {agentLabel(d.agent)}
                    </span>
                    <span className="num text-[12px] text-ink">{d.action}</span>
                    {d.rule_fired && (
                      <span className="num rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[1px] text-[11px] text-ink">
                        {d.rule_fired}
                      </span>
                    )}
                    <span className="num ml-auto whitespace-nowrap text-[11.5px] text-ink-2">
                      {formatConfidenceOrVoid(conf)} · {d.duration_ms} ms ·{" "}
                      {fmtDateTime(d.created_at)}
                    </span>
                  </div>
                  <p className="mt-1.5 whitespace-pre-wrap text-[13.5px] leading-[1.45] text-ink">
                    {d.reasoning || "—"}
                  </p>
                  <p className="mt-1.5 text-[12px] text-ink-2">
                    <Link
                      href={`/invoices/${d.invoice_id}`}
                      className="num font-medium text-structure underline decoration-rule-paper underline-offset-4 hover:decoration-structure"
                    >
                      {d.invoice_number || shortRef(d.invoice_id)}
                    </Link>
                    {" · "}
                    <span>{d.vendor_name || "Unread document"}</span>
                  </p>
                </li>
              );
            })}
          </ol>
        )}
      </PaperPanel>

      {/* Vendors table */}
      <PaperPanel
        title="Vendor baseline"
        meta="Suppliers without prior settled history automatically trigger manual verification"
        padded={false}
      >
        <div
          className="w-full overflow-x-auto"
          tabIndex={0}
          role="region"
          aria-label="Vendor baseline, scrolls horizontally"
        >
          <table className="w-full min-w-[660px] border-collapse text-left">
            <caption className="sr-only">
              Vendor ledger with invoice count, settled count, value, and history status
            </caption>
            <thead className="bg-paper shadow-[inset_0_-1px_0_var(--rule)]">
              <tr>
                <th scope="col" className="micro px-4 py-2.5">
                  Vendor
                </th>
                <th scope="col" className="micro px-4 py-2.5 text-right">
                  Invoices
                </th>
                <th scope="col" className="micro px-4 py-2.5 text-right">
                  Settled
                </th>
                <th scope="col" className="micro px-4 py-2.5 text-right">
                  Avg conf
                </th>
                <th scope="col" className="micro px-4 py-2.5 text-right">
                  Value
                </th>
                <th scope="col" className="micro px-4 py-2.5 text-right">
                  Last seen
                </th>
                <th scope="col" className="micro px-4 py-2.5">
                  History
                </th>
              </tr>
            </thead>
            <tbody>
              {vendors.map((v) => (
                <tr
                  key={v.vendor_name}
                  className="h-[44px] border-b border-rule-paper last:border-b-0"
                >
                  <td className="px-4 py-2 text-[13.5px] font-medium text-ink">
                    {v.vendor_name}
                  </td>
                  <td className="num px-4 py-2 text-right text-[12px] text-ink-2">
                    {v.invoice_count}
                  </td>
                  <td className="num px-4 py-2 text-right text-[12px] text-ink-2">
                    {v.settled_count}
                  </td>
                  <td className="num px-4 py-2 text-right text-[12px] text-ink-2">
                    {formatConfidenceOrVoid(v.avg_confidence)}
                  </td>
                  <td className="num px-4 py-2 text-right text-[12.5px] font-medium text-ink">
                    {fmtMoney(v.total_amount)}
                  </td>
                  <td className="num px-4 py-2 text-right text-[12px] text-ink-2">
                    {v.last_seen ? fmtStamp(v.last_seen) : "—"}
                  </td>
                  <td className="px-4 py-2">
                    <span
                      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-[2px] border px-1.5 py-[2px] font-mono text-[11px] uppercase tracking-[0.06em] ${
                        v.has_history
                          ? "border-settled bg-settled-wash text-settled"
                          : "border-hold bg-hold-wash text-hold"
                      }`}
                    >
                      <span
                        aria-hidden="true"
                        className="h-[5px] w-[5px] rounded-[999px] bg-current"
                      />
                      {v.has_history ? "ESTABLISHED" : "NEW — VERIFY"}
                    </span>
                  </td>
                </tr>
              ))}
              {vendors.length === 0 && (
                <tr>
                  <td
                    colSpan={7}
                    className="px-4 py-8 text-center text-[13.5px] text-ink-2"
                  >
                    No vendors on the ledger yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </PaperPanel>
    </div>
  );
}
