"use client";

import {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  api,
  ApiError,
  type VendorDetail,
  type VendorRow,
} from "@/lib/api";
import {
  fmtDate,
  fmtMoney,
  fmtStamp,
  shortRef,
} from "@/lib/format";
import { EncodedLine } from "@/components/EncodedLine";
import { Guilloche, sealCode } from "@/components/Guilloche";
import { PaperPanel } from "@/components/PaperPanel";
import { RuleToken } from "@/components/RuleTrace";
import { StatusToken } from "@/components/StatusToken";
import { formatConfidenceOrVoid } from "@/components/decisionHelpers";

function VendorStatusToken({ status }: { status: string }) {
  const established = status === "established";
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-[2px] border px-1.5 py-[2px] font-mono text-[11px] font-medium uppercase leading-none tracking-[0.08em] ${
        established
          ? "border-settled bg-settled-wash text-settled"
          : "border-hold bg-hold-wash text-hold"
      }`}
    >
      <span
        aria-hidden="true"
        className="h-[5px] w-[5px] rounded-[999px] bg-current"
      />
      {established ? "ESTABLISHED" : "NEW"}
    </span>
  );
}

function SummaryStat({
  label,
  value,
  sub,
}: {
  label: string;
  value: string;
  sub?: string;
}) {
  return (
    <div className="min-w-0 px-3 py-2.5">
      <p className="micro">{label}</p>
      <p className="num mt-0.5 truncate text-[14px] font-medium text-ink">
        {value}
      </p>
      {sub && (
        <p className="num mt-0.5 truncate text-[11px] text-ink-2">{sub}</p>
      )}
    </div>
  );
}

function VendorsRegisterContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const paramName = searchParams.get("name");

  const [vendors, setVendors] = useState<VendorRow[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [listError, setListError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [selectionOverride, setSelectionOverride] = useState<{
    forParam: string | null;
    name: string;
  } | null>(null);

  const [detailState, setDetailState] = useState<{
    vendor: string;
    data: VendorDetail | null;
    error: string | null;
  } | null>(null);

  const detailRef = useRef<HTMLDivElement | null>(null);

  const loadList = useCallback(async () => {
    try {
      const rows = await api.vendors();
      setVendors(rows);
      setListError(null);
      setLoaded(true);
    } catch (e) {
      setListError(e instanceof Error ? e.message : String(e));
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    let live = true;
    api
      .vendors()
      .then((rows) => {
        if (!live) return;
        setVendors(rows);
        setListError(null);
        setLoaded(true);
      })
      .catch((e) => {
        if (!live) return;
        setListError(e instanceof Error ? e.message : String(e));
        setLoaded(true);
      });
    return () => {
      live = false;
    };
  }, []);

  const filteredVendors = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return vendors;
    return vendors.filter((v) => {
      const rule = v.last_decision?.rule ?? "";
      return (
        v.vendor_name.toLowerCase().includes(q) ||
        rule.toLowerCase().includes(q) ||
        v.status.toLowerCase().includes(q)
      );
    });
  }, [vendors, query]);

  const selectedVendor = useMemo(() => {
    if (selectionOverride && selectionOverride.forParam === paramName) {
      return selectionOverride.name;
    }
    if (paramName) return paramName;
    return filteredVendors[0]?.vendor_name ?? vendors[0]?.vendor_name ?? null;
  }, [selectionOverride, paramName, filteredVendors, vendors]);

  useEffect(() => {
    if (!selectedVendor) return;
    let live = true;
    api
      .getVendor(selectedVendor)
      .then((data) => {
        if (!live) return;
        setDetailState({ vendor: selectedVendor, data, error: null });
      })
      .catch((e) => {
        if (!live) return;
        const msg =
          e instanceof ApiError
            ? e.detail
            : e instanceof Error
              ? e.message
              : String(e);
        setDetailState({ vendor: selectedVendor, data: null, error: msg });
      });
    return () => {
      live = false;
    };
  }, [selectedVendor]);

  function selectVendor(name: string) {
    setSelectionOverride({ forParam: paramName, name });
    router.replace(`/vendors?name=${encodeURIComponent(name)}`, {
      scroll: false,
    });
  }

  const establishedCount = useMemo(
    () => vendors.filter((v) => v.status === "established").length,
    [vendors],
  );
  const newCount = vendors.length - establishedCount;

  const detailLoading = Boolean(
    selectedVendor && detailState?.vendor !== selectedVendor,
  );
  const detail =
    selectedVendor && detailState?.vendor === selectedVendor
      ? detailState.data
      : null;
  const detailError =
    selectedVendor && detailState?.vendor === selectedVendor
      ? detailState.error
      : null;

  const totalRuleCount = useMemo(
    () =>
      (detail?.rule_counts ?? []).reduce((sum, item) => sum + item.count, 0),
    [detail],
  );

  if (listError) {
    return (
      <PaperPanel
        tone="hold"
        seal={
          <Guilloche
            rule="error"
            confidence={null}
            seed="vendors-error"
            size={96}
            tone="hold"
          />
        }
        title="Supplier register unavailable"
        meta="The vendors endpoint returned an error."
        actions={
          <button
            type="button"
            onClick={() => void loadList()}
            className="min-h-[32px] rounded-[3px] border border-hold px-3 py-1 font-ui text-[12px] font-medium text-hold hover:bg-paper"
          >
            Retry
          </button>
        }
      >
        <pre className="num whitespace-pre-wrap text-[12px] text-hold">
          {listError}
        </pre>
      </PaperPanel>
    );
  }

  return (
    <div className="space-y-5">
      {/* Header block with vendor counts */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2">
            SUPPLIER REGISTER / DERIVED VENDOR PROFILES
          </p>
          <h1 className="mt-1 font-display text-[26px] font-normal leading-[1.15] text-ink">
            Supplier register
          </h1>
          <p className="mt-1 max-w-[68ch] text-[13.5px] text-ink-2">
            Every vendor profile is derived directly from recorded invoices and
            audit entries. Suppliers without settled history require manual
            verification before payment.
          </p>
        </div>

        <PaperPanel padded={false} className="shrink-0">
          <div className="grid grid-cols-3 divide-x divide-rule-paper">
            <SummaryStat
              label="Vendors"
              value={loaded ? String(vendors.length) : "—"}
            />
            <SummaryStat
              label="Established"
              value={loaded ? String(establishedCount) : "—"}
            />
            <SummaryStat
              label="New"
              value={loaded ? String(newCount) : "—"}
            />
          </div>
        </PaperPanel>
      </div>

      {/* Main split workspace: Register list + Derived profile panel */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_500px] xl:items-start">
        {/* Left: Search + Supplier table */}
        <PaperPanel
          title="Suppliers on the ledger"
          meta={
            loaded
              ? `${filteredVendors.length} of ${vendors.length} supplier${vendors.length === 1 ? "" : "s"}`
              : "Loading supplier ledger…"
          }
          padded={false}
        >
          {/* Search toolbar */}
          <div className="flex flex-wrap items-center gap-2 border-b border-rule-paper bg-ground/40 px-4 py-2.5">
            <label htmlFor="vendor-search" className="micro shrink-0">
              Search
            </label>
            <input
              id="vendor-search"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter by vendor name, status, or last rule…"
              className="h-[32px] min-w-0 flex-1 rounded-[2px] border border-rule bg-paper px-2.5 text-[13px] text-ink placeholder:text-ink-3"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                className="min-h-[32px] shrink-0 rounded-[3px] border border-rule bg-paper px-2.5 font-mono text-[11px] uppercase tracking-[0.06em] text-ink hover:border-structure"
              >
                Clear
              </button>
            )}
          </div>

          {!loaded ? (
            <div className="space-y-2 p-4">
              <div className="h-5 w-48 rounded-[2px] bg-ground" />
              <div className="h-10 w-full rounded-[2px] bg-ground/70" />
              <div className="h-10 w-full rounded-[2px] bg-ground/70" />
            </div>
          ) : filteredVendors.length === 0 ? (
            <p className="px-4 py-8 text-center text-[13.5px] text-ink-2">
              {vendors.length === 0
                ? "No suppliers recorded on the ledger yet."
                : "No suppliers match your search filter."}
            </p>
          ) : (
            <>
              {/* Mobile (<768px): stacked card list, zero horizontal overflow */}
              <div className="divide-y divide-rule-paper md:hidden">
                {filteredVendors.map((v) => {
                  const selected = v.vendor_name === selectedVendor;
                  return (
                    <button
                      key={v.vendor_name}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => selectVendor(v.vendor_name)}
                      className={`block w-full px-3.5 py-3 text-left transition-colors duration-150 ${
                        selected
                          ? "border-l-2 border-l-structure bg-settled-wash/70"
                          : "hover:bg-ground/50"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="min-w-0 break-words text-[13.5px] font-medium text-ink">
                          {v.vendor_name}
                        </span>
                        <VendorStatusToken status={v.status} />
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-ink-2">
                        <span className="num">
                          {v.invoice_count} inv · {v.settled_count} settled
                        </span>
                        <span className="num ml-auto font-medium text-ink">
                          {fmtMoney(v.total_amount)}
                        </span>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-2">
                        <span className="num">
                          Last seen {v.last_seen ? fmtStamp(v.last_seen) : "—"}
                        </span>
                        {v.last_decision?.rule ? (
                          <span className="num rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[1px] text-ink">
                            <RuleToken text={v.last_decision.rule} />
                          </span>
                        ) : (
                          <span className="num">no_rule</span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>

              {/* Desktop / tablet (>=768px): ruled register table */}
              <div
                className="hidden w-full overflow-x-auto md:block"
                tabIndex={0}
                role="region"
                aria-label="Supplier register table"
              >
                <table className="w-full border-collapse text-left">
                  <caption className="sr-only">
                    Derived vendor register with status, invoice counts, totals, last seen, and last rule
                  </caption>
                  <thead className="bg-paper shadow-[inset_0_-1px_0_var(--rule)]">
                    <tr>
                      <th scope="col" className="micro px-3.5 py-2.5">
                        Vendor
                      </th>
                      <th scope="col" className="micro px-3 py-2.5">
                        Status
                      </th>
                      <th scope="col" className="micro px-3 py-2.5 text-right">
                        Invoices
                      </th>
                      <th scope="col" className="micro px-3 py-2.5 text-right">
                        Total
                      </th>
                      <th scope="col" className="micro px-3 py-2.5 text-right">
                        Settled
                      </th>
                      <th scope="col" className="micro px-3 py-2.5 text-right">
                        Last seen
                      </th>
                      <th scope="col" className="micro px-3.5 py-2.5">
                        Last rule
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredVendors.map((v) => {
                      const selected = v.vendor_name === selectedVendor;
                      return (
                        <tr
                          key={v.vendor_name}
                          onClick={() => selectVendor(v.vendor_name)}
                          className={`h-[48px] cursor-pointer border-b border-rule-paper last:border-b-0 transition-colors duration-150 ${
                            selected
                              ? "bg-settled-wash/70 shadow-[inset_2px_0_0_var(--structure)]"
                              : "hover:bg-ground/50"
                          }`}
                        >
                          <td className="px-3.5 py-2 text-[13.5px] font-medium text-ink">
                            <button
                              type="button"
                              aria-pressed={selected}
                              onClick={(e) => {
                                e.stopPropagation();
                                selectVendor(v.vendor_name);
                              }}
                              className="text-left hover:underline"
                            >
                              {v.vendor_name}
                            </button>
                          </td>
                          <td className="px-3 py-2">
                            <VendorStatusToken status={v.status} />
                          </td>
                          <td className="num px-3 py-2 text-right text-[12.5px] text-ink-2">
                            {v.invoice_count}
                          </td>
                          <td className="num px-3 py-2 text-right text-[12.5px] font-medium text-ink">
                            {fmtMoney(v.total_amount)}
                          </td>
                          <td className="num whitespace-nowrap px-3 py-2 text-right text-[12.5px] text-ink-2">
                            {v.settled_count} ({fmtMoney(v.settled_amount)})
                          </td>
                          <td className="num whitespace-nowrap px-3 py-2 text-right text-[12px] text-ink-2">
                            {v.last_seen ? fmtStamp(v.last_seen) : "—"}
                          </td>
                          <td className="px-3.5 py-2">
                            {v.last_decision?.rule ? (
                              <span className="num inline-block rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[1px] text-[11px] text-ink">
                                <RuleToken text={v.last_decision.rule} />
                              </span>
                            ) : (
                              <span className="num text-[11px] text-ink-2">
                                —
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </PaperPanel>

        {/* Right / Below: Derived Vendor Profile */}
        <div ref={detailRef} className="min-w-0">
          {!selectedVendor ? (
            <PaperPanel
              title="Vendor profile"
              meta="Select a supplier row to inspect derived history"
            >
              <p className="text-[13.5px] text-ink-2">
                No supplier selected.
              </p>
            </PaperPanel>
          ) : detailLoading ? (
            <PaperPanel
              title={selectedVendor}
              meta="Deriving supplier profile from ledger…"
            >
              <div className="space-y-2 py-2">
                <div className="h-4 w-3/4 rounded-[2px] bg-ground" />
                <div className="h-16 w-full rounded-[2px] bg-ground/70" />
                <div className="h-24 w-full rounded-[2px] bg-ground/70" />
              </div>
            </PaperPanel>
          ) : detailError ? (
            <PaperPanel
              tone="hold"
              seal={
                <Guilloche
                  rule="error"
                  confidence={null}
                  seed={selectedVendor}
                  size={44}
                  tone="hold"
                />
              }
              title={selectedVendor}
              meta="Derived profile unavailable"
            >
              <p className="text-[13.5px] text-hold">{detailError}</p>
            </PaperPanel>
          ) : detail ? (
            <div className="space-y-4">
              <PaperPanel
                padded={false}
                className={
                  detail.verification.required
                    ? "border-l-2 border-l-hold"
                    : undefined
                }
                seal={
                  <Guilloche
                    rule={
                      detail.last_decision?.rule ??
                      (detail.status === "established"
                        ? "auto_approve"
                        : "new_vendor")
                    }
                    confidence={detail.avg_confidence}
                    seed={detail.vendor_name}
                    size={48}
                    tone={
                      detail.verification.required ? "hold" : "structure"
                    }
                  />
                }
                title={
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-display text-[22px] font-normal leading-[1.15] text-ink">
                      {detail.vendor_name}
                    </span>
                    <VendorStatusToken status={detail.status} />
                  </div>
                }
                meta={
                  <span className="num text-[11.5px]">
                    First seen {fmtDate(detail.first_seen)} · Last seen{" "}
                    {detail.last_seen ? fmtStamp(detail.last_seen) : "—"}
                  </span>
                }
              >
                {/* Verification note when required */}
                {detail.verification.required && (
                  <div className="border-b border-hold/25 bg-hold-wash px-4 py-3">
                    <p className="micro text-hold">
                      Manual verification required
                    </p>
                    <p className="mt-1 text-[13px] leading-[1.4] text-ink">
                      {detail.verification.reason}
                    </p>
                  </div>
                )}

                {/* Totals grid */}
                <div className="grid grid-cols-2 divide-x divide-y divide-rule-paper border-b border-rule-paper sm:grid-cols-4 sm:divide-y-0">
                  <SummaryStat
                    label="Invoices"
                    value={String(detail.totals.invoice_count)}
                    sub={`${detail.rejected_count} void`}
                  />
                  <SummaryStat
                    label="Total value"
                    value={fmtMoney(detail.totals.total_amount)}
                    sub={`Avg ${fmtMoney(detail.avg_amount)}`}
                  />
                  <SummaryStat
                    label="Settled"
                    value={fmtMoney(detail.totals.settled_amount)}
                    sub={`${detail.settled_count} settled`}
                  />
                  <SummaryStat
                    label="Held"
                    value={fmtMoney(detail.totals.held_amount)}
                    sub={`${detail.held_count} held`}
                  />
                </div>

                {/* Derived metadata strip */}
                <div className="grid grid-cols-2 divide-x divide-rule-paper border-b border-rule-paper bg-ground/25">
                  <SummaryStat
                    label="Avg confidence"
                    value={formatConfidenceOrVoid(detail.avg_confidence)}
                  />
                  <SummaryStat
                    label="Last rule"
                    value={detail.last_decision?.rule ?? "—"}
                    sub={
                      detail.last_decision?.decided_at
                        ? fmtStamp(detail.last_decision.decided_at)
                        : undefined
                    }
                  />
                </div>

                <EncodedLine
                  size="sm"
                  tone={detail.verification.required ? "hold" : "structure"}
                  sealCode={sealCode(
                    detail.last_decision?.rule ?? null,
                    detail.avg_confidence,
                    detail.vendor_name,
                  )}
                  fields={[
                    {
                      label: "STATUS",
                      value: detail.status.toUpperCase(),
                    },
                    {
                      label: "SETTLED",
                      value: (
                        <span className="num whitespace-nowrap">
                          {fmtMoney(detail.totals.settled_amount)}
                        </span>
                      ),
                      w: 132,
                    },
                    {
                      label: "HELD",
                      value: (
                        <span className="num whitespace-nowrap">
                          {fmtMoney(detail.totals.held_amount)}
                        </span>
                      ),
                      w: 132,
                    },
                  ]}
                />
              </PaperPanel>

              {/* Vendor Invoices */}
              <PaperPanel
                title="Recorded invoices"
                meta={`${detail.invoices.length} instrument${detail.invoices.length === 1 ? "" : "s"} · newest first`}
                padded={false}
              >
                {detail.invoices.length === 0 ? (
                  <p className="px-4 py-5 text-[13.5px] text-ink-2">
                    No invoices recorded for this supplier.
                  </p>
                ) : (
                  <ul className="divide-y divide-rule-paper">
                    {detail.invoices.map((inv) => (
                      <li key={inv.id} className="px-4 py-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <Link
                            href={`/invoices/${inv.id}`}
                            className="num text-[13px] font-medium text-structure underline decoration-rule-paper underline-offset-4 hover:decoration-structure"
                          >
                            {inv.invoice_number || shortRef(inv.id)}
                          </Link>
                          <div className="flex items-center gap-2">
                            <StatusToken status={inv.status} />
                            <span className="num text-[13px] font-medium text-ink">
                              {fmtMoney(inv.amount)}
                            </span>
                          </div>
                        </div>
                        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-ink-2">
                          <span className="num">
                            {inv.created_at ? fmtStamp(inv.created_at) : "—"} ·
                            conf {formatConfidenceOrVoid(inv.confidence)}
                          </span>
                          {inv.primary_rule ? (
                            <span className="num rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[1px] text-[11px] text-ink">
                              <RuleToken text={inv.primary_rule} />
                            </span>
                          ) : (
                            <span className="num text-[11px] text-ink-2">
                              no_rule
                            </span>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </PaperPanel>

              {/* Rule counts (count + share; no pass rate) */}
              <PaperPanel
                title="Rules fired"
                meta="Count and share across this supplier's audit log"
                padded={false}
              >
                {detail.rule_counts.length === 0 ? (
                  <p className="px-4 py-5 text-[13.5px] text-ink-2">
                    No audit rules recorded for this supplier yet.
                  </p>
                ) : (
                  <ul className="divide-y divide-rule-paper">
                    {detail.rule_counts.map((rc) => {
                      const share =
                        totalRuleCount > 0
                          ? `${Math.round((rc.count / totalRuleCount) * 100)}%`
                          : "—";
                      return (
                        <li
                          key={rc.rule}
                          className="flex items-center justify-between gap-3 px-4 py-2.5"
                        >
                          <span className="num min-w-0 break-words text-[12px] text-ink">
                            <RuleToken text={rc.rule} />
                          </span>
                          <span className="num shrink-0 whitespace-nowrap text-[12px] text-ink-2">
                            <span className="font-medium text-ink">
                              {rc.count}
                            </span>{" "}
                            <span className="ml-1.5">{share}</span>
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </PaperPanel>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export default function VendorsPage() {
  return (
    <Suspense
      fallback={
        <PaperPanel
          title="Supplier register"
          meta="Loading derived vendor profiles…"
        >
          <div className="space-y-2 py-2">
            <div className="h-4 w-48 rounded-[2px] bg-ground" />
            <div className="h-20 w-full rounded-[2px] bg-ground/70" />
          </div>
        </PaperPanel>
      }
    >
      <VendorsRegisterContent />
    </Suspense>
  );
}
