import { Fragment, type JSX } from "react";
import {
  RULE_BADGE_CLASS,
  RULE_BAR_FILL,
  classifyRuleTone,
  decodeRuleSentence,
} from "@/lib/rules";

/** Renders a rule token with break opportunities only at underscores, so long
 *  names like new_vendor_verification wrap on a word boundary instead of
 *  splitting mid-token. */
export function RuleToken({ text }: { text: string }): JSX.Element {
  const parts = text.split(/(?<=_)/);
  return (
    <>
      {parts.map((part, i) => (
        <Fragment key={`tok-${i}`}>
          {i > 0 && <wbr />}
          {part}
        </Fragment>
      ))}
    </>
  );
}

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
  const tone = classifyRuleTone(rule, confidence);
  const clamped =
    confidence !== null ? Math.max(0, Math.min(1, confidence)) : null;
  const barWidth = clamped !== null ? Math.round(clamped * 40) : 0;
  const confText =
    clamped !== null ? `${(clamped * 100).toFixed(0)}%` : "—";
  const decoded = decode ? decodeRuleSentence(rule) : null;

  if (dense) {
    return (
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <span
          className={`min-w-0 max-w-full whitespace-normal break-words rounded-[2px] border px-1.5 py-[1px] font-mono text-[11px] leading-[1.2] ${RULE_BADGE_CLASS[tone]}`}
          title={rule ?? "No rule fired"}
        >
          <RuleToken text={rule ?? "no_rule"} />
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
                fill={RULE_BAR_FILL[tone]}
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
          className={`min-w-0 max-w-full whitespace-normal break-words rounded-[2px] border px-1.5 py-[2px] font-mono text-[11px] leading-[1.2] tracking-[0.04em] ${RULE_BADGE_CLASS[tone]}`}
        >
          <RuleToken text={rule ?? "no_rule"} />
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
                fill={RULE_BAR_FILL[tone]}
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
