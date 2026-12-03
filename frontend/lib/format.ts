// Formatting helpers.
import { decodeRuleSentence } from "@/lib/rules";

export function fmtMoney(n: number, currency = "USD"): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(n);
}

export function fmtDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function fmtDateTime(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
    hourCycle: "h23",
  });
}

export function fmtStamp(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const date = d.toLocaleDateString("en-US", {
    month: "short",
    day: "2-digit",
  });
  const time = d.toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
  return `${date} ${time}`;
}

export function fmtConfidence(c: number | null | undefined): string {
  if (c == null) return "—";
  return `${(c * 100).toFixed(1)}%`;
}

export function statusLabel(s: string): string {
  return s.replace(/_/g, " ");
}

/** Old tone vocabulary, kept for callers that only need a word. */
export function statusTone(s: string): string {
  return disposition(s).tone;
}

export type Tone = "settled" | "hold" | "void" | "live" | "neutral";

/**
 * The register vocabulary. A disposition is a stamped token, never a pill:
 * AUTO / HELD / VOID / SCHEDULED / PRINTING.
 */
export function disposition(s: string): { token: string; tone: Tone } {
  switch (s) {
    case "paid":
    case "approved":
      return { token: "SETTLED", tone: "settled" };
    case "payment_scheduled":
      return { token: "SCHEDULED", tone: "settled" };
    case "awaiting_approval":
      return { token: "HELD", tone: "hold" };
    case "needs_review":
      return { token: "REVIEW", tone: "hold" };
    case "rejected":
      return { token: "VOID", tone: "void" };
    case "error":
      return { token: "ERROR", tone: "void" };
    case "extracting":
    case "validating":
    case "pending":
      return { token: "PRINTING", tone: "live" };
    default:
      return { token: s.replace(/_/g, " ").toUpperCase(), tone: "neutral" };
  }
}

export function agentLabel(name: string): string {
  const labels: Record<string, string> = {
    intake: "Intake",
    extraction: "Extraction",
    validation: "Validation",
    approval: "Approval",
    triage: "Triage",
    orchestrator: "Orchestrator",
    manager: "Human",
    human: "Human",
  };
  return labels[name] ?? name;
}

/** Age of a record, in register shorthand: 12m / 6h / 3d. */
export function ageLabel(iso: string): string {
  const t = new Date(iso).getTime();
  if (isNaN(t)) return "—";
  const mins = Math.max(0, Math.floor((Date.now() - t) / 60000));
  if (mins < 60) return `${mins}m`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h`;
  return `${Math.floor(hours / 24)}d`;
}

/** Register reference: stable short handle for an invoice uuid. */
export function shortRef(id: string): string {
  return id.replace(/-/g, "").slice(0, 8).toUpperCase();
}

function normalizeWords(text: string): string[] {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
}

function isWordSubsequence(shorter: string[], longer: string[]): boolean {
  let i = 0;
  for (let j = 0; j < longer.length && i < shorter.length; j++) {
    if (shorter[i] === longer[j]) i++;
  }
  return i === shorter.length;
}

function lcsLength(a: string[], b: string[]): number {
  const m = a.length;
  const n = b.length;
  const prev = new Array<number>(n + 1).fill(0);
  const curr = new Array<number>(n + 1).fill(0);
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      curr[j] =
        a[i - 1] === b[j - 1]
          ? prev[j - 1] + 1
          : Math.max(prev[j], curr[j - 1]);
    }
    for (let j = 0; j <= n; j++) prev[j] = curr[j];
  }
  return prev[n];
}

function areNearDuplicateReasons(aText: string, bText: string): boolean {
  const a = normalizeWords(aText);
  const b = normalizeWords(bText);
  if (a.length === 0 || b.length === 0) return false;
  const joinedA = a.join(" ");
  const joinedB = b.join(" ");
  if (joinedA.startsWith(joinedB) || joinedB.startsWith(joinedA)) return true;
  if (isWordSubsequence(a, b) || isWordSubsequence(b, a)) return true;
  const common = lcsLength(a, b);
  return common >= 5 && common / Math.min(a.length, b.length) >= 0.7;
}

/**
 * Avoid printing a generic decoded rule sentence right above an identical or
 * more specific reasoning line; keep the more specific sentence only.
 */
export function resolveRuleTraceDisplay(
  rule: string | null,
  reasoning: string | null | undefined,
): { decode: boolean; reasoning: string | null } {
  const trimmed = reasoning?.trim() || null;
  if (!trimmed || !rule) {
    return { decode: Boolean(rule), reasoning: trimmed };
  }
  const decoded = decodeRuleSentence(rule) ?? rule;
  if (!areNearDuplicateReasons(decoded, trimmed)) {
    return { decode: true, reasoning: trimmed };
  }
  const decodedWords = normalizeWords(decoded);
  const reasonWords = normalizeWords(trimmed);
  if (
    isWordSubsequence(reasonWords, decodedWords) &&
    !isWordSubsequence(decodedWords, reasonWords)
  ) {
    return { decode: true, reasoning: null };
  }
  return { decode: false, reasoning: trimmed };
}
