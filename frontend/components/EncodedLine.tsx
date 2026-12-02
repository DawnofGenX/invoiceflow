import type { JSX, ReactNode } from "react";

import { RuleToken } from "@/components/RuleTrace";

export interface EncodedField {
  label: string;
  value: ReactNode;
  w?: number;
}

export interface EncodedLineProps {
  fields: EncodedField[];
  sealCode?: string;
  tone?: "structure" | "hold" | "void";
  size?: "sm" | "md";
}

const CONTAINER_TONE: Record<"structure" | "hold" | "void", string> = {
  structure: "border-rule-paper bg-paper text-ink",
  hold: "border-hold/30 bg-hold-wash/50 text-ink",
  void: "border-void/30 bg-paper text-ink-2",
};

const SEAL_TONE: Record<"structure" | "hold" | "void", string> = {
  structure: "text-structure border-rule-paper",
  hold: "text-hold border-hold/30",
  void: "text-void border-void/30",
};

const SIZE_CLASS: Record<"sm" | "md", string> = {
  sm: "px-3 py-1.5 text-[11px]",
  md: "px-4 py-2 text-[12px]",
};

/** Ruled magnetic-ink-style encoded footer closing a register row or document sheet. */
export function EncodedLine({
  fields,
  sealCode,
  tone = "structure",
  size = "sm",
}: EncodedLineProps): JSX.Element {
  return (
    <div
      className={`flex w-full flex-wrap items-center gap-x-3 gap-y-1.5 whitespace-normal border-t font-mono tabular-nums sm:gap-3 ${CONTAINER_TONE[tone]} ${SIZE_CLASS[size]}`}
    >
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 sm:gap-3">
        {fields.map((field, idx) => (
          <div
            key={`${field.label}-${idx}`}
            style={field.w !== undefined ? { width: `${field.w}px` } : undefined}
            className={`flex items-baseline gap-1.5 whitespace-normal ${
              field.w !== undefined ? "shrink-0" : "min-w-[120px] flex-1"
            }`}
          >
            <span className="shrink-0 text-[10px] font-medium uppercase tracking-[0.08em] text-ink-2">
              {field.label}
            </span>
            <span className="min-w-0 break-words text-ink">
              {typeof field.value === "string" ? (
                <RuleToken text={field.value} />
              ) : (
                field.value
              )}
            </span>
          </div>
        ))}
      </div>
      {sealCode && (
        <div
          className={`ml-auto flex shrink-0 items-baseline gap-1.5 border-l pl-3 whitespace-nowrap ${SEAL_TONE[tone]}`}
        >
          <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-ink-2">
            SEAL
          </span>
          <span className="font-medium tracking-[0.12em]">{sealCode}</span>
        </div>
      )}
    </div>
  );
}
