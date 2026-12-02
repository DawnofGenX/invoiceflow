"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Guilloche } from "@/components/Guilloche";
import { api, type DashboardStats } from "@/lib/api";

const NAV_LINKS = [
  { href: "/", label: "Queue" },
  { href: "/upload", label: "Upload" },
  { href: "/approvals", label: "Approvals" },
  { href: "/audit", label: "Transparency" },
] as const;

function pad2(n: number | null): string {
  if (n === null) return "—";
  return String(n).padStart(2, "0");
}

export default function Navbar() {
  const pathname = usePathname();
  const [stats, setStats] = useState<DashboardStats | null>(null);

  useEffect(() => {
    let live = true;
    function read() {
      api
        .dashboard()
        .then((d) => {
          if (live) setStats(d);
        })
        .catch(() => {
          if (live) setStats(null);
        });
    }
    read();
    // A decision made elsewhere in the app moves the rail counts immediately.
    window.addEventListener("invoiceflow:changed", read);
    const timer = window.setInterval(read, 15000);
    return () => {
      live = false;
      window.removeEventListener("invoiceflow:changed", read);
      window.clearInterval(timer);
    };
  }, [pathname]);

  const byStatus = stats?.by_status;
  const intakeCount = byStatus
    ? (byStatus.pending ?? 0) + (byStatus.extracting ?? 0)
    : null;
  const extractCount = byStatus ? (byStatus.extracting ?? 0) : null;
  const validateCount = byStatus ? (byStatus.validating ?? 0) : null;
  const routeCount = byStatus ? (byStatus.awaiting_approval ?? 0) : null;
  const holdStageCount = byStatus ? (byStatus.needs_review ?? 0) : null;

  const openQueueCount = byStatus
    ? (byStatus.pending ?? 0) +
      (byStatus.extracting ?? 0) +
      (byStatus.validating ?? 0) +
      (byStatus.awaiting_approval ?? 0) +
      (byStatus.needs_review ?? 0)
    : null;
  const holdsCount = byStatus
    ? (byStatus.awaiting_approval ?? 0) + (byStatus.needs_review ?? 0)
    : null;

  const stages = [
    { label: "INTAKE", count: intakeCount, alert: false },
    { label: "EXTRACT", count: extractCount, alert: false },
    { label: "VALIDATE", count: validateCount, alert: false },
    { label: "ROUTE", count: routeCount, alert: false },
    {
      label: "HOLD",
      count: holdStageCount,
      alert: (holdStageCount ?? 0) > 0,
    },
  ];

  return (
    <header className="sticky top-0 z-40 print:hidden">
      {/* 56px structural-green shell rail */}
      <div className="shell-rail bg-structure text-structure-ink shadow-[0_1px_0_rgba(20,17,15,0.06)]">
        <div className="mx-auto flex h-[56px] max-w-[1680px] items-center gap-3 px-4 sm:gap-6 lg:px-6">
          <Link
            href="/"
            className="flex min-h-[32px] shrink-0 items-center gap-2 text-structure-ink"
            aria-label="InvoiceFlow home"
          >
            <Guilloche
              rule="shell"
              confidence={1}
              seed="InvoiceFlow"
              size={28}
              className="[&_circle]:fill-structure-ink [&_circle]:stroke-structure-ink [&_path]:stroke-structure-ink"
            />
            <span className="hidden font-display text-[20px] leading-none text-structure-ink sm:inline">
              InvoiceFlow
            </span>
          </Link>

          <nav
            className="flex min-w-0 items-center gap-2 sm:gap-5"
            aria-label="Primary navigation"
          >
            {NAV_LINKS.map((link) => {
              const active =
                link.href === "/"
                  ? pathname === "/"
                  : pathname.startsWith(link.href);
              return (
                <Link
                  key={link.href}
                  href={link.href}
                  aria-current={active ? "page" : undefined}
                  className={`inline-flex min-h-[32px] items-center px-1 font-ui text-[13.5px] font-medium whitespace-nowrap transition-opacity duration-150 ${
                    active
                      ? "text-structure-ink underline decoration-structure-ink decoration-2 underline-offset-4"
                      : "text-structure-ink opacity-70 hover:opacity-100"
                  }`}
                >
                  {link.label}
                </Link>
              );
            })}
          </nav>

          <div className="ml-auto hidden shrink-0 items-center gap-3 sm:flex sm:gap-5">
            <div className="hidden items-center gap-5 md:inline-flex">
              <Link
                href="/"
                className="inline-flex min-h-[32px] items-center gap-1.5 font-mono text-structure-ink"
                title="Open queue instruments"
              >
                <span className="text-[11px] font-medium uppercase tracking-[0.08em] text-structure-ink/75">
                  QUEUE
                </span>{" "}
                <span className="text-[13px] font-medium tabular-nums">
                  {pad2(openQueueCount)}
                </span>
                <span className="sr-only">
                  {openQueueCount === null
                    ? " count unavailable"
                    : ` open queue item${openQueueCount === 1 ? "" : "s"}`}
                </span>
              </Link>

              <Link
                href="/approvals"
                className="inline-flex min-h-[32px] items-center gap-1.5 font-mono text-structure-ink"
                title="Invoices held for human decision"
              >
                <span className="text-[11px] font-medium uppercase tracking-[0.08em] text-structure-ink/75">
                  HOLDS
                </span>{" "}
                <span
                  className={`text-[13px] font-medium tabular-nums ${
                    (holdsCount ?? 0) > 0
                      ? "rounded-[2px] bg-caution-wash px-1.5 py-[1px] text-ink"
                      : ""
                  }`}
                >
                  {pad2(holdsCount)}
                </span>
                <span className="sr-only">
                  {holdsCount === null
                    ? " count unavailable"
                    : ` invoice${holdsCount === 1 ? "" : "s"} held`}
                </span>
              </Link>
            </div>

            <div
              className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-[2px] border border-structure-ink/35 bg-structure-ink/10 font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-structure-ink sm:flex"
              title="AP Clerk workstation"
              aria-label="AP Clerk"
            >
              CLK
            </div>
          </div>
        </div>
      </div>

      {/* 40px encoded pipeline strip */}
      <div className="shell-strip border-b border-rule bg-paper">
        <div className="mx-auto flex min-h-[40px] max-w-[1680px] flex-wrap items-center gap-x-3 gap-y-1 px-4 py-1.5 font-mono text-[11px] uppercase tracking-[0.08em] tabular-nums sm:flex-nowrap sm:py-0 lg:px-6">
          <span className="hidden font-medium text-ink-2 sm:inline">
            PIPELINE
          </span>
          <span
            aria-hidden="true"
            className="hidden h-3 w-px bg-rule-paper sm:inline-block"
          />
          {stages.map((stage, i) => (
            <span key={stage.label} className="inline-flex items-center gap-1.5">
              {i > 0 && (
                <span
                  aria-hidden="true"
                  className="mr-1.5 hidden text-ink-2 sm:inline"
                >
                  ·
                </span>
              )}
              <span className="text-ink-2">{stage.label}</span>
              <span
                className={`font-medium ${
                  stage.alert ? "text-hold" : "text-ink"
                }`}
              >
                {pad2(stage.count)}
              </span>
            </span>
          ))}
        </div>
      </div>
    </header>
  );
}
