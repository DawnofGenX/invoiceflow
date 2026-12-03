"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  api,
  AUTOMATION_DEFINITION_FALLBACK,
  type AuditEntry,
  type DashboardStats,
  type InvoiceDetail,
  type InvoiceSummary,
} from "@/lib/api";
import { fmtMoney, fmtStamp, statusLabel } from "@/lib/format";
import ConfirmationSlip, { slipReference } from "@/components/ConfirmationSlip";
import { Guilloche } from "@/components/Guilloche";
import { PaperPanel } from "@/components/PaperPanel";
import PipelineRoute from "@/components/PipelineRoute";
import RegisterTable, {
  type RegisterSortDir,
  type RegisterSortKey,
} from "@/components/RegisterTable";
import { pickPrimaryRule } from "@/components/decisionHelpers";

function LedgerStat({
  label,
  value,
  caption,
}: {
  label: string;
  value: string;
  caption?: string;
}) {
  return (
    <div className="min-w-0 px-3 py-2">
      <p className="micro">{label}</p>
      <p className="num mt-0.5 truncate text-[13.5px] font-medium text-ink">
        {value}
      </p>
      {caption && (
        <p className="mt-0.5 font-mono text-[10.5px] leading-[1.3] text-ink-2 sm:max-w-[130px] xl:max-w-[160px]">
          {caption}
        </p>
      )}
    </div>
  );
}

export default function RegisterPage() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
  const [rulesByInvoiceId, setRulesByInvoiceId] = useState<
    Record<string, string | null>
  >({});
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [ruleFilter, setRuleFilter] = useState("all");
  const [amountMin, setAmountMin] = useState("");
  const [amountMax, setAmountMax] = useState("");
  const [heldOnly, setHeldOnly] = useState(false);

  // Sorting
  const [sortBy, setSortBy] = useState<RegisterSortKey>("created_at");
  const [sortDir, setSortDir] = useState<RegisterSortDir>("desc");

  // Selection + drawer (<1280px)
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [detail, setDetail] = useState<InvoiceDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [changed, setChanged] = useState<Set<string>>(new Set());
  const [seeding, setSeeding] = useState(false);
  const prevStatus = useRef<Map<string, string>>(new Map());

  const load = useCallback(async () => {
    try {
      const [s, invs, auditSum] = await Promise.all([
        api.dashboard(),
        api.listInvoices(),
        api.auditSummary().catch(() => null),
      ]);
      setStats(s);
      setInvoices(invs);
      setError(null);
      setLoaded(true);

      const seedRules: Record<string, string | null> = {};
      if (auditSum?.recent) {
        // Recent decisions are newest-first; keep first rule_fired seen per invoice.
        for (const d of auditSum.recent) {
          if (!(d.invoice_id in seedRules) && d.rule_fired) {
            seedRules[d.invoice_id] = d.rule_fired;
          }
        }
      }
      setRulesByInvoiceId((prev) => ({ ...seedRules, ...prev }));

      const moved = new Set<string>();
      invs.forEach((inv) => {
        const before = prevStatus.current.get(inv.id);
        if (before && before !== inv.status) moved.add(inv.id);
        prevStatus.current.set(inv.id, inv.status);
      });
      if (moved.size > 0) setChanged(moved);

      setSelectedId((cur) => cur ?? invs[0]?.id ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    let live = true;
    Promise.all([
      api.dashboard(),
      api.listInvoices(),
      api.auditSummary().catch(() => null),
    ])
      .then(([s, invs, auditSum]) => {
        if (!live) return;
        setStats(s);
        setInvoices(invs);
        setError(null);
        setLoaded(true);

        const seedRules: Record<string, string | null> = {};
        if (auditSum?.recent) {
          for (const d of auditSum.recent) {
            if (!(d.invoice_id in seedRules) && d.rule_fired) {
              seedRules[d.invoice_id] = d.rule_fired;
            }
          }
        }
        setRulesByInvoiceId((prev) => ({ ...seedRules, ...prev }));

        const moved = new Set<string>();
        invs.forEach((inv) => {
          const before = prevStatus.current.get(inv.id);
          if (before && before !== inv.status) moved.add(inv.id);
          prevStatus.current.set(inv.id, inv.status);
        });
        if (moved.size > 0) setChanged(moved);

        setSelectedId((cur) => cur ?? invs[0]?.id ?? null);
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

  // Populate primary rule tokens from audit logs in bounded batches without inventing defaults.
  useEffect(() => {
    if (invoices.length === 0) return;
    let cancelled = false;
    const targets = invoices.slice(0, 60).map((i) => i.id);

    async function hydrateRules() {
      const batchSize = 6;
      for (let i = 0; i < targets.length; i += batchSize) {
        if (cancelled) return;
        const slice = targets.slice(i, i + batchSize);
        const results = await Promise.all(
          slice.map(async (id) => {
            try {
              const entries = await api.getAudit(id);
              return [id, pickPrimaryRule(entries)] as const;
            } catch {
              return [id, null] as const;
            }
          }),
        );
        if (cancelled) return;
        setRulesByInvoiceId((prev) => {
          const next = { ...prev };
          for (const [id, rule] of results) {
            next[id] = rule;
          }
          return next;
        });
      }
    }

    hydrateRules();
    return () => {
      cancelled = true;
    };
  }, [invoices]);

  useEffect(() => {
    if (!selectedId) return;
    let live = true;
    api
      .getInvoice(selectedId)
      .then((d) => {
        if (!live) return;
        setDetail(d);
        setDetailLoading(false);
        const rule = pickPrimaryRule(d.audit_entries);
        setRulesByInvoiceId((prev) => ({ ...prev, [d.id]: rule }));
      })
      .catch(() => {
        if (live) {
          setDetail(null);
          setDetailLoading(false);
        }
      });
    return () => {
      live = false;
    };
  }, [selectedId]);

  // Close mobile/tablet drawer on Escape
  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  const statusOptions = useMemo(() => {
    const seen = new Set(invoices.map((i) => i.status));
    return ["all", ...Array.from(seen).sort()];
  }, [invoices]);

  const ruleOptions = useMemo(() => {
    const seen = new Set<string>();
    for (const val of Object.values(rulesByInvoiceId)) {
      if (val) seen.add(val);
    }
    return ["all", ...Array.from(seen).sort()];
  }, [rulesByInvoiceId]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const min = amountMin.trim() !== "" ? Number(amountMin) : null;
    const max = amountMax.trim() !== "" ? Number(amountMax) : null;

    const filtered = invoices.filter((inv) => {
      if (
        heldOnly &&
        inv.status !== "awaiting_approval" &&
        inv.status !== "needs_review"
      ) {
        return false;
      }
      if (statusFilter !== "all" && inv.status !== statusFilter) {
        return false;
      }
      if (ruleFilter !== "all" && rulesByInvoiceId[inv.id] !== ruleFilter) {
        return false;
      }
      if (min !== null && !Number.isNaN(min) && inv.amount < min) {
        return false;
      }
      if (max !== null && !Number.isNaN(max) && inv.amount > max) {
        return false;
      }
      if (needle) {
        const hay = [inv.invoice_number, inv.vendor_name, inv.po_number ?? ""]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });

    const sorted = [...filtered].sort((a, b) => {
      let cmp = 0;
      if (sortBy === "amount") {
        cmp = a.amount - b.amount;
      } else if (sortBy === "confidence_score") {
        cmp = (a.confidence_score ?? -1) - (b.confidence_score ?? -1);
      } else if (sortBy === "vendor_name") {
        cmp = (a.vendor_name || "").localeCompare(b.vendor_name || "");
      } else if (sortBy === "invoice_number") {
        cmp = (a.invoice_number || "").localeCompare(b.invoice_number || "");
      } else {
        cmp =
          new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
      }
      return sortDir === "asc" ? cmp : -cmp;
    });

    return sorted;
  }, [
    invoices,
    query,
    statusFilter,
    ruleFilter,
    amountMin,
    amountMax,
    heldOnly,
    rulesByInvoiceId,
    sortBy,
    sortDir,
  ]);

  const secondaryFilterCount =
    (statusFilter !== "all" ? 1 : 0) +
    (ruleFilter !== "all" ? 1 : 0) +
    (amountMin.trim() !== "" || amountMax.trim() !== "" ? 1 : 0) +
    (heldOnly ? 1 : 0);

  const hasActiveFilters = query.trim() !== "" || secondaryFilterCount > 0;

  function resetFilters() {
    setQuery("");
    setStatusFilter("all");
    setRuleFilter("all");
    setAmountMin("");
    setAmountMax("");
    setHeldOnly(false);
  }

  function handleSort(key: RegisterSortKey) {
    if (sortBy === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(key);
      setSortDir(key === "vendor_name" || key === "invoice_number" ? "asc" : "desc");
    }
  }

  function select(id: string) {
    if (id !== selectedId) {
      setDetailLoading(true);
    }
    setSelectedId(id);
    setDrawerOpen(true);
    setChanged((prev) => {
      if (!prev.has(id)) return prev;
      const next = new Set(prev);
      next.delete(id);
      return next;
    });
  }

  async function handleSeed() {
    setSeeding(true);
    try {
      await api.seed();
      await load();
      window.dispatchEvent(new Event("invoiceflow:changed"));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSeeding(false);
    }
  }

  if (error) {
    return (
      <div className="space-y-4">
        <PaperPanel
          tone="hold"
          seal={
            <Guilloche
              rule="error"
              confidence={null}
              seed="register-error"
              size={96}
              tone="hold"
            />
          }
          title="Decision register unavailable"
          meta="The API did not answer while reading the invoice ledger."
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

  const settled =
    (stats?.by_status.paid ?? 0) +
    (stats?.by_status.payment_scheduled ?? 0) +
    (stats?.by_status.approved ?? 0);
  const held =
    (stats?.by_status.awaiting_approval ?? 0) +
    (stats?.by_status.needs_review ?? 0);
  const voided = stats?.by_status.rejected ?? 0;
  const newest = invoices[0]?.created_at;
  const entries: AuditEntry[] = detail?.audit_entries ?? [];

  const sheetContent = detail ? (
    <ConfirmationSlip
      invoiceId={detail.id}
      reference={slipReference(detail.invoice_number, detail.id)}
      status={detail.status}
      vendor={detail.vendor_name}
      amount={detail.amount}
      currency={detail.currency}
      po={detail.po_number}
      confidence={detail.confidence_score}
      received={detail.created_at}
      entries={entries}
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="micro">
            {detail.line_items.length} line item
            {detail.line_items.length === 1 ? "" : "s"}
          </span>
          <div className="flex items-center gap-3">
            {(detail.status === "awaiting_approval" ||
              detail.status === "needs_review") && (
              <Link
                href="/approvals"
                className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-hold underline underline-offset-4"
              >
                Review hold
              </Link>
            )}
            <Link
              href={`/invoices/${detail.id}`}
              className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-structure underline underline-offset-4"
            >
              Open dossier →
            </Link>
          </div>
        </div>
      }
    />
  ) : (
    <PaperPanel
      title="Confirmation slip"
      meta={
        detailLoading
          ? "Reading instrument record…"
          : "Select an instrument row to inspect its seal and decision lines."
      }
      seal={
        <Guilloche
          rule={null}
          confidence={null}
          seed="empty-selection"
          size={40}
        />
      }
    >
      <p className="text-[13.5px] text-ink-2">
        Every settled or held decision prints its own engraved seal derived from
        its rule, confidence, and identity.
      </p>
    </PaperPanel>
  );

  return (
    <div className="space-y-4">
      {/* Page header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2">
            QUEUE / {invoices.length} INSTRUMENT{invoices.length === 1 ? "" : "S"}
          </p>
          <h1 className="mt-1 font-display text-[26px] font-normal leading-[1.15] text-ink">
            Decision register
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleSeed}
            disabled={seeding}
            className="min-h-[34px] rounded-[3px] border border-rule bg-paper px-3 py-1.5 font-ui text-[12px] font-medium text-ink transition-colors duration-150 hover:border-structure disabled:cursor-not-allowed disabled:opacity-45"
          >
            {seeding ? "Seeding…" : "Seed demo ledger"}
          </button>
          <Link
            href="/upload"
            className="inline-flex min-h-[34px] items-center rounded-[3px] bg-structure px-3.5 py-1.5 font-ui text-[12px] font-medium text-structure-ink transition-opacity duration-150 hover:opacity-90"
          >
            Intake an invoice
          </Link>
        </div>
      </div>

      {/* Ruled pipeline & aggregate ledger strip (not KPI cards) */}
      <PaperPanel padded={false}>
        <div className="grid grid-cols-1 divide-y divide-rule-paper lg:grid-cols-[minmax(0,1fr)_auto] lg:divide-x lg:divide-y-0">
          <div className="px-4 py-2.5">
            <PipelineRoute
              mode="aggregate"
              received={stats?.total_invoices ?? 0}
              settled={settled}
              held={held}
              voided={voided}
            />
          </div>
          <div className="grid grid-cols-2 divide-x divide-y divide-rule-paper sm:grid-cols-4 sm:divide-y-0">
            <LedgerStat
              label="On book"
              value={stats ? fmtMoney(stats.total_amount) : "—"}
            />
            <LedgerStat
              label="Auto-approved"
              value={stats ? String(stats.auto_approved) : "—"}
              caption={
                stats?.automation_definition ?? AUTOMATION_DEFINITION_FALLBACK
              }
            />
            <LedgerStat
              label="Held / Review"
              value={
                stats
                  ? `${stats.pending_approvals} / ${stats.needs_review}`
                  : "—"
              }
            />
            <LedgerStat
              label="Last entry"
              value={newest ? fmtStamp(newest) : "—"}
            />
          </div>
        </div>
      </PaperPanel>

      {/* Filter bar: search + expandable Filters at 390px, 40px row on --ground at md+ */}
      <div className="rounded-[2px] border border-rule bg-ground px-2.5 py-1.5">
        {/* Mobile (<768px): search always visible; remaining filters behind <details> */}
        <div className="md:hidden">
          <div className="flex items-center gap-2">
            <label htmlFor="mobile-filter-search" className="sr-only">
              Search vendor, reference or PO
            </label>
            <input
              id="mobile-filter-search"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Vendor, ref or PO"
              className="min-h-[34px] min-w-0 flex-1 rounded-[2px] border border-rule bg-paper px-2.5 py-1 text-[13px] text-ink placeholder:text-ink-2"
            />
            {hasActiveFilters && (
              <button
                type="button"
                onClick={resetFilters}
                className="min-h-[34px] shrink-0 rounded-[3px] border border-rule bg-paper px-2.5 text-[12px] font-medium text-ink"
              >
                Reset
              </button>
            )}
            <span className="num shrink-0 text-[12px] text-ink-2">
              {visible.length} of {invoices.length}
            </span>
          </div>

          <details className="group mt-2">
            <summary className="inline-flex min-h-[32px] cursor-pointer list-none items-center gap-1.5 rounded-[3px] border border-rule bg-paper px-2.5 py-1 font-ui text-[12px] font-medium text-ink hover:border-structure [&::-webkit-details-marker]:hidden">
              <svg
                width="10"
                height="10"
                viewBox="0 0 10 10"
                aria-hidden="true"
                className="shrink-0 transition-transform duration-150 group-open:rotate-90"
              >
                <path
                  d="M3 2l4 3-4 3"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.4"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
              <span>
                Filters
                {secondaryFilterCount > 0 ? ` (${secondaryFilterCount})` : ""}
              </span>
            </summary>

            <div className="mt-2 grid grid-cols-1 gap-2 border-t border-rule-paper pt-2">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label htmlFor="mobile-filter-status" className="sr-only">
                    Disposition
                  </label>
                  <select
                    id="mobile-filter-status"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    className="min-h-[34px] w-full rounded-[2px] border border-rule bg-paper px-2 text-[12.5px] text-ink"
                  >
                    {statusOptions.map((s) => (
                      <option key={s} value={s}>
                        {s === "all" ? "All dispositions" : statusLabel(s)}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="mobile-filter-rule" className="sr-only">
                    Rule fired
                  </label>
                  <select
                    id="mobile-filter-rule"
                    value={ruleFilter}
                    onChange={(e) => setRuleFilter(e.target.value)}
                    className="min-h-[34px] w-full rounded-[2px] border border-rule bg-paper px-2 font-mono text-[12px] text-ink"
                  >
                    {ruleOptions.map((r) => (
                      <option key={r} value={r}>
                        {r === "all" ? "All rules" : r}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="flex min-w-0 flex-1 items-center gap-1">
                  <label htmlFor="mobile-filter-min" className="sr-only">
                    Minimum amount
                  </label>
                  <input
                    id="mobile-filter-min"
                    type="number"
                    inputMode="decimal"
                    value={amountMin}
                    onChange={(e) => setAmountMin(e.target.value)}
                    placeholder="Min $"
                    className="num min-h-[34px] w-full min-w-0 rounded-[2px] border border-rule bg-paper px-2 text-[12px] text-ink placeholder:text-ink-2"
                  />
                  <span className="text-[12px] text-ink-2" aria-hidden="true">
                    –
                  </span>
                  <label htmlFor="mobile-filter-max" className="sr-only">
                    Maximum amount
                  </label>
                  <input
                    id="mobile-filter-max"
                    type="number"
                    inputMode="decimal"
                    value={amountMax}
                    onChange={(e) => setAmountMax(e.target.value)}
                    placeholder="Max $"
                    className="num min-h-[34px] w-full min-w-0 rounded-[2px] border border-rule bg-paper px-2 text-[12px] text-ink placeholder:text-ink-2"
                  />
                </div>

                <button
                  type="button"
                  aria-pressed={heldOnly}
                  onClick={() => setHeldOnly((h) => !h)}
                  className={`min-h-[34px] shrink-0 rounded-[3px] border px-2.5 font-mono text-[11px] uppercase tracking-[0.06em] transition-colors duration-150 ${
                    heldOnly
                      ? "border-hold bg-hold-wash text-hold"
                      : "border-rule bg-paper text-ink-2 hover:text-ink"
                  }`}
                >
                  Held only
                </button>
              </div>
            </div>
          </details>
        </div>

        {/* Tablet/Desktop filter row */}
        <div className="hidden min-h-[32px] flex-wrap items-center gap-2 md:flex">
          <label htmlFor="filter-status" className="sr-only">
            Disposition
          </label>
          <select
            id="filter-status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-[32px] rounded-[2px] border border-rule bg-paper px-2 text-[12.5px] text-ink"
          >
            {statusOptions.map((s) => (
              <option key={s} value={s}>
                {s === "all" ? "All dispositions" : statusLabel(s)}
              </option>
            ))}
          </select>

          <label htmlFor="filter-rule" className="sr-only">
            Rule fired
          </label>
          <select
            id="filter-rule"
            value={ruleFilter}
            onChange={(e) => setRuleFilter(e.target.value)}
            className="h-[32px] max-w-[180px] rounded-[2px] border border-rule bg-paper px-2 font-mono text-[12px] text-ink"
          >
            {ruleOptions.map((r) => (
              <option key={r} value={r}>
                {r === "all" ? "All rules" : r}
              </option>
            ))}
          </select>

          <label htmlFor="filter-search" className="sr-only">
            Search vendor, reference or PO
          </label>
          <input
            id="filter-search"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Vendor, ref or PO"
            className="h-[32px] w-44 rounded-[2px] border border-rule bg-paper px-2.5 text-[12.5px] text-ink placeholder:text-ink-2"
          />

          <div className="flex items-center gap-1">
            <label htmlFor="filter-min" className="sr-only">
              Minimum amount
            </label>
            <input
              id="filter-min"
              type="number"
              inputMode="decimal"
              value={amountMin}
              onChange={(e) => setAmountMin(e.target.value)}
              placeholder="Min $"
              className="num h-[32px] w-20 rounded-[2px] border border-rule bg-paper px-2 text-[12px] text-ink placeholder:text-ink-2"
            />
            <span className="text-[12px] text-ink-2" aria-hidden="true">
              –
            </span>
            <label htmlFor="filter-max" className="sr-only">
              Maximum amount
            </label>
            <input
              id="filter-max"
              type="number"
              inputMode="decimal"
              value={amountMax}
              onChange={(e) => setAmountMax(e.target.value)}
              placeholder="Max $"
              className="num h-[32px] w-20 rounded-[2px] border border-rule bg-paper px-2 text-[12px] text-ink placeholder:text-ink-2"
            />
          </div>

          <button
            type="button"
            aria-pressed={heldOnly}
            onClick={() => setHeldOnly((h) => !h)}
            className={`h-[32px] rounded-[3px] border px-2.5 font-mono text-[11px] uppercase tracking-[0.06em] transition-colors duration-150 ${
              heldOnly
                ? "border-hold bg-hold-wash text-hold"
                : "border-rule bg-paper text-ink-2 hover:text-ink"
            }`}
          >
            Held only
          </button>

          {hasActiveFilters && (
            <button
              type="button"
              onClick={resetFilters}
              className="h-[32px] rounded-[3px] border border-rule bg-paper px-2.5 text-[12px] font-medium text-ink hover:border-structure"
            >
              Reset
            </button>
          )}

          <span className="num ml-auto text-[12px] text-ink-2">
            {visible.length} of {invoices.length}
          </span>
        </div>
      </div>

      {/* Main 2-column register + sticky 420px sheet (>=1280px) */}
      <div className="grid grid-cols-1 items-stretch gap-4 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="min-w-0">
          {loaded && invoices.length === 0 ? (
            <PaperPanel className="h-full">
              <div className="flex flex-col items-center px-4 py-10 text-center">
                <Guilloche
                  rule={null}
                  confidence={null}
                  seed="empty-ledger"
                  size={220}
                  className="h-auto w-[160px] opacity-40 sm:w-[220px]"
                />
                <h2 className="mt-3 font-display text-[22px] text-ink">
                  No instruments in the register
                </h2>
                <p className="mt-1 max-w-[46ch] text-[13.5px] text-ink-2">
                  Seed the three demo invoices and purchase orders, or send a
                  PDF or image through intake to print the first sealed record.
                </p>
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  <button
                    type="button"
                    onClick={handleSeed}
                    disabled={seeding}
                    className="min-h-[34px] rounded-[3px] border border-rule bg-paper px-3.5 py-1.5 text-[12.5px] font-medium text-ink hover:border-structure"
                  >
                    {seeding ? "Seeding…" : "Seed demo ledger"}
                  </button>
                  <Link
                    href="/upload"
                    className="inline-flex min-h-[34px] items-center rounded-[3px] bg-structure px-3.5 py-1.5 text-[12.5px] font-medium text-structure-ink"
                  >
                    Intake an invoice
                  </Link>
                </div>
              </div>
            </PaperPanel>
          ) : loaded && visible.length === 0 ? (
            <PaperPanel className="h-full">
              <div className="flex flex-col items-center px-4 py-10 text-center">
                <Guilloche
                  rule={null}
                  confidence={null}
                  seed="empty-filter"
                  size={220}
                  className="h-auto w-[160px] opacity-35 sm:w-[220px]"
                />
                <h2 className="mt-3 font-display text-[22px] text-ink">
                  No instrument matches this filter
                </h2>
                <p className="mt-1 text-[13.5px] text-ink-2">
                  Adjust the disposition, rule, vendor query, or amount range.
                </p>
                <button
                  type="button"
                  onClick={resetFilters}
                  className="mt-4 min-h-[34px] rounded-[3px] bg-structure px-4 py-1.5 text-[12.5px] font-medium text-structure-ink"
                >
                  Reset filters
                </button>
              </div>
            </PaperPanel>
          ) : (
            <PaperPanel padded={false} className="h-full">
              <RegisterTable
                rows={visible}
                selectedId={selectedId}
                onSelect={select}
                changedIds={changed}
                rulesByInvoiceId={rulesByInvoiceId}
                sortBy={sortBy}
                sortDir={sortDir}
                onSort={handleSort}
              />
            </PaperPanel>
          )}
        </div>

        {/* Sticky 420px inspector on >=1280px */}
        <aside
          aria-label="Selected invoice sheet"
          className="hidden xl:sticky xl:top-[112px] xl:block xl:self-start xl:max-h-[calc(100dvh-132px)] xl:overflow-y-auto"
        >
          {sheetContent}
        </aside>
      </div>

      {/* Bottom drawer under 1280px */}
      {drawerOpen && selectedId && (
        <div
          className="fixed inset-0 z-50 flex flex-col justify-end bg-ink/35 xl:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Selected instrument confirmation slip"
          onClick={(e) => {
            if (e.target === e.currentTarget) setDrawerOpen(false);
          }}
        >
          <div className="max-h-[90dvh] w-full overflow-y-auto rounded-t-[2px] border-t border-rule bg-ground p-3 sm:p-4">
            <div className="mb-2 flex items-center justify-between">
              <span className="micro">Selected instrument</span>
              <button
                type="button"
                onClick={() => setDrawerOpen(false)}
                className="min-h-[32px] rounded-[3px] border border-rule bg-paper px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em] text-ink"
              >
                Close
              </button>
            </div>
            {sheetContent}
          </div>
        </div>
      )}
    </div>
  );
}
