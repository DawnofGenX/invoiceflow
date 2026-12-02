import type { ReactNode } from "react";
import type { AuditEntry } from "@/lib/api";
import {
  agentLabel,
  fmtDateTime,
  fmtMoney,
  fmtStamp,
  resolveRuleTraceDisplay,
  shortRef,
} from "@/lib/format";
import { EncodedLine } from "@/components/EncodedLine";
import { Guilloche, sealCode } from "@/components/Guilloche";
import { PaperPanel } from "@/components/PaperPanel";
import { RuleTrace } from "@/components/RuleTrace";
import { StatusToken } from "@/components/StatusToken";
import {
  formatConfidenceOrVoid,
  pickPrimaryEntry,
  sealToneForStatus,
} from "@/components/decisionHelpers";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="micro self-center">{label}</dt>
      <dd className="text-[12.5px] text-ink">{children}</dd>
    </>
  );
}

/** One printed decision line: index, time, agent, action, rule, confidence, full reasoning. */
export function DecisionLine({
  entry,
  index,
  href,
  seedPrefix,
}: {
  entry: AuditEntry;
  index: number;
  href?: string;
  seedPrefix?: string;
}) {
  const conf =
    entry.confidence != null && !Number.isNaN(entry.confidence)
      ? entry.confidence
      : null;

  const content = (
    <>
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
        <span className="num text-[11px] text-ink-2">
          {String(index + 1).padStart(2, "0")}
        </span>
        <Guilloche
          rule={entry.rule_fired}
          confidence={conf}
          seed={`${seedPrefix ?? "entry"}:${entry.id}`}
          size={16}
        />
        <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-ink">
          {agentLabel(entry.agent_name)}
        </span>
        <span className="num text-[11.5px] text-ink-2">{entry.action}</span>
        {entry.rule_fired && (
          <span className="num rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[1px] text-[11px] text-ink">
            {entry.rule_fired}
          </span>
        )}
        <span className="num ml-auto whitespace-nowrap text-[11px] text-ink-2">
          {formatConfidenceOrVoid(conf)} · {entry.duration_ms} ms ·{" "}
          {fmtDateTime(entry.created_at)}
        </span>
      </div>
      <p className="mt-1.5 whitespace-pre-wrap text-[12.5px] leading-[1.45] text-ink">
        {entry.reasoning || "—"}
      </p>
    </>
  );

  return (
    <li className="border-b border-rule-paper px-4 py-2.5 last:border-b-0">
      {href ? (
        <a
          href={href}
          className="block rounded-[2px] transition-colors duration-150 hover:bg-ground/60"
        >
          {content}
        </a>
      ) : (
        content
      )}
    </li>
  );
}

/**
 * Sealed confirmation slip for one instrument: 96px engraved guilloche seal,
 * encoded header, decoded primary rule trace, ruled fields, and decision lines.
 */
export default function ConfirmationSlip({
  invoiceId,
  reference,
  status,
  vendor,
  amount,
  currency = "USD",
  po,
  confidence,
  received,
  entries,
  footer,
  emptyNote = "No decisions printed for this record yet.",
  bare = false,
  actions,
}: {
  invoiceId?: string;
  reference: string;
  status: string;
  vendor?: string | null;
  amount?: number | null;
  currency?: string;
  po?: string | null;
  confidence?: number | null;
  received?: string;
  entries: AuditEntry[];
  footer?: ReactNode;
  emptyNote?: string;
  /** Header + fields only — the caller prints the decision lines itself. */
  bare?: boolean;
  actions?: ReactNode;
}) {
  const primary = pickPrimaryEntry(entries);
  const primaryRule = primary?.rule_fired ?? null;
  const resolvedConf =
    confidence !== undefined && confidence !== null
      ? confidence
      : primary?.confidence ?? null;
  const seed = invoiceId ?? reference;
  const tone = sealToneForStatus(status);
  const code = sealCode(primaryRule, resolvedConf, seed);
  const ruleTrace = resolveRuleTraceDisplay(primaryRule, primary?.reasoning);

  return (
    <PaperPanel
      padded={false}
      className={tone === "hold" ? "border-l-2 border-l-hold" : undefined}
      seal={
        <Guilloche
          rule={primaryRule}
          confidence={resolvedConf}
          seed={seed}
          size={96}
          tone={tone}
          className="h-auto w-[72px] sm:w-[96px]"
        />
      }
      title={
        <div>
          <p className="micro">Confirmation slip</p>
          <h2 className="mt-0.5 font-display text-[22px] font-normal leading-[1.1] text-ink break-all">
            {reference}
          </h2>
        </div>
      }
      meta={
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <StatusToken status={status} />
          <span className="num text-[11px] text-ink-2">SEAL {code}</span>
        </div>
      }
      actions={actions}
    >
      <dl className="fieldgrid px-4 py-2">
        <Field label="Issued">
          <span className="num">{received ? fmtStamp(received) : "—"}</span>
        </Field>
        <Field label="Vendor">{vendor || "Unread document"}</Field>
        <Field label="Amount">
          <span className="num font-medium">
            {amount == null ? "—" : fmtMoney(amount, currency)}
          </span>
        </Field>
        <Field label="PO">
          <span className="num">{po || "—"}</span>
        </Field>
        <Field label="Confidence">
          <span className="num">{formatConfidenceOrVoid(resolvedConf)}</span>
        </Field>
      </dl>

      {!bare && (
        <>
          <div className="border-t border-rule-paper bg-ground/35 px-4 py-3">
            <p className="micro mb-1.5">Deciding rule</p>
            <RuleTrace
              rule={primaryRule}
              confidence={resolvedConf}
              reasoning={ruleTrace.reasoning}
              decode={ruleTrace.decode}
            />
          </div>

          <div className="flex items-baseline justify-between border-y border-rule-paper bg-ground/50 px-4 py-1.5">
            <span className="micro">Decision lines</span>
            <span className="num text-[11px] text-ink-2">
              {entries.length} printed
            </span>
          </div>

          {entries.length === 0 ? (
            <p className="px-4 py-5 text-[12.5px] text-ink-2">{emptyNote}</p>
          ) : (
            <div
              role="region"
              aria-label="Decision lines, scrolls vertically"
              tabIndex={0}
              className="max-h-[min(60vh,420px)] overflow-y-auto"
            >
              <ol>
                {entries.map((e, i) => (
                  <DecisionLine
                    key={`entry-${e.id ?? i}`}
                    entry={e}
                    index={i}
                    seedPrefix={seed}
                  />
                ))}
              </ol>
            </div>
          )}
        </>
      )}

      {footer && (
        <div className="border-t border-rule-paper px-4 py-2.5">{footer}</div>
      )}

      <EncodedLine
        size="sm"
        tone={tone}
        sealCode={code}
        fields={[
          { label: "REF", value: shortRef(seed), w: 92 },
          { label: "RULE", value: primaryRule ?? "none" },
          { label: "CONF", value: formatConfidenceOrVoid(resolvedConf), w: 72 },
        ]}
      />
    </PaperPanel>
  );
}

/** Stable reference for a record: invoice number when read, else a short id. */
export function slipReference(invoiceNumber?: string | null, id?: string) {
  if (invoiceNumber) return invoiceNumber;
  if (id) return shortRef(id);
  return "UNREAD";
}
