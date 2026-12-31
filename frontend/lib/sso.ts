/** US-53: signing in with the college's Google or Microsoft account. */
import { api } from "./api";

export type SsoProvider = "google" | "microsoft";
/** Names of the companies; they are the same in every language. */
export const SSO_NAMES: Record<SsoProvider, string> = { google: "Google", microsoft: "Microsoft" };

const KEY = "mm_sso";
type Begun = { ticket: string; next: string | null; college: string | null };

/** Which buttons the sign-in page shows; none when the server cannot say. */
export async function offeredProviders(college: string | null): Promise<SsoProvider[]> {
  try {
    const query = college ? `?college=${encodeURIComponent(college)}` : "";
    const { providers } = await api<{ providers: SsoProvider[] }>(`/public/sso${query}`, { auth: false });
    return providers.filter((p) => p in SSO_NAMES);
  } catch {
    return [];
  }
}

/** Leaves for the company's sign-in page. The ticket stays in this tab, so
 *  only the browser that began can finish. */
export async function beginSso(provider: SsoProvider, college: string | null): Promise<void> {
  const { url, ticket } = await api<{ url: string; ticket: string }>("/auth/sso/start", {
    method: "POST",
    auth: false,
    body: { provider },
  });
  const begun: Begun = { ticket, next: new URLSearchParams(window.location.search).get("next"), college };
  window.sessionStorage.setItem(KEY, JSON.stringify(begun));
  window.location.assign(url);
}

export function takeBegun(): Begun | null {
  try {
    const raw = window.sessionStorage.getItem(KEY);
    window.sessionStorage.removeItem(KEY);
    return raw ? (JSON.parse(raw) as Begun) : null;
  } catch {
    return null;
  }
}
