"use client";

import { useEffect, useRef, useState } from "react";
import { api, type AgentEvent } from "@/lib/api";
import { agentLabel } from "@/lib/format";
import { Guilloche } from "@/components/Guilloche";
import { PaperPanel } from "@/components/PaperPanel";
import { RuleTrace } from "@/components/RuleTrace";
import { Lamp, StatusToken } from "@/components/StatusToken";
import { formatConfidenceOrVoid } from "@/components/decisionHelpers";

type Line = { ev: AgentEvent; at: string; n: number };

/** Module-level sequence so every rendered line keeps a unique React key, even when
 *  the effect re-subscribes (dev StrictMode, invoiceId change) on the same component. */
let streamSeq = 0;

function clockNow() {
  return new Date().toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

/**
 * Live pipeline stream printed into fixed-column rows inside a PaperPanel.
 * Reasoning is always rendered in full, selectable text.
 */
export default function AgentStream({
  invoiceId,
  onComplete,
}: {
  invoiceId: string;
  onComplete: (status: string) => void;
}) {
  return <AgentStreamInner key={invoiceId} invoiceId={invoiceId} onComplete={onComplete} />;
}

function AgentStreamInner({
  invoiceId,
  onComplete,
}: {
  invoiceId: string;
  onComplete: (status: string) => void;
}) {
  const [lines, setLines] = useState<Line[]>([]);
  const [done, setDone] = useState(false);
  const doneRef = useRef(false);

  const onCompleteRef = useRef(onComplete);

  useEffect(() => {
    onCompleteRef.current = onComplete;
  }, [onComplete]);

  useEffect(() => {
    doneRef.current = false;

    const es = new EventSource(api.streamUrl(invoiceId));

    const finish = (status: string) => {
      if (!doneRef.current) {
        doneRef.current = true;
        setDone(true);
        es.close();
        onCompleteRef.current(status);
      }
    };

    es.addEventListener("agent_event", (ev) => {
      try {
        const data = JSON.parse((ev as MessageEvent).data) as AgentEvent;
        // Take the sequence number here, not inside the updater: React may invoke an
        // updater more than once (StrictMode) and would then read a shared counter,
        // handing several lines the same key.
        const seq = ++streamSeq;
        const at = clockNow();
        setLines((prev) => [...prev, { ev: data, at, n: seq }]);
        if (data.type === "invoice_completed" || data.type === "error") {
          finish(data.invoice_status ?? data.status ?? "error");
        }
      } catch {
        // Ignore malformed frame and keep listening.
      }
    });

    es.addEventListener("timeout", () => {
      finish("stream_timeout");
    });

    es.onerror = () => {
      finish("stream_error");
    };

    return () => es.close();
  }, [invoiceId]);

  return (
    <PaperPanel
      padded={false}
      title={
        <div className="flex items-center gap-2">
          <span>Live pipeline stream</span>
          <span className="num text-[12px] font-normal text-ink-2">
            {String(lines.length).padStart(2, "0")} events
          </span>
        </div>
      }
      actions={
        <span className="inline-flex items-center gap-2">
          <Lamp live={!done} />
          <span className="micro">{done ? "Complete" : "Streaming"}</span>
        </span>
      }
    >
      <div
        role="log"
        aria-live="polite"
        aria-label="Agent decisions as they are made"
        className="max-h-[420px] overflow-y-auto"
      >
        {lines.length === 0 && (
          <p className="px-4 py-5 text-[13.5px] text-ink-2">
            Waiting for the intake agent to report…
          </p>
        )}
        <ol className="divide-y divide-rule-paper">
          {lines.map(({ ev, at, n }) => {
            const conf =
              ev.confidence != null && !Number.isNaN(ev.confidence)
                ? ev.confidence
                : null;
            return (
              <li
                key={`line-${n}`}
                className="grid grid-cols-1 gap-x-3 gap-y-1 px-4 py-2.5 sm:grid-cols-[72px_96px_minmax(0,1fr)]"
              >
                <span className="num pt-[2px] text-[12px] text-ink-2">
                  {at}
                </span>
                <span className="pt-[1px] text-[11px] font-semibold uppercase tracking-[0.08em] text-ink">
                  {ev.agent ? agentLabel(ev.agent) : "System"}
                </span>

                <div className="min-w-0">
                  {ev.type === "agent_started" && (
                    <span className="num text-[12px] text-ink-2">
                      {ev.action ?? "running"} — started
                    </span>
                  )}

                  {ev.type === "agent_done" && (
                    <div>
                      <div className="mb-1 flex flex-wrap items-center gap-2">
                        <Guilloche
                          rule={ev.rule_fired ?? null}
                          confidence={conf}
                          seed={`${invoiceId}:ev:${n}`}
                          size={16}
                        />
                        <span className="num text-[12px] text-ink">
                          {ev.action}
                        </span>
                        <span className="num ml-auto text-[12px] text-ink-2">
                          {ev.duration_ms != null
                            ? `${
                                ev.duration_ms < 1000
                                  ? `${ev.duration_ms}ms`
                                  : `${(ev.duration_ms / 1000).toFixed(2)}s`
                              } · `
                            : ""}
                          {formatConfidenceOrVoid(conf)}
                        </span>
                      </div>
                      {ev.rule_fired || conf !== null ? (
                        <RuleTrace
                          rule={ev.rule_fired ?? null}
                          confidence={conf}
                          reasoning={ev.reasoning ?? null}
                        />
                      ) : (
                        ev.reasoning && (
                          <p className="whitespace-pre-wrap text-[12.5px] leading-[1.45] text-ink">
                            {ev.reasoning}
                          </p>
                        )
                      )}
                    </div>
                  )}

                  {ev.type === "invoice_completed" && (
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="num text-[12px] text-ink">
                        Pipeline settled
                      </span>
                      <StatusToken status={ev.invoice_status ?? "error"} />
                    </div>
                  )}

                  {ev.type === "error" && (
                    <span className="num text-[12px] text-hold">
                      Error · {ev.invoice_status ?? ev.status ?? "error"}
                    </span>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      </div>
    </PaperPanel>
  );
}
