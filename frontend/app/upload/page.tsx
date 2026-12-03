"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  api,
  type BatchUploadResult,
  type InvoiceDetail,
} from "@/lib/api";
import { useSession } from "@/lib/auth";
import AgentStream from "@/components/AgentStream";
import ConfirmationSlip, { slipReference } from "@/components/ConfirmationSlip";
import { EncodedLine } from "@/components/EncodedLine";
import { Guilloche, sealCode } from "@/components/Guilloche";
import { PaperPanel } from "@/components/PaperPanel";
import { StatusToken } from "@/components/StatusToken";
import {
  formatConfidenceOrVoid,
  isTerminalStatus,
  pickPrimaryRule,
  sealToneForStatus,
} from "@/components/decisionHelpers";

function RemoveIcon() {
  return (
    <svg
      viewBox="0 0 12 12"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.25}
      aria-hidden="true"
      className="h-3 w-3"
    >
      <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" strokeLinecap="square" />
    </svg>
  );
}

function TrayIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.25}
      aria-hidden="true"
      className="h-6 w-6 text-structure"
    >
      <path d="M12 4v9m0 0 3.25-3.25M12 13 8.75 9.75" strokeLinecap="square" />
      <path d="M4 15v3.5h16V15" strokeLinecap="square" />
    </svg>
  );
}

export default function IntakePage() {
  const [files, setFiles] = useState<File[]>([]);
  const [dragOver, setDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [results, setResults] = useState<BatchUploadResult[] | null>(null);
  const [liveId, setLiveId] = useState<string | null>(null);
  const [settledById, setSettledById] = useState<Record<string, InvoiceDetail>>(
    {},
  );
  const [streamEnded, setStreamEnded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Intake is a manager-and-above action; a viewer gets the reason instead of a form that 403s.
  const { authority } = useSession();
  const canIntake = authority ? authority.can_upload : true;
  const roleName = authority ? authority.role : "";

  function addFiles(list: FileList | null) {
    if (!list) return;
    const next = Array.from(list);
    setFiles((prev) => {
      const seen = new Set(prev.map((f) => `${f.name}:${f.size}`));
      return [...prev, ...next.filter((f) => !seen.has(`${f.name}:${f.size}`))];
    });
    setResults(null);
    setLiveId(null);
    setSettledById({});
    setStreamEnded(false);
    setError(null);
  }

  async function handleUpload() {
    if (files.length === 0) return;
    setUploading(true);
    setError(null);
    setResults(null);
    setSettledById({});
    setStreamEnded(false);
    setLiveId(null);

    try {
      let rows: BatchUploadResult[];
      if (files.length === 1) {
        const r = await api.upload(files[0]);
        rows = [
          {
            filename: files[0].name,
            invoice_id: r.invoice_id,
            status: r.status,
            error: null,
          },
        ];
      } else {
        const res = await api.uploadBatch(files);
        rows = res.results;
      }
      setResults(rows);
      const firstId = rows.find((r) => r.invoice_id)?.invoice_id ?? null;
      setLiveId(firstId);
      window.dispatchEvent(new Event("invoiceflow:changed"));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setUploading(false);
    }
  }

  // Poll accepted invoices until every pipeline run reaches a terminal status.
  useEffect(() => {
    if (!results) return;
    const acceptedIds = results
      .map((r) => r.invoice_id)
      .filter((id): id is string => Boolean(id));
    if (acceptedIds.length === 0) return;

    let cancelled = false;
    let timer: number | undefined;

    async function pollOnce() {
      const updates: Record<string, InvoiceDetail> = {};
      let anyPending = false;

      await Promise.all(
        acceptedIds.map(async (id) => {
          try {
            const detail = await api.getInvoice(id);
            updates[id] = detail;
            if (!isTerminalStatus(detail.status)) {
              anyPending = true;
            }
          } catch {
            anyPending = true;
          }
        }),
      );

      if (cancelled) return;
      if (Object.keys(updates).length > 0) {
        setSettledById((prev) => ({ ...prev, ...updates }));
      }
      if (!anyPending) {
        window.dispatchEvent(new Event("invoiceflow:changed"));
      } else {
        timer = window.setTimeout(pollOnce, 1200);
      }
    }

    pollOnce();
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [results, streamEnded]);

  function reset() {
    setFiles([]);
    setResults(null);
    setLiveId(null);
    setSettledById({});
    setStreamEnded(false);
    setError(null);
  }

  const accepted = results?.filter((r) => r.invoice_id).length ?? 0;
  const activeDetail = liveId ? settledById[liveId] ?? null : null;
  const activeSettled =
    activeDetail !== null && isTerminalStatus(activeDetail.status);

  return (
    <div className="mx-auto max-w-[1160px] space-y-5">
      <div>
        <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2">
          INTAKE DESK / OCR + PIPELINE
        </p>
        <h1 className="mt-1 font-display text-[26px] font-normal leading-[1.15] text-ink">
          Intake
        </h1>
        <p className="mt-1 max-w-[66ch] text-[13.5px] text-ink-2">
          Send one or more instruments into the pipeline. Each document is
          classified, extracted, checked against six deterministic controls,
          and stamped with its engraved seal.
        </p>
      </div>

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="min-w-0 space-y-4">
          {/* Drop zone on --paper with 1px dashed --rule-paper and 220px corner seal */}
          {!canIntake && (
            <PaperPanel
              title="Read-only authority"
              meta="This role cannot intake documents"
              seal={
                <Guilloche rule="authority" confidence={null} seed="intake-readonly" size={40} />
              }
            >
              <p className="text-[13.5px] leading-[1.5] text-ink-2">
                Signed in as <span className="text-ink">{roleName.toLowerCase()}</span>, which can
                read the register and the audit trail but cannot put new documents into the
                pipeline. Ask a manager or an administrator to intake this invoice, or sign in with
                one of the demo actors on the sign-in sheet.
              </p>
            </PaperPanel>
          )}
          {canIntake && (
          <PaperPanel padded={false}>
            <div
              role="button"
              tabIndex={0}
              onClick={() => inputRef.current?.click()}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  inputRef.current?.click();
                }
              }}
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragOver(false);
                addFiles(e.dataTransfer.files);
              }}
              className={`relative grid min-h-[196px] cursor-pointer grid-cols-1 items-center gap-4 overflow-hidden border border-dashed p-6 transition-colors duration-150 sm:grid-cols-[minmax(0,1fr)_160px] ${
                dragOver
                  ? "border-structure bg-settled-wash/50"
                  : "border-rule-paper bg-paper hover:border-structure"
              }`}
            >
              <div className="relative z-10 flex flex-col items-start text-left">
                <TrayIcon />
                <p className="mt-3 text-[15px] font-semibold text-ink">
                  Drop invoices here, or browse local files
                </p>
                <p className="mt-1 text-[13px] text-ink-2">
                  Accepts PDF, PNG, JPG, TIFF, or WebP — single instrument or
                  batch upload.
                </p>
                <span className="mt-3 inline-flex min-h-[32px] items-center rounded-[3px] border border-rule bg-ground px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em] text-ink">
                  Select files
                </span>
              </div>

              {/* Dedicated corner watermark cell: 220px seal at 0.10 opacity, never behind text */}
              <div
                aria-hidden="true"
                className="pointer-events-none hidden items-end justify-end sm:flex"
              >
                <div className="-mb-12 -mr-10 opacity-10">
                  <Guilloche
                    rule="intake"
                    confidence={1}
                    seed="intake-dropzone"
                    size={220}
                  />
                </div>
              </div>

              <input
                ref={inputRef}
                type="file"
                accept=".pdf,image/*"
                multiple
                className="hidden"
                onChange={(e) => addFiles(e.target.files)}
              />
            </div>
          </PaperPanel>
          )}
          {files.length > 0 && (
            <PaperPanel
              title="Staged instruments"
              meta={`${files.length} file${files.length === 1 ? "" : "s"} queued for intake`}
              padded={false}
            >
              <ul className="divide-y divide-rule-paper">
                {files.map((f) => {
                  const ext =
                    f.name.split(".").pop()?.toUpperCase().slice(0, 4) ?? "DOC";
                  return (
                    <li
                      key={`${f.name}:${f.size}`}
                      className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5"
                    >
                      <div className="flex min-w-0 flex-1 items-center gap-3">
                        <span className="num rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[2px] text-[11px] text-ink-2">
                          {ext}
                        </span>
                        <span className="min-w-0 truncate text-[13px] font-medium text-ink">
                          {f.name}
                        </span>
                      </div>
                      <div className="flex shrink-0 items-center gap-3">
                        <span className="num text-[12px] text-ink-2">
                          {Math.max(1, Math.round(f.size / 1024))} KB
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setFiles((prev) => prev.filter((x) => x !== f));
                          }}
                          className="inline-flex min-h-[32px] min-w-[32px] items-center justify-center rounded-[3px] border border-rule-paper bg-paper text-ink-2 hover:border-hold hover:text-hold"
                          aria-label={`Remove ${f.name}`}
                        >
                          <RemoveIcon />
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
              <EncodedLine
                fields={[
                  { label: "STAGED", value: String(files.length), w: 80 },
                  {
                    label: "STATUS",
                    value: uploading ? "TRANSMITTING" : "READY",
                  },
                ]}
              />
            </PaperPanel>
          )}

          {error && (
            <PaperPanel
              tone="hold"
              title="Intake rejected"
              meta="The upload request did not complete."
            >
              <p className="num text-[12px] text-hold">{error}</p>
            </PaperPanel>
          )}

          {!results && (
            <button
              type="button"
              onClick={handleUpload}
              disabled={files.length === 0 || uploading}
              className="min-h-[40px] w-full rounded-[3px] bg-structure px-4 py-2.5 font-ui text-[13px] font-medium text-structure-ink transition-opacity duration-150 hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {uploading
                ? "Running OCR and queueing pipeline…"
                : `Intake ${files.length || ""} instrument${files.length === 1 ? "" : "s"}`}
            </button>
          )}

          {/* Batch / Upload result table */}
          {results && (
            <PaperPanel
              title="Intake batch register"
              meta={`Accepted ${accepted} of ${results.length} file${results.length === 1 ? "" : "s"}`}
              actions={
                <button
                  type="button"
                  onClick={reset}
                  className="min-h-[32px] rounded-[3px] border border-rule bg-paper px-3 py-1 font-mono text-[11px] uppercase tracking-[0.08em] text-ink hover:border-structure"
                >
                  Intake more
                </button>
              }
              padded={false}
            >
              <div className="w-full overflow-x-auto">
                <table className="w-full min-w-[540px] border-collapse text-left">
                  <thead className="bg-paper shadow-[inset_0_-1px_0_var(--rule)]">
                    <tr>
                      <th scope="col" className="micro w-[40px] px-3 py-2 text-center">
                        Seal
                      </th>
                      <th scope="col" className="micro px-3 py-2">
                        File
                      </th>
                      <th scope="col" className="micro w-[124px] px-3 py-2">
                        Disposition
                      </th>
                      <th scope="col" className="micro w-[150px] px-3 py-2">
                        Rule fired
                      </th>
                      <th scope="col" className="micro w-[140px] px-3 py-2 text-right">
                        Record
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {results.map((r) => {
                      const det = r.invoice_id ? settledById[r.invoice_id] : null;
                      const currentStatus = det?.status ?? r.status;
                      const rule = det
                        ? pickPrimaryRule(det.audit_entries)
                        : null;
                      const conf = det?.confidence_score ?? null;
                      const seed = r.invoice_id ?? r.filename;
                      const tone = sealToneForStatus(currentStatus);

                      return (
                        <tr
                          key={r.filename}
                          className={`h-[44px] border-b border-rule-paper last:border-b-0 ${
                            r.invoice_id && r.invoice_id === liveId
                              ? "bg-settled-wash/50"
                              : ""
                          }`}
                        >
                          <td className="px-3 py-2 text-center">
                            <div className="flex justify-center">
                              <Guilloche
                                rule={rule}
                                confidence={conf}
                                seed={seed}
                                size={16}
                                tone={tone}
                              />
                            </div>
                          </td>
                          <td className="px-3 py-2 text-[13px] text-ink">
                            <div className="truncate font-medium">
                              {r.filename}
                            </div>
                            {r.error && (
                              <div className="num text-[11.5px] text-hold">
                                {r.error}
                              </div>
                            )}
                          </td>
                          <td className="px-3 py-2">
                            {r.invoice_id ? (
                              <StatusToken status={currentStatus} />
                            ) : (
                              <StatusToken status="error" />
                            )}
                          </td>
                          <td className="px-3 py-2">
                            {rule ? (
                              <span className="num rounded-[2px] border border-rule-paper bg-ground/60 px-1.5 py-[1px] text-[11px] text-ink">
                                {rule}
                              </span>
                            ) : (
                              <span className="num text-[12px] text-ink-2">
                                {r.invoice_id && !det ? "running…" : "—"}
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2 text-right">
                            {r.invoice_id ? (
                              <div className="inline-flex items-center gap-3">
                                {results.length > 1 && (
                                  <button
                                    type="button"
                                    onClick={() => setLiveId(r.invoice_id)}
                                    className="font-mono text-[11px] uppercase tracking-[0.06em] text-ink-2 underline underline-offset-4 hover:text-ink"
                                  >
                                    Inspect
                                  </button>
                                )}
                                <Link
                                  href={`/invoices/${r.invoice_id}`}
                                  className="font-mono text-[11px] uppercase tracking-[0.06em] text-structure underline underline-offset-4"
                                >
                                  Dossier →
                                </Link>
                              </div>
                            ) : (
                              <span className="num text-[11px] text-ink-2">
                                unreadable
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </PaperPanel>
          )}

          {/* Live pipeline stream */}
          {liveId && (
            <AgentStream
              invoiceId={liveId}
              onComplete={() => {
                setStreamEnded(true);
              }}
            />
          )}

          {/* Stamped arrival receipt once final status is known */}
          {liveId && activeDetail && activeSettled && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-structure">
                  STAMPED RECEIPT · FINAL DISPOSITION KNOWN
                </p>
                <span className="num text-[11.5px] text-ink-2">
                  SEAL{" "}
                  {sealCode(
                    pickPrimaryRule(activeDetail.audit_entries),
                    activeDetail.confidence_score,
                    activeDetail.id,
                  )}{" "}
                  · CONF {formatConfidenceOrVoid(activeDetail.confidence_score)}
                </span>
              </div>
              <ConfirmationSlip
                invoiceId={activeDetail.id}
                reference={slipReference(
                  activeDetail.invoice_number,
                  activeDetail.id,
                )}
                status={activeDetail.status}
                vendor={activeDetail.vendor_name}
                amount={activeDetail.amount}
                currency={activeDetail.currency}
                po={activeDetail.po_number}
                confidence={activeDetail.confidence_score}
                received={activeDetail.created_at}
                entries={activeDetail.audit_entries}
                footer={
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <span className="micro">
                      {activeDetail.line_items.length} line item
                      {activeDetail.line_items.length === 1 ? "" : "s"}
                    </span>
                    <div className="flex items-center gap-3">
                      {(activeDetail.status === "awaiting_approval" ||
                        activeDetail.status === "needs_review") && (
                        <Link
                          href="/approvals"
                          className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-hold underline underline-offset-4"
                        >
                          Open approval desk
                        </Link>
                      )}
                      <Link
                        href={`/invoices/${activeDetail.id}`}
                        className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-structure underline underline-offset-4"
                      >
                        Open full dossier →
                      </Link>
                    </div>
                  </div>
                }
              />
            </div>
          )}
        </div>

        <aside className="space-y-4">
          <PaperPanel
            tone="ground"
            title="Pipeline sequence"
            meta="What happens to each uploaded document"
          >
            <ol className="space-y-2.5 text-[13px] leading-[1.4] text-ink-2">
              <li>
                <span className="num font-medium text-ink">01 · INTAKE</span> —
                Classifies OCR text; non-invoices are voided immediately.
              </li>
              <li>
                <span className="num font-medium text-ink">02 · EXTRACT</span> —
                Extracts vendor, invoice number, amount, PO, and line items.
              </li>
              <li>
                <span className="num font-medium text-ink">03 · VALIDATE</span> —
                Runs six deterministic controls: PO match, line items, document
                identity,
                duplicates, math, and anomalies.
              </li>
              <li>
                <span className="num font-medium text-ink">04 · ROUTE</span> —
                Auto-settles under $500 for known vendors; holds higher bands or
                new vendors for human sign-off.
              </li>
            </ol>
          </PaperPanel>
        </aside>
      </div>
    </div>
  );
}
