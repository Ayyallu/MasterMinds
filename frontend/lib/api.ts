// Shared API client for the admin and student portals.
//
// Calls go to this app's own /api proxy (app/api/[...path]/route.ts), so the
// refresh token can live in an httpOnly, SameSite=Strict cookie that page
// scripts cannot read (US-06). Only the short-lived access token is kept in
// localStorage.
export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api";

const TOKEN_KEY = "mm_access_token";
/** Older builds kept the refresh token here; it is removed on load. */
const LEGACY_REFRESH_KEY = "mm_refresh_token";
/** Asks the API to set the refresh token as a cookie instead of returning it. */
const COOKIE_HEADER = { "X-Refresh-Cookie": "1" };
let refreshInFlight: Promise<RefreshResult> | null = null;
let expiredRedirectStarted = false;

/** True once the session-expired redirect has started (other redirects stand down). */
export function sessionExpiredRedirecting(): boolean {
  return expiredRedirectStarted;
}

/** ok: new access token; rejected: the server ended the session; offline: try again later. */
type RefreshResult = "ok" | "rejected" | "offline";

try {
  if (typeof window !== "undefined") localStorage.removeItem(LEGACY_REFRESH_KEY);
} catch {
  /* storage unavailable */
}

/** An API failure that keeps the HTTP status (0 = network/CORS failure). */
export class ApiError extends Error {
  readonly status: number;
  /** The rest of the refusal, such as `locked_until`. */
  readonly data: unknown;
  constructor(message: string, status: number, data: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

/** US-124: refused because of an exam; `until` is null when it has no end time. */
export function examLock(err: unknown): { until: string | null } | null {
  const data = err instanceof ApiError ? (err.data as { locked?: boolean; locked_until?: string | null } | null) : null;
  return data?.locked ? { until: data.locked_until ?? null } : null;
}

/** True only when the server rejected the credentials (expired/revoked session). */
export function isAuthFailure(err: unknown): boolean {
  return err instanceof ApiError && err.status === 401;
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* ignore storage errors (private mode, etc.) */
  }
}

/** Forget the access token in this tab (the refresh cookie stays until signOut). */
export function clearTokens(): void {
  setToken(null);
}

/** End the session: the server revokes the refresh token and clears its cookie. */
export async function signOutSession(): Promise<void> {
  setToken(null);
  try {
    await fetch(`${API_BASE_URL}/auth/logout`, { method: "POST", credentials: "same-origin" });
  } catch {
    /* offline: the cookie expires on its own */
  }
}

/**
 * The session is over (the refresh cookie was refused): forget the access token
 * and send the user to sign in again, back to this page afterwards. The sign-in
 * page says the session expired. Unsaved exam answers stay on the device.
 */
export function handleSessionExpired(): void {
  clearTokens();
  if (typeof window === "undefined" || expiredRedirectStarted) return;
  const { pathname, search } = window.location;
  if (pathname.startsWith("/login")) return;
  expiredRedirectStarted = true;
  const params = new URLSearchParams({ expired: "1" });
  if (pathname !== "/") params.set("next", pathname + search);
  window.location.replace(`/login?${params.toString()}`);
}

async function refreshSession(): Promise<RefreshResult> {
  if (refreshInFlight) return refreshInFlight;
  refreshInFlight = (async () => {
    try {
      // The httpOnly refresh cookie is sent automatically (same origin).
      const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        headers: COOKIE_HEADER,
        credentials: "same-origin",
      });
      if (response.status === 401 || response.status === 403) {
        clearTokens();
        return "rejected";
      }
      if (!response.ok) return "offline"; // server starting or failing: keep the session
      const data = (await response.json()) as { access_token: string };
      setToken(data.access_token);
      return "ok";
    } catch {
      return "offline";
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

async function request<T>(
  path: string,
  options: { method?: string; body?: unknown; auth?: boolean },
  retry: boolean,
): Promise<T> {
  const { method = "GET", body, auth = true } = options;
  const headers: Record<string, string> = { "Content-Type": "application/json", ...COOKIE_HEADER };
  const token = auth ? getToken() : null;
  if (token) headers.Authorization = `Bearer ${token}`;
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Cannot reach the server. Please try again in a moment.", 0);
  }
  if (resp.status === 401 && token && retry) {
    const refreshed = await refreshSession();
    if (refreshed === "ok") return request<T>(path, options, false);
    if (refreshed === "rejected") handleSessionExpired();
  }
  const text = await resp.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!resp.ok) throw new ApiError(errorMessage(data, resp.status), resp.status, data);
  return data as T;
}

/** Turn a FastAPI error body into a readable message (incl. 422 field errors). */
function errorMessage(data: unknown, status: number): string {
  const detail =
    data && typeof data === "object" && "detail" in data
      ? (data as { detail?: unknown }).detail
      : null;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => {
        const field = Array.isArray(d.loc) ? String(d.loc[d.loc.length - 1] ?? "") : "";
        const msg = (d.msg ?? "Invalid value").replace(/^Value error, /, "");
        return field && field !== "body" ? `${field.replaceAll("_", " ")}: ${msg}` : msg;
      })
      .join("; ");
  }
  return `Request failed (${status})`;
}

/** Authenticated fetch for non-JSON bodies (uploads, binary downloads). */
async function rawFetch(path: string, init: RequestInit, retry = true): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  if (resp.status === 401 && token && retry) {
    const refreshed = await refreshSession();
    if (refreshed === "ok") return rawFetch(path, init, false);
    if (refreshed === "rejected") handleSessionExpired();
  }
  return resp;
}

/** Upload a multipart form (e.g. a logo). Returns parsed JSON. */
export async function apiUpload<T = unknown>(path: string, form: FormData, method = "PUT"): Promise<T> {
  const resp = await rawFetch(path, { method, body: form });
  const text = await resp.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!resp.ok) throw new ApiError(errorMessage(data, resp.status), resp.status);
  return data as T;
}

/** Download an authenticated binary resource (e.g. an image) as a Blob. */
export async function apiBlob(path: string): Promise<Blob> {
  const resp = await rawFetch(path, { method: "GET" });
  if (!resp.ok) {
    const data = (await resp.json().catch(() => null)) as { detail?: unknown } | null;
    const message = typeof data?.detail === "string" ? data.detail : `Request failed (${resp.status})`;
    throw new ApiError(message, resp.status, data);
  }
  return resp.blob();
}

export async function api<T = unknown>(
  path: string,
  options: { method?: string; body?: unknown; auth?: boolean } = {},
): Promise<T> {
  return request<T>(path, options, true);
}
