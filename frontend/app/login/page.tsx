"use client";

import { Suspense, useEffect, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { demoUsers, login, type DemoUser } from "@/lib/auth";
import { EncodedLine } from "@/components/EncodedLine";
import { Guilloche, sealCode } from "@/components/Guilloche";
import { PaperPanel } from "@/components/PaperPanel";

function safeNextTarget(raw: string | null): string {
  if (!raw) return "/";
  if (!raw.startsWith("/") || raw.startsWith("//")) return "/";
  return raw;
}

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextTarget = safeNextTarget(searchParams.get("next"));

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [activeActorEmail, setActiveActorEmail] = useState<string | null>(null);
  const [accounts, setAccounts] = useState<DemoUser[]>([]);

  useEffect(() => {
    let live = true;
    demoUsers()
      .then((list) => {
        if (live) setAccounts(list);
      })
      .catch(() => {
        if (live) setAccounts([]);
      });
    return () => {
      live = false;
    };
  }, []);

  async function submitCredentials(
    targetEmail: string,
    targetPassword: string,
    actorEmail?: string,
  ) {
    setSubmitting(true);
    setActiveActorEmail(actorEmail ?? null);
    setError(null);
    try {
      await login(targetEmail.trim(), targetPassword);
      router.replace(nextTarget);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Invalid email or password",
      );
      setSubmitting(false);
      setActiveActorEmail(null);
    }
  }

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    void submitCredentials(email, password);
  }

  const code = sealCode("auth_register", 1, "login-desk");

  return (
    <div className="mx-auto max-w-[460px] py-2 sm:py-6">
      <PaperPanel
        padded={false}
        className="border-t-structure"
        seal={
          <Guilloche
            rule="auth_register"
            confidence={1}
            seed="login-desk"
            size={40}
          />
        }
        title={
          <div>
            <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2">
              REGISTER ACCESS / AUTHENTICATION
            </p>
            <h1 className="mt-1 font-display text-[26px] font-normal leading-[1.15] text-ink">
              Sign in to the register
            </h1>
          </div>
        }
        meta="Authorised credentials determine upload and approval authority."
      >
        <form onSubmit={handleSubmit} className="space-y-4 p-4 sm:p-5">
          <div>
            <label
              htmlFor="login-email"
              className="block font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2"
            >
              Email
            </label>
            <input
              id="login-email"
              name="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={submitting}
              className="mt-1.5 min-h-[38px] w-full rounded-[2px] border border-rule bg-paper px-3 py-2 text-[13.5px] text-ink disabled:cursor-not-allowed disabled:opacity-60"
            />
          </div>

          <div>
            <label
              htmlFor="login-password"
              className="block font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2"
            >
              Password
            </label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting}
              className="mt-1.5 min-h-[38px] w-full rounded-[2px] border border-rule bg-paper px-3 py-2 text-[13.5px] text-ink disabled:cursor-not-allowed disabled:opacity-60"
            />
          </div>

          {error && (
            <p
              role="alert"
              className="rounded-[2px] border border-hold/35 bg-hold-wash px-3 py-2 font-mono text-[12px] text-hold"
            >
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="min-h-[38px] w-full rounded-[3px] bg-structure px-4 py-2 font-ui text-[13px] font-medium text-structure-ink transition-opacity duration-150 hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
          >
            {submitting && !activeActorEmail ? "Signing in…" : "Sign in"}
          </button>
        </form>

        {accounts.length > 0 && (
          <div className="border-t border-rule-paper bg-ground/35 p-4 sm:px-5">
            <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-ink-2">
              Demo accounts · one-click sign-in
            </p>
            <div className="mt-2.5 grid grid-cols-1 gap-2">
              {accounts.map((account) => {
                const busy = submitting && activeActorEmail === account.email;
                return (
                  <button
                    key={account.email}
                    type="button"
                    disabled={submitting}
                    onClick={() =>
                      void submitCredentials(
                        account.email,
                        account.password,
                        account.email,
                      )
                    }
                    className="flex min-h-[38px] w-full items-center justify-between gap-2 rounded-[3px] border border-rule bg-paper px-3 py-2 text-left transition-colors duration-150 hover:border-structure hover:bg-settled-wash/45 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    <span className="min-w-0 truncate font-ui text-[13px] font-medium text-ink">
                      {busy
                        ? `Signing in as ${account.name}…`
                        : `${account.name} · ${account.role}`}
                    </span>
                    <span className="num hidden shrink-0 text-[11px] text-ink-2 sm:inline">
                      {account.email}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        <EncodedLine
          sealCode={code}
          fields={[
            { label: "MODE", value: "HMAC-SHA256", w: 120 },
            { label: "WINDOW", value: "12H SESSION" },
          ]}
        />
      </PaperPanel>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-[460px] py-2 sm:py-6">
          <PaperPanel
            title="Sign in to the register"
            meta="Preparing authentication sheet…"
          >
            <p className="text-[13.5px] text-ink-2">Loading sign-in form…</p>
          </PaperPanel>
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
