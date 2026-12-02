import type { JSX } from "react";
import { disposition, type Tone } from "@/lib/format";

const TONE_CLASS: Record<Tone, string> = {
  settled: "border-settled bg-settled-wash text-settled",
  hold: "border-hold bg-hold-wash text-hold",
  void: "border-void bg-void/10 text-void",
  live: "border-structure bg-ground text-structure",
  neutral: "border-ink-3 bg-ground text-ink-3",
};

/** Stamped disposition token: uppercase mono, 11px, 1px current-colour border, tinted wash. */
export function StatusToken({
  status,
  invert = false,
}: {
  status: string;
  invert?: boolean;
}): JSX.Element {
  const { token, tone } = disposition(status);
  if (invert) {
    return (
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-[2px] border border-structure-ink/60 bg-structure-ink/10 px-1.5 py-[2px] font-mono text-[11px] font-medium uppercase leading-none tracking-[0.08em] tabular-nums text-structure-ink">
        <span
          aria-hidden="true"
          className="h-[5px] w-[5px] rounded-[999px] bg-current"
        />
        {token}
      </span>
    );
  }
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-[2px] border px-1.5 py-[2px] font-mono text-[11px] font-medium uppercase leading-none tracking-[0.08em] tabular-nums ${TONE_CLASS[tone]}`}
    >
      <span
        aria-hidden="true"
        className="h-[5px] w-[5px] rounded-[999px] bg-current"
      />
      {token}
    </span>
  );
}

/** Signal lamp: lit while a record changed and has not been acknowledged. */
export function Lamp({
  live,
  invert = false,
}: {
  live: boolean;
  invert?: boolean;
}): JSX.Element {
  return (
    <span
      aria-hidden="true"
      className={`inline-block h-[6px] w-[6px] rounded-[999px] ${
        live
          ? "bg-caution ring-2 ring-caution-wash"
          : invert
            ? "border border-structure-ink/45"
            : "border border-rule-paper"
      }`}
    />
  );
}
