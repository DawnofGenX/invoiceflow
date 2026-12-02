"use client";

import type { InvoiceSummary } from "@/lib/api";
import { ageLabel, fmtMoney, shortRef } from "@/lib/format";
import { Guilloche } from "@/components/Guilloche";
import { RuleTrace } from "@/components/RuleTrace";
import { Lamp, StatusToken } from "@/components/StatusToken";
import {
  formatConfidenceOrVoid,
  sealToneForStatus,
} from "@/components/decisionHelpers";

export type RegisterSortKey =
  | "created_at"
  | "invoice_number"
  | "vendor_name"
  | "amount"
  | "confidence_score";

export type RegisterSortDir = "asc" | "desc";

function SortHeader({
  label,
  sortKey,
  activeKey,
  sortDir,
  onSort,
  align = "left",
}: {
  label: string;
  sortKey: RegisterSortKey;
  activeKey?: RegisterSortKey;
  sortDir?: RegisterSortDir;
  onSort?: (key: RegisterSortKey) => void;
  align?: "left" | "right";
}) {
  if (!onSort) {
    return <span>{label}</span>;
  }
  const active = activeKey === sortKey;
  const indicator = active ? (sortDir === "asc" ? " ▲" : " ▼") : "";
  return (
    <button
      type="button"
      onClick={() => onSort(sortKey)}
      className={`inline-flex min-h-[28px] items-center gap-1 rounded-[2px] font-ui text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-2 hover:text-ink ${
        align === "right" ? "ml-auto justify-end" : "justify-start"
      }`}
    >
      <span>{label}</span>
      {indicator && (
        <span aria-hidden="true" className="font-mono text-[10px] text-structure">
          {indicator}
        </span>
      )}
    </button>
  );
}

export default function RegisterTable({
  rows,
  selectedId,
  onSelect,
  changedIds,
  rulesByInvoiceId = {},
  sortBy,
  sortDir,
  onSort,
  emptyNote = "Nothing in the register yet. Send an invoice through intake.",
}: {
  rows: InvoiceSummary[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  changedIds: Set<string>;
  rulesByInvoiceId?: Record<string, string | null>;
  sortBy?: RegisterSortKey;
  sortDir?: RegisterSortDir;
  onSort?: (key: RegisterSortKey) => void;
  emptyNote?: string;
}) {
  const ariaSort = (key: RegisterSortKey) => {
    if (!onSort || sortBy !== key) return undefined;
    return sortDir === "asc" ? "ascending" : "descending";
  };

  return (
    <div className="w-full">
      {/* Mobile (<768px): stacked card list, zero horizontal overflow */}
      <div className="divide-y divide-rule-paper md:hidden">
        {rows.length === 0 ? (
          <div className="px-4 py-10 text-center text-[12.5px] text-ink-2">
            {emptyNote}
          </div>
        ) : (
          rows.map((inv) => {
            const selected = inv.id === selectedId;
            const changed = changedIds.has(inv.id);
            const rule = rulesByInvoiceId[inv.id] ?? null;
            const tone = sealToneForStatus(inv.status);
            return (
              <button
                key={inv.id}
                type="button"
                aria-pressed={selected}
                onClick={() => onSelect(inv.id)}
                className={`flex w-full items-start gap-3 px-3 py-3 text-left transition-colors duration-150 ${
                  selected
                    ? "border-l-2 border-l-ink bg-settled-wash"
                    : changed
                      ? "row-changed hover:bg-ground/50"
                      : "hover:bg-ground/50"
                }`}
              >
                <div className="relative shrink-0 pt-0.5">
                  <Guilloche
                    rule={rule}
                    confidence={inv.confidence_score}
                    seed={inv.id}
                    size={40}
                    tone={tone}
                  />
                  {changed && !selected && (
                    <span className="absolute -right-0.5 -top-0.5">
                      <Lamp live />
                    </span>
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="truncate text-[13.5px] font-medium text-ink">
                      {inv.vendor_name || "Unread vendor"}
                    </span>
                    <span className="num shrink-0 text-[13px] font-medium text-ink">
                      {fmtMoney(inv.amount, inv.currency)}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11px] text-ink-2">
                    <span className="num">
                      {inv.invoice_number || shortRef(inv.id)}
                    </span>
                    {inv.po_number && (
                      <span className="num">{inv.po_number}</span>
                    )}
                    <span className="num ml-auto">
                      {ageLabel(inv.created_at)}
                    </span>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <RuleTrace
                        rule={rule}
                        confidence={inv.confidence_score}
                        dense
                      />
                    </div>
                    <StatusToken status={inv.status} />
                  </div>
                </div>
              </button>
            );
          })
        )}
      </div>

      {/* Tablet & Desktop (>=768px): bounded horizontal scroll inside container */}
      <div className="hidden w-full overflow-x-auto md:block">
        <table className="w-full min-w-[960px] table-fixed border-collapse text-left">
          <caption className="sr-only">
            Invoice register — one row per invoice, showing decision seal,
            reference, vendor, amount, PO, rule trace, confidence, disposition,
            and age
          </caption>
          <thead className="sticky top-0 z-10 bg-paper shadow-[inset_0_-1px_0_var(--rule)]">
            <tr>
              <th
                scope="col"
                className="w-[40px] px-2 py-2 text-center"
                aria-label="Seal"
              >
                <span className="micro">Seal</span>
              </th>
              <th
                scope="col"
                aria-sort={ariaSort("invoice_number")}
                className="micro w-[112px] px-2 py-2"
              >
                <SortHeader
                  label="Reference"
                  sortKey="invoice_number"
                  activeKey={sortBy}
                  sortDir={sortDir}
                  onSort={onSort}
                />
              </th>
              <th
                scope="col"
                aria-sort={ariaSort("vendor_name")}
                className="micro min-w-[140px] px-2 py-2"
              >
                <SortHeader
                  label="Vendor"
                  sortKey="vendor_name"
                  activeKey={sortBy}
                  sortDir={sortDir}
                  onSort={onSort}
                />
              </th>
              <th
                scope="col"
                aria-sort={ariaSort("amount")}
                className="micro w-[132px] px-2 py-2 text-right"
              >
                <SortHeader
                  label="Amount"
                  sortKey="amount"
                  activeKey={sortBy}
                  sortDir={sortDir}
                  onSort={onSort}
                  align="right"
                />
              </th>
              <th scope="col" className="micro w-[96px] px-2 py-2">
                PO
              </th>
              <th scope="col" className="micro w-[240px] px-2 py-2">
                Rule trace
              </th>
              <th
                scope="col"
                aria-sort={ariaSort("confidence_score")}
                className="micro w-[72px] px-2 py-2 text-right"
              >
                <SortHeader
                  label="Conf"
                  sortKey="confidence_score"
                  activeKey={sortBy}
                  sortDir={sortDir}
                  onSort={onSort}
                  align="right"
                />
              </th>
              <th scope="col" className="micro w-[104px] px-2 py-2">
                Disposition
              </th>
              <th
                scope="col"
                aria-sort={ariaSort("created_at")}
                className="micro w-[64px] px-2 py-2 text-right"
              >
                <SortHeader
                  label="Age"
                  sortKey="created_at"
                  activeKey={sortBy}
                  sortDir={sortDir}
                  onSort={onSort}
                  align="right"
                />
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((inv) => {
              const selected = inv.id === selectedId;
              const changed = changedIds.has(inv.id);
              const rule = rulesByInvoiceId[inv.id] ?? null;
              const tone = sealToneForStatus(inv.status);

              return (
                <tr
                  key={inv.id}
                  tabIndex={0}
                  aria-selected={selected}
                  onClick={() => onSelect(inv.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onSelect(inv.id);
                    }
                  }}
                  className={`h-[44px] cursor-pointer border-b border-rule-paper transition-colors duration-150 last:border-b-0 ${
                    selected
                      ? "border-l-2 border-l-ink bg-settled-wash"
                      : changed
                        ? "row-changed hover:bg-ground/55"
                        : "hover:bg-ground/55"
                  }`}
                >
                  <td className="px-2 py-1">
                    <div className="flex items-center justify-center gap-1">
                      <Guilloche
                        rule={rule}
                        confidence={inv.confidence_score}
                        seed={inv.id}
                        size={16}
                        tone={tone}
                      />
                      {changed && !selected && <Lamp live />}
                    </div>
                  </td>
                  <td className="num truncate px-2 py-1 text-[12px] text-ink">
                    {inv.invoice_number || shortRef(inv.id)}
                  </td>
                  <td
                    className={`truncate px-2 py-1 text-[13.5px] ${
                      inv.vendor_name ? "text-ink" : "text-ink-2"
                    }`}
                  >
                    {inv.vendor_name || "Unread document"}
                  </td>
                  <td className="num px-2 py-1 text-right text-[12.5px] font-medium text-ink">
                    {fmtMoney(inv.amount, inv.currency)}
                  </td>
                  <td className="num truncate px-2 py-1 text-[12px] text-ink-2">
                    {inv.po_number || "—"}
                  </td>
                  <td className="px-2 py-1">
                    <RuleTrace
                      rule={rule}
                      confidence={inv.confidence_score}
                      dense
                    />
                  </td>
                  <td className="num px-2 py-1 text-right text-[12px] text-ink-2">
                    {formatConfidenceOrVoid(inv.confidence_score)}
                  </td>
                  <td className="px-2 py-1">
                    <StatusToken status={inv.status} />
                  </td>
                  <td className="num px-2 py-1 text-right text-[12px] text-ink-2">
                    {ageLabel(inv.created_at)}
                  </td>
                </tr>
              );
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={9} className="px-4 py-10 text-center">
                  <p className="text-[13.5px] text-ink-2">{emptyNote}</p>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
