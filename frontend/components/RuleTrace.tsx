import type { JSX } from "react";

const RULE_DECODE: Record<string, string> = {
  auto_approve:
    "Amount sits within the auto-approval threshold (< $500) and passed all checks.",
  "auto-approve":
    "Amount sits within the auto-approval threshold (< $500) and passed all checks.",
  manager:
    "Amount falls in the $500-$4,999.99 band; routed to a manager for sign-off.",
  admin:
    "Amount falls in the $5,000-$9,999.99 band; routed to an administrator for sign-off.",
  dual: "Amount is $10,000 or more; routed for dual-control approval.",
  new_vendor:
    "First invoice recorded for this vendor; no prior baseline exists.",
  new_vendor_verification:
    "New vendor requires manual verification before payment can be scheduled.",
  po_match: "Purchase order verified against the open purchase order register.",
  po_mismatch:
    "Referenced purchase order could not be matched to an open PO record.",
  line_items_match:
    "Extracted line items match purchase order quantities and unit prices.",
  line_item_mismatch:
    "One or more line items differ from the purchase order quantities or prices.",
  line_sum_mismatch:
    "Sum of extracted line items does not equal the invoice total.",
  duplicate_detected:
    "Duplicate invoice number or matching vendor/amount signature detected.",
  amount_3x_average:
    "Invoice amount exceeds 3x this vendor's historical average.",
  not_an_invoice:
    "Intake did not classify the uploaded document as a payable invoice.",
  validation_failed:
    "One or more validation checks failed; held for human review.",
  llm_unavailable:
    "Extraction model was unavailable; deterministic fallback applied at low confidence.",
  human_approval: "Approved by a human reviewer on the approval desk.",
  human_rejection: "Rejected and voided by a human reviewer.",
};

type RuleTone = "settled" | "hold" | "caution" | "neutral";

const HOLD_RULES = new Set([
  "po_mismatch",
  "line_item_mismatch",
  "line_sum_mismatch",
  "duplicate_detected",
  "amount_3x_average",
  "not_an_invoice",
  "validation_failed",
  "human_rejection",
]);

const CAUTION_RULES = new Set([
  "manager",
  "admin",
  "dual",
  "new_vendor",
  "new_vendor_verification",
  "llm_unavailable",
]);

const SETTLED_RULES = new Set([
  "auto_approve",
  "auto-approve",
  "po_match",
  "line_items_match",
  "human_approval",
]);

function classifyRule(
  rule: string | null,
  confidence: number | null,
): RuleTone {
  if (rule) {
    if (HOLD_RULES.has(rule)) return "hold";
    if (CAUTION_RULES.has(rule)) return "caution";
    if (SETTLED_RULES.has(rule)) return "settled";
  }
  if (confidence !== null) {
    if (confidence < 0.6) return "hold";
    if (confidence < 0.85) return "caution";
    return "settled";
  }
  return "neutral";
}

function decodeRuleSentence(rule: string | null): string | null {
  if (!rule) return null;
  return RULE_DECODE[rule] ?? `Rule "${rule.replace(/[_-]+/g, " ")}" fired.`;
}

const BAR_FILL: Record<RuleTone, string> = {
  settled: "var(--settled)",
  hold: "var(--hold)",
  caution: "var(--caution)",
  neutral: "var(--ink-2)",
};

const BADGE_TONE: Record<RuleTone, string> = {
  settled: "border-settled/40 bg-settled-wash text-settled",
  hold: "border-hold/40 bg-hold-wash text-hold",
  caution: "border-caution/45 bg-caution-wash text-caution",
  neutral: "border-rule-paper bg-ground/60 text-ink-2",
};

export interface RuleTraceProps {
  rule: string | null;
  confidence: number | null;
  reasoning?: string | null;
  dense?: boolean;
  decode?: boolean;
}

/** Always-visible rule evidence showing fired rule, confidence meter, and reasoning. */
export function RuleTrace({
  rule,
  confidence,
  reasoning,
  dense = false,
  decode = false,
}: RuleTraceProps): JSX.Element {
  const tone = classifyRule(rule, confidence);
  const clamped =
    confidence !== null ? Math.max(0, Math.min(1, confidence)) : null;
  const barWidth = clamped !== null ? Math.round(clamped * 40) : 0;
  const confText =
    clamped !== null ? `${(clamped * 100).toFixed(0)}%` : "—";
  const decoded = decode ? decodeRuleSentence(rule) : null;

  if (dense) {
    return (
      <div className="flex min-w-0 items-center gap-2">
        <span
          className={`min-w-0 truncate rounded-[2px] border px-1.5 py-[1px] font-mono text-[11px] leading-[1.2] ${BADGE_TONE[tone]}`}
          title={rule ?? "No rule fired"}
        >
          {rule ?? "no_rule"}
        </span>
        <span className="flex shrink-0 items-center gap-1.5">
          <svg
            width="40"
            height="5"
            viewBox="0 0 40 5"
            aria-hidden="true"
            className="shrink-0"
          >
            <rect
              x="0"
              y="0"
              width="40"
              height="5"
              rx="1"
              fill="var(--rule-paper)"
            />
            {barWidth > 0 && (
              <rect
                x="0"
                y="0"
                width={barWidth}
                height="5"
                rx="1"
                fill={BAR_FILL[tone]}
              />
            )}
          </svg>
          <span className="font-mono text-[11px] tabular-nums text-ink-2">
            {confText}
          </span>
        </span>
      </div>
    );
  }

  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={`rounded-[2px] border px-1.5 py-[2px] font-mono text-[11px] leading-[1.2] tracking-[0.04em] ${BADGE_TONE[tone]}`}
        >
          {rule ?? "no_rule"}
        </span>
        <span className="flex items-center gap-1.5">
          <svg
            width="40"
            height="5"
            viewBox="0 0 40 5"
            aria-hidden="true"
            className="shrink-0"
          >
            <rect
              x="0"
              y="0"
              width="40"
              height="5"
              rx="1"
              fill="var(--rule-paper)"
            />
            {barWidth > 0 && (
              <rect
                x="0"
                y="0"
                width={barWidth}
                height="5"
                rx="1"
                fill={BAR_FILL[tone]}
              />
            )}
          </svg>
          <span className="font-mono text-[11px] tabular-nums text-ink-2">
            {clamped !== null ? `${(clamped * 100).toFixed(1)}%` : "—"}
          </span>
        </span>
      </div>
      {decoded && (
        <p className="mt-1.5 text-[13.5px] leading-[1.35] text-ink">
          {decoded}
        </p>
      )}
      {reasoning && (
        <p className="mt-1 text-[12.5px] leading-[1.35] text-ink-2">
          {reasoning}
        </p>
      )}
    </div>
  );
}
