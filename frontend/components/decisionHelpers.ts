import type { AuditEntry } from "@/lib/api";

export type SealTone = "structure" | "hold" | "void";

/** Map an invoice status to the engraved seal / encoded line tone. */
export function sealToneForStatus(status: string): SealTone {
  if (status === "rejected" || status === "error") return "void";
  if (status === "awaiting_approval" || status === "needs_review") return "hold";
  return "structure";
}

/** True when the pipeline has finished moving the invoice. */
export function isTerminalStatus(status: string): boolean {
  return (
    status !== "pending" &&
    status !== "extracting" &&
    status !== "validating"
  );
}

/**
 * Pick the decisive audit entry for an invoice without fabricating missing data.
 * Prefers a human decision if recorded, else approval routing, else the latest
 * entry with a rule_fired, else the last entry in chronological order.
 */
export function pickPrimaryEntry(entries: AuditEntry[]): AuditEntry | null {
  if (entries.length === 0) return null;

  for (let i = entries.length - 1; i >= 0; i--) {
    const e = entries[i];
    if (
      e.agent_name === "manager" ||
      e.agent_name === "human" ||
      e.rule_fired === "human_approval" ||
      e.rule_fired === "human_rejection" ||
      e.rule_fired === "dual_approval" ||
      e.rule_fired === "dual_signature_partial"
    ) {
      return e;
    }
  }

  for (let i = entries.length - 1; i >= 0; i--) {
    const e = entries[i];
    if (e.agent_name === "approval" && e.rule_fired) {
      return e;
    }
  }

  for (let i = entries.length - 1; i >= 0; i--) {
    if (entries[i].rule_fired) {
      return entries[i];
    }
  }

  return entries[entries.length - 1];
}

/** Extract the decisive rule token from chronological audit entries, or null. */
export function pickPrimaryRule(entries: AuditEntry[]): string | null {
  return pickPrimaryEntry(entries)?.rule_fired ?? null;
}

/** Honest confidence label: never fabricates 1.0 when the API gives null. */
export function formatConfidenceOrVoid(confidence: number | null | undefined): string {
  if (confidence == null || Number.isNaN(confidence)) return "—";
  return `${(confidence * 100).toFixed(1)}%`;
}
