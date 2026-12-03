"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import { Guilloche } from "@/components/Guilloche";
import { api, type DashboardStats } from "@/lib/api";
import { logout, useSession } from "@/lib/auth";

const NAV_LINKS = [
  { href: "/", label: "Queue" },
  { href: "/upload", label: "Upload" },
  { href: "/approvals", label: "Approvals" },
  { href: "/audit", label: "Transparency" },
  { href: "/vendors", label: "Vendors" },
] as const;

function pad2(n: number | null): string {
  if (n === null) return "—";
  return String(n).padStart(2, "0");
}

function initialsFor(name: string): string {
  const parts = name
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] ?? ""}${parts[parts.length - 1][0] ?? ""}`.toUpperCase();
}

export default function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const { status, user } = useSession();
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  // The dev prerender can hand back a shell for a different route, so the active
  // marker is applied after mount instead of during hydration.
  const mounted = useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );

  const isAuthenticated = status === "authenticated";

  useEffect(() => {
    if (!isAuthenticated) return;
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
  }, [isAuthenticated, pathname]);

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await logout();
    } finally {
      setSigningOut(false);
      router.replace("/login");
    }
  }

  const activeStats = isAuthenticated ? stats : null;
  const byStatus = activeStats?.by_status;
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
        <div className="mx-auto flex h-[56px] max-w-[1680px] items-center gap-2 px-3 sm:gap-5 sm:px-4 lg:px-6">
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
            className="flex min-w-0 items-center gap-1.5 sm:gap-4 lg:gap-5"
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
                  aria-current={mounted && active ? "page" : undefined}
                  className={`inline-flex min-h-[32px] items-center px-0.5 font-ui text-[12px] font-medium whitespace-nowrap transition-opacity duration-150 sm:px-1 sm:text-[13.5px] ${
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

          <div className="ml-auto hidden shrink-0 items-center gap-3 sm:flex sm:gap-4 lg:gap-5">
            <div className="hidden items-center gap-4 md:inline-flex lg:gap-5">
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

            {isAuthenticated && user && (
              <div className="flex items-center gap-2.5">
                <div
                  className="flex items-center gap-2"
                  title={`${user.name} · ${user.role}`}
                >
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[2px] border border-structure-ink/35 bg-structure-ink/10 font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-structure-ink">
                    {initialsFor(user.name)}
                  </span>
                  <div className="hidden min-w-0 leading-tight lg:block">
                    <p className="max-w-[150px] truncate font-ui text-[12.5px] font-medium text-structure-ink">
                      {user.name}
                    </p>
                    <p className="font-mono text-[10px] uppercase tracking-[0.08em] text-structure-ink/80">
                      {user.role}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleSignOut()}
                  disabled={signingOut}
                  className="min-h-[32px] shrink-0 rounded-[3px] border border-structure-ink/35 px-2.5 py-1 font-mono text-[11px] uppercase tracking-[0.06em] text-structure-ink transition-colors duration-150 hover:bg-structure-ink/15 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {signingOut ? "Signing out…" : "Sign out"}
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Mobile actor bar (<640px) so 390px never overflows */}
        {isAuthenticated && user && (
          <div className="border-t border-structure-ink/15 px-4 py-1.5 sm:hidden">
            <div className="mx-auto flex max-w-[1680px] items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-2">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-[2px] border border-structure-ink/35 bg-structure-ink/10 font-mono text-[10px] font-medium uppercase tracking-[0.06em] text-structure-ink">
                  {initialsFor(user.name)}
                </span>
                <span className="min-w-0 truncate font-ui text-[12.5px] font-medium text-structure-ink">
                  {user.name}
                </span>
                <span className="shrink-0 rounded-[2px] border border-structure-ink/30 px-1.5 py-[1px] font-mono text-[10px] uppercase tracking-[0.06em] text-structure-ink/90">
                  {user.role}
                </span>
              </div>
              <button
                type="button"
                onClick={() => void handleSignOut()}
                disabled={signingOut}
                className="min-h-[32px] shrink-0 rounded-[3px] border border-structure-ink/35 px-2.5 py-1 font-mono text-[11px] uppercase tracking-[0.06em] text-structure-ink transition-colors duration-150 hover:bg-structure-ink/15 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {signingOut ? "Signing out…" : "Sign out"}
              </button>
            </div>
          </div>
        )}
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
