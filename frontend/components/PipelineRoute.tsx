import type { JSX } from "react";
import type { AuditEntry } from "@/lib/api";

type AggregateProps = {
  mode?: "aggregate";
  received: number;
  settled: number;
  held: number;
  voided: number;
};

type InstrumentProps = {
  mode: "instrument";
  status: string;
  entries: AuditEntry[];
};

export type PipelineRouteProps = AggregateProps | InstrumentProps;

const AGGREGATE_STATIONS = [
  { key: "intake", x: 16, label: "INTAKE", settled: false },
  { key: "extract", x: 176, label: "EXTRACT", settled: false },
  { key: "validate", x: 336, label: "VALIDATE", settled: false },
  { key: "route", x: 496, label: "ROUTE", settled: false },
  { key: "settle", x: 660, label: "SETTLE", settled: true },
] as const;

type StageState = "passed" | "active" | "hold" | "void" | "pending";

interface InstrumentStage {
  key: string;
  label: string;
  state: StageState;
  detail: string;
  durationMs: number | null;
}

function buildInstrumentStages(
  status: string,
  entries: AuditEntry[],
): InstrumentStage[] {
  const byAgent = new Map<string, AuditEntry[]>();
  for (const e of entries) {
    const list = byAgent.get(e.agent_name) ?? [];
    list.push(e);
    byAgent.set(e.agent_name, list);
  }

  const sumMs = (list: AuditEntry[]) =>
    list.length > 0 ? list.reduce((acc, e) => acc + (e.duration_ms || 0), 0) : null;

  const intakeList = byAgent.get("intake") ?? [];
  const extractList = byAgent.get("extraction") ?? [];
  const validateList = byAgent.get("validation") ?? [];
  const approvalList = byAgent.get("approval") ?? [];
  const managerList = byAgent.get("manager") ?? [];
  const orchList = byAgent.get("orchestrator") ?? [];

  const intakeLast = intakeList[intakeList.length - 1];
  const intakeState: StageState =
    intakeLast?.rule_fired === "not_an_invoice"
      ? "void"
      : intakeList.length > 0
        ? "passed"
        : status === "pending"
          ? "active"
          : "pending";

  const extractLast = extractList[extractList.length - 1];
  const extractState: StageState =
    extractLast?.rule_fired === "llm_unavailable"
      ? "hold"
      : extractList.length > 0
        ? "passed"
        : status === "extracting"
          ? "active"
          : "pending";

  const valHoldRules = new Set([
    "po_mismatch",
    "line_item_mismatch",
    "duplicate_detected",
    "line_sum_mismatch",
    "amount_3x_average",
  ]);
  const valHasHold = validateList.some(
    (e) =>
      (e.rule_fired && valHoldRules.has(e.rule_fired)) ||
      e.output_data?.severity === "high" ||
      e.output_data?.severity === "block",
  );
  const validateState: StageState =
    status === "needs_review" || valHasHold
      ? "hold"
      : validateList.length > 0
        ? "passed"
        : status === "validating"
          ? "active"
          : "pending";

  const routeEntry = managerList[managerList.length - 1] ?? approvalList[approvalList.length - 1];
  const routeState: StageState =
    status === "awaiting_approval"
      ? "hold"
      : status === "rejected" && managerList.length > 0
        ? "void"
        : routeEntry
          ? "passed"
          : "pending";

  const settleState: StageState =
    status === "approved" || status === "payment_scheduled" || status === "paid"
      ? "passed"
      : status === "rejected" || status === "error"
        ? "void"
        : status === "awaiting_approval" || status === "needs_review"
          ? "hold"
          : "pending";

  const settleDetail =
    status === "payment_scheduled"
      ? "payment_scheduled"
      : status === "paid"
        ? "paid"
        : status === "approved"
          ? "approved"
          : status === "rejected"
            ? "void"
            : status === "error"
              ? "error"
              : status === "awaiting_approval" || status === "needs_review"
                ? "held_for_human"
                : orchList[orchList.length - 1]?.rule_fired ?? "pending";

  return [
    {
      key: "intake",
      label: "INTAKE",
      state: intakeState,
      detail: intakeLast?.rule_fired ?? (intakeList.length > 0 ? "classified" : "—"),
      durationMs: sumMs(intakeList),
    },
    {
      key: "extract",
      label: "EXTRACT",
      state: extractState,
      detail: extractLast?.rule_fired ?? (extractList.length > 0 ? "extracted" : "—"),
      durationMs: sumMs(extractList),
    },
    {
      key: "validate",
      label: "VALIDATE",
      state: validateState,
      detail:
        validateList.length > 0
          ? `${validateList.length} check${validateList.length === 1 ? "" : "s"}`
          : "—",
      durationMs: sumMs(validateList),
    },
    {
      key: "route",
      label: "ROUTE",
      state: routeState,
      detail: routeEntry?.rule_fired ?? "—",
      durationMs: sumMs([...approvalList, ...managerList]),
    },
    {
      key: "settle",
      label: "DISPOSITION",
      state: settleState,
      detail: settleDetail,
      durationMs: sumMs(orchList),
    },
  ];
}

const STAGE_CLASS: Record<StageState, string> = {
  passed: "border-settled/40 bg-settled-wash/70 text-ink",
  active: "border-structure bg-ground text-structure",
  hold: "border-hold/40 bg-hold-wash text-hold",
  void: "border-void/40 bg-ground text-void",
  pending: "border-rule-paper bg-paper text-ink-2",
};

const DOT_CLASS: Record<StageState, string> = {
  passed: "bg-settled border-settled",
  active: "bg-structure border-structure",
  hold: "bg-hold border-hold",
  void: "bg-void border-void",
  pending: "bg-paper border-rule-paper",
};

/**
 * Encoded pipeline route:
 * - aggregate mode: 90-degree schematic across all instruments on `/`
 * - instrument mode: per-stage encoded sequence on `/invoices/[id]`
 */
export default function PipelineRoute(props: PipelineRouteProps): JSX.Element {
  if (props.mode === "instrument") {
    const stages = buildInstrumentStages(props.status, props.entries);
    return (
      <div
        role="region"
        aria-label="Pipeline route for this instrument"
        className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5"
      >
        {stages.map((s, idx) => (
          <div
            key={s.key}
            className={`flex min-w-0 flex-col justify-between rounded-[2px] border px-3 py-2 ${STAGE_CLASS[s.state]}`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 font-mono text-[11px] font-medium uppercase tracking-[0.08em]">
                <span
                  aria-hidden="true"
                  className={`inline-block h-[6px] w-[6px] rounded-[999px] border ${DOT_CLASS[s.state]}`}
                />
                {String(idx + 1).padStart(2, "0")} · {s.label}
              </span>
              {s.durationMs !== null && (
                <span className="num text-[11px] text-ink-2">
                  {s.durationMs}ms
                </span>
              )}
            </div>
            <div className="mt-1.5 break-words font-mono text-[11.5px] text-ink">
              {s.detail}
            </div>
          </div>
        ))}
      </div>
    );
  }

  const { received, settled, held, voided } = props;
  const counts: Record<string, number> = {
    intake: received,
    extract: received,
    validate: Math.max(0, received - voided),
    route: received,
    settle: settled,
  };

  return (
    <div className="w-full min-w-0">
      <svg
        viewBox="0 0 760 66"
        role="img"
        aria-label={`Pipeline route: ${received} received, ${held} held for human review, ${settled} settled, ${voided} void`}
        className="hidden h-[66px] w-full max-w-[760px] md:block"
      >
        <path
          d="M16 44 H660"
          stroke="var(--rule-paper)"
          strokeWidth="1"
          fill="none"
        />
        <path
          d="M496 44 V58 H596"
          stroke="var(--rule-paper)"
          strokeWidth="1"
          fill="none"
        />

        {AGGREGATE_STATIONS.map((s) => (
          <g key={s.key}>
            <rect
              x={s.x - 3.5}
              y={40.5}
              width="7"
              height="7"
              fill={s.settled ? "var(--settled)" : "var(--paper)"}
              stroke={s.settled ? "var(--settled)" : "var(--structure)"}
              strokeWidth="1.25"
            />
            <text
              x={s.x + 9}
              y={17}
              fontSize="10"
              letterSpacing="0.08em"
              fill="var(--ink-2)"
              className="num"
            >
              {s.label}
            </text>
            <text
              x={s.x + 9}
              y={34}
              fontSize="13"
              fill={s.settled ? "var(--settled)" : "var(--ink)"}
              className="num"
            >
              {counts[s.key]}
            </text>
          </g>
        ))}

        <g>
          <rect
            x="592.5"
            y="54.5"
            width="7"
            height="7"
            fill={held > 0 ? "var(--hold)" : "var(--paper)"}
            stroke="var(--hold)"
            strokeWidth="1.25"
          />
          <text
            x="605"
            y="61"
            fontSize="10"
            letterSpacing="0.08em"
            fill="var(--hold)"
            className="num"
          >
            HUMAN {held}
          </text>
        </g>
      </svg>

      {/* Compact screens: ruled stage row with zero horizontal overflow. */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 md:hidden">
        {AGGREGATE_STATIONS.map((s) => (
          <span key={s.key} className="flex items-baseline gap-1.5">
            <span className="micro">{s.label}</span>
            <span className="num text-[12px] text-ink">{counts[s.key]}</span>
          </span>
        ))}
        <span className="flex items-baseline gap-1.5">
          <span className="micro !text-hold">HUMAN</span>
          <span className="num text-[12px] text-hold">{held}</span>
        </span>
      </div>
    </div>
  );
}
