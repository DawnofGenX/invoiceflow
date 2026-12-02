import type { JSX, ReactNode } from "react";

const TONE_CLASS: Record<"paper" | "ground" | "hold", string> = {
  paper: "border-rule-paper bg-paper text-ink",
  ground: "border-rule bg-ground text-ink",
  hold: "border-hold/35 border-l-2 border-l-hold bg-hold-wash text-ink",
};

const HEADER_RULE: Record<"paper" | "ground" | "hold", string> = {
  paper: "border-rule-paper",
  ground: "border-rule",
  hold: "border-hold/25",
};

export interface PaperPanelProps {
  title?: ReactNode;
  meta?: ReactNode;
  seal?: ReactNode;
  actions?: ReactNode;
  tone?: "paper" | "ground" | "hold";
  children: ReactNode;
  className?: string;
  padded?: boolean;
}

/** Check-stock document container with 1px rules, 2px radius, and optional sealed header. */
export function PaperPanel({
  title,
  meta,
  seal,
  actions,
  tone = "paper",
  children,
  className,
  padded = true,
}: PaperPanelProps): JSX.Element {
  const hasHeader = Boolean(title || meta || seal || actions);

  return (
    <section
      className={`paper-panel rounded-[2px] border ${TONE_CLASS[tone]}${className ? ` ${className}` : ""}`}
    >
      {hasHeader && (
        <header
          className={`flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3 ${HEADER_RULE[tone]}`}
        >
          <div className="flex min-w-0 items-center gap-3">
            {seal && <div className="shrink-0">{seal}</div>}
            {(title || meta) && (
              <div className="min-w-0">
                {title && (
                  <div className="text-[15px] font-semibold leading-[1.2] text-ink">
                    {title}
                  </div>
                )}
                {meta && (
                  <div className="mt-0.5 text-[12.5px] leading-[1.35] text-ink-2">
                    {meta}
                  </div>
                )}
              </div>
            )}
          </div>
          {actions && (
            <div className="flex shrink-0 items-center gap-2">{actions}</div>
          )}
        </header>
      )}
      <div className={padded ? "p-4" : undefined}>{children}</div>
    </section>
  );
}
