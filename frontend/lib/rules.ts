/**
 * Single source of truth for how a fired rule is classified and explained.
 *
 * The register table, the rule trace and the approval desk must agree: a rule
 * that reads "held" in one place cannot read "settled" in another, and the
 * decoded sentence must be the same string everywhere or the near-duplicate
 * suppression in format.ts compares against text the user never sees.
 */

export type RuleTone = "settled" | "hold" | "caution" | "neutral";

export const RULE_DECODE: Record<string, string> = {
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
  invoice_identity_missing:
    "No invoice number or payable total could be extracted from the document.",
  human_approval: "Approved by a human reviewer on the approval desk.",
  human_rejection: "Rejected and voided by a human reviewer.",
  dual_signature_partial:
    "First dual-control signature recorded; awaiting a second administrator.",
  dual_approval: "Dual-control approval completed by two administrators.",
  vision_verified:
    "Multimodal vision check confirmed extracted fields against the rendered document image.",
  vision_field_recovered:
    "Multimodal vision recovered fields that were missing or ambiguous in OCR text.",
  vision_unavailable:
    "Multimodal vision check could not run; OCR extraction was retained.",
  triage_brief:
    "Exception triage synthesized an operator remediation brief from failed controls.",
  human_override:
    "Validation exception waived by an authorized reviewer with written justification.",
  tax_not_applied_to_total:
    "Document states a tax amount that is not reconciled in the invoice total.",
};

const HOLD_RULES = new Set([
  "po_mismatch",
  "line_item_mismatch",
  "line_sum_mismatch",
  "duplicate_detected",
  "amount_3x_average",
  "not_an_invoice",
  "validation_failed",
  "invoice_identity_missing",
  "human_rejection",
  "tax_not_applied_to_total",
]);

const CAUTION_RULES = new Set([
  "manager",
  "admin",
  "dual",
  "new_vendor",
  "new_vendor_verification",
  "llm_unavailable",
  "dual_signature_partial",
  "vision_field_recovered",
  "vision_unavailable",
  "triage_brief",
  "human_override",
]);

const SETTLED_RULES = new Set([
  "auto_approve",
  "auto-approve",
  "po_match",
  "line_items_match",
  "human_approval",
  "dual_approval",
  "vision_verified",
]);

export function classifyRuleTone(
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

/** Human sentence for a rule token. Unknown tokens are read as words, never invented. */
export function decodeRuleSentence(rule: string | null): string | null {
  if (!rule) return null;
  return RULE_DECODE[rule] ?? `Rule "${rule.replace(/[_-]+/g, " ")}" fired.`;
}

export const RULE_BAR_FILL: Record<RuleTone, string> = {
  settled: "var(--settled)",
  hold: "var(--hold)",
  caution: "var(--caution)",
  neutral: "var(--ink-2)",
};

export const RULE_BADGE_CLASS: Record<RuleTone, string> = {
  settled: "border-settled/40 bg-settled-wash text-settled",
  hold: "border-hold/40 bg-hold-wash text-hold",
  caution: "border-caution/45 bg-caution-wash text-caution",
  neutral: "border-rule-paper bg-ground/60 text-ink-2",
};
