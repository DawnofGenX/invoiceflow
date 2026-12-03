import type { Metadata } from "next";
import { Suspense } from "react";
import { DM_Mono, Inter_Tight, Libre_Caslon_Display } from "next/font/google";
import AuthGate from "@/components/AuthGate";
import Navbar from "@/components/Navbar";
import "./globals.css";

const libreCaslonDisplay = Libre_Caslon_Display({
  variable: "--font-caslon",
  subsets: ["latin"],
  weight: "400",
});

const interTight = Inter_Tight({
  variable: "--font-inter",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
});

const dmMono = DM_Mono({
  variable: "--font-dm-mono",
  subsets: ["latin"],
  weight: ["400", "500"],
});

export const metadata: Metadata = {
  title: "InvoiceFlow — explainable accounts payable",
  description:
    "Open-source, explainable multi-agent accounts payable. Every decision prints its own engraved seal derived from its rule, confidence, and identity.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${libreCaslonDisplay.variable} ${interTight.variable} ${dmMono.variable}`}
    >
      <body className="flex min-h-dvh flex-col bg-ground text-ink antialiased">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-2 focus:z-50 focus:rounded-[3px] focus:bg-paper focus:px-3 focus:py-2 focus:font-ui focus:text-[13px] focus:font-medium focus:text-ink"
        >
          Skip to main content
        </a>
        <Suspense
          fallback={
            <div
              aria-hidden="true"
              className="h-[96px] border-b border-rule bg-structure"
            />
          }
        >
          <Navbar />
        </Suspense>
        <main id="main-content" className="shell flex-1">
          <Suspense
            fallback={
              <div className="mx-auto max-w-[520px] py-6">
                <div className="rounded-[2px] border border-rule-paper bg-paper p-4 text-[13.5px] text-ink-2">
                  Checking session…
                </div>
              </div>
            }
          >
            <AuthGate>{children}</AuthGate>
          </Suspense>
        </main>
        <footer className="border-t border-rule px-4 py-3 text-[12px] text-ink-2 lg:px-6 print:hidden">
          <div className="mx-auto flex max-w-[1680px] flex-wrap items-center justify-between gap-2">
            <span>
              InvoiceFlow — explainable accounts payable · MIT licensed
            </span>
            <span className="font-mono text-[11px] uppercase tracking-[0.08em] text-ink-2">
              every decision sealed on the record
            </span>
          </div>
        </footer>
      </body>
    </html>
  );
}
