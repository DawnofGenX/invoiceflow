"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";
export const TOKEN_STORAGE_KEY = "if_token";

const AUTH_EVENT = "invoiceflow:auth";

export type UserRole = "viewer" | "manager" | "admin";

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  role: UserRole | string;
}

export interface Authority {
  level: number;
  role: UserRole | string;
  max_single_approval: number | null;
  can_sign_dual: boolean;
  can_upload: boolean;
  can_administer: boolean;
}

export interface LoginResponse {
  user: AuthUser;
  authority: Authority;
  token: string;
  expires_at: string;
}

export interface MeResponse {
  user: AuthUser;
  authority: Authority;
}

export interface DemoUser {
  email: string;
  name: string;
  role: UserRole | string;
  password: string;
}

export type SessionStatus = "loading" | "authenticated" | "anonymous";

export interface SessionState {
  status: SessionStatus;
  user: AuthUser | null;
  authority: Authority | null;
  refresh: () => Promise<void>;
}

export class AuthError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "AuthError";
    this.status = status;
  }
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

function setToken(token: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } catch {
    // Storage may be unavailable in restricted contexts; httpOnly cookie still applies.
  }
}

export function clearToken(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors.
  }
}

export function notifyAuthChanged(detail?: MeResponse | null): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(AUTH_EVENT, { detail }));
}

export function authHeaders(): Record<string, string> {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function parseErrorDetail(res: Response): Promise<string> {
  const text = await res.text();
  if (!text) return `${res.status} ${res.statusText}`;
  try {
    const parsed = JSON.parse(text) as { detail?: unknown };
    if (typeof parsed.detail === "string" && parsed.detail.trim()) {
      return parsed.detail;
    }
  } catch {
    // Use raw response text when body is not JSON.
  }
  return text;
}

export async function login(
  email: string,
  password: string,
): Promise<LoginResponse> {
  const res = await fetch(`${API_URL}/api/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) {
    throw new AuthError(res.status, await parseErrorDetail(res));
  }
  const data = (await res.json()) as LoginResponse;
  if (data.token) {
    setToken(data.token);
  }
  notifyAuthChanged({ user: data.user, authority: data.authority });
  return data;
}

export async function logout(): Promise<void> {
  try {
    const res = await fetch(`${API_URL}/api/auth/logout`, {
      method: "POST",
      credentials: "include",
      headers: authHeaders(),
      // The caller navigates to /login straight after this promise settles; keepalive
      // lets the 204 land even if the document starts tearing down, which otherwise
      // surfaces as a net::ERR_ABORTED entry on the logout request.
      keepalive: true,
    });
    // Drain the (empty) body so the request is fully complete before navigation.
    await res.arrayBuffer().catch(() => undefined);
  } finally {
    clearToken();
    notifyAuthChanged(null);
  }
}

export async function me(): Promise<MeResponse> {
  const res = await fetch(`${API_URL}/api/auth/me`, {
    method: "GET",
    credentials: "include",
    headers: authHeaders(),
  });
  if (res.status === 401) {
    clearToken();
    throw new AuthError(401, await parseErrorDetail(res));
  }
  if (!res.ok) {
    throw new AuthError(res.status, await parseErrorDetail(res));
  }
  return (await res.json()) as MeResponse;
}

export async function demoUsers(): Promise<DemoUser[]> {
  const res = await fetch(`${API_URL}/api/auth/demo-users`, {
    method: "GET",
    credentials: "include",
    headers: authHeaders(),
  });
  if (res.status === 404) {
    return [];
  }
  if (!res.ok) {
    throw new AuthError(res.status, await parseErrorDetail(res));
  }
  const data = (await res.json()) as
    | DemoUser[]
    | { users?: DemoUser[]; accounts?: DemoUser[] };
  if (Array.isArray(data)) return data;
  if (Array.isArray(data.users)) return data.users;
  if (Array.isArray(data.accounts)) return data.accounts;
  return [];
}

interface InternalSession {
  status: SessionStatus;
  user: AuthUser | null;
  authority: Authority | null;
}

/** No-op subscription: token presence is read on render, not pushed. */
const subscribeToken = () => () => {};

export function useSession(): SessionState {
  const [session, setSession] = useState<InternalSession>({
    status: "loading",
    user: null,
    authority: null,
  });

  const refresh = useCallback(async () => {
    try {
      const data = await me();
      setSession({
        status: "authenticated",
        user: data.user,
        authority: data.authority,
      });
    } catch (err) {
      if (err instanceof AuthError && err.status === 401) {
        clearToken();
      }
      setSession({
        status: "anonymous",
        user: null,
        authority: null,
      });
    }
  }, []);

  useEffect(() => {
    let live = true;

    // Probe only when this browser holds a bearer token: an anonymous visitor is
    // redirected to /login by AuthGate, and a probe here would print a guaranteed
    // 401 into the console on every first load.
    const onLoginRoute =
      typeof window !== "undefined" && window.location.pathname.startsWith("/login");

    if (!onLoginRoute && getToken()) {
      me()
        .then((data) => {
          if (!live) return;
          setSession({
            status: "authenticated",
            user: data.user,
            authority: data.authority,
          });
        })
        .catch((err) => {
          if (!live) return;
          if (err instanceof AuthError && err.status === 401) {
            clearToken();
          }
          setSession({
            status: "anonymous",
            user: null,
            authority: null,
          });
        });
    }

    const onAuthEvent = (event: Event) => {
      if (!live) return;
      const custom = event as CustomEvent<MeResponse | null | undefined>;
      if (custom.detail === null) {
        setSession({ status: "anonymous", user: null, authority: null });
      } else if (custom.detail?.user) {
        setSession({
          status: "authenticated",
          user: custom.detail.user,
          authority: custom.detail.authority,
        });
      } else {
        void refresh();
      }
    };

    const onStorage = (event: StorageEvent) => {
      if (!live) return;
      if (event.key === TOKEN_STORAGE_KEY) {
        void refresh();
      }
    };

    window.addEventListener(AUTH_EVENT, onAuthEvent);
    window.addEventListener("storage", onStorage);
    return () => {
      live = false;
      window.removeEventListener(AUTH_EVENT, onAuthEvent);
      window.removeEventListener("storage", onStorage);
    };
  }, [refresh]);

  // Token presence is the client's session marker (localStorage). Reading it as
  // an external store lets an anonymous visitor resolve to "anonymous" without a
  // setState inside the effect, which react-hooks/set-state-in-effect forbids.
  // The if_session cookie exists only for requests that cannot carry an
  // Authorization header (SSE, exports) and is not visible to JavaScript.
  const hasToken = useSyncExternalStore(
    subscribeToken,
    () => Boolean(getToken()),
    () => null,
  );

  const status: SessionStatus =
    session.status === "authenticated"
      ? "authenticated"
      : hasToken === null
        ? "loading"
        : hasToken
          ? session.status
          : "anonymous";

  return {
    status,
    user: session.user,
    authority: session.authority,
    refresh,
  };
}
