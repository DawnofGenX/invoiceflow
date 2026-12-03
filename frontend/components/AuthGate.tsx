"use client";

import { useEffect, type ReactNode } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useSession } from "@/lib/auth";
import { Guilloche } from "@/components/Guilloche";
import { PaperPanel } from "@/components/PaperPanel";

export default function AuthGate({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const router = useRouter();
  const { status } = useSession();

  const isLoginRoute = pathname === "/login" || pathname.startsWith("/login/");
  const query = searchParams.toString();
  const nextPath = query ? `${pathname}?${query}` : pathname || "/";

  useEffect(() => {
    if (isLoginRoute) return;
    if (status === "anonymous") {
      router.replace(`/login?next=${encodeURIComponent(nextPath)}`);
    }
  }, [isLoginRoute, nextPath, router, status]);

  if (isLoginRoute) {
    return <>{children}</>;
  }

  if (status === "loading" || status === "anonymous") {
    return (
      <div className="mx-auto max-w-[520px] py-6">
        <PaperPanel
          title="Checking session"
          meta={
            status === "anonymous"
              ? "No active credential — redirecting to sign-in"
              : "Verifying active credential on the register"
          }
          seal={
            <Guilloche
              rule="session"
              confidence={null}
              seed="auth-gate"
              size={40}
            />
          }
        >
          <p className="font-mono text-[12px] text-ink-2">
            {status === "anonymous"
              ? "Opening /login…"
              : "Confirming session with /api/auth/me…"}
          </p>
        </PaperPanel>
      </div>
    );
  }

  return <>{children}</>;
}
