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
let refreshInFlight: Promise<boolean> | null = null;

try {
  if (typeof window !== "undefined") localStorage.removeItem(LEGACY_REFRESH_KEY);
} catch {
  /* storage unavailable */
}

/** An API failure that keeps the HTTP status (0 = network/CORS failure). */
export class ApiError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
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

async function refreshSession(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;
  refreshInFlight = (async () => {
    try {
      // The httpOnly refresh cookie is sent automatically (same origin).
      const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        headers: COOKIE_HEADER,
        credentials: "same-origin",
      });
      if (!response.ok) {
        clearTokens();
        return false;
      }
      const data = (await response.json()) as { access_token: string };
      setToken(data.access_token);
      return true;
    } catch {
      return false;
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
  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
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
  if (resp.status === 401 && auth && retry && await refreshSession()) {
    return request<T>(path, options, false);
  }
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
  if (resp.status === 401 && retry && (await refreshSession())) {
    return rawFetch(path, init, false);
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
  if (!resp.ok) throw new ApiError(`Request failed (${resp.status})`, resp.status);
  return resp.blob();
}

export async function api<T = unknown>(
  path: string,
  options: { method?: string; body?: unknown; auth?: boolean } = {},
): Promise<T> {
  return request<T>(path, options, true);
}
