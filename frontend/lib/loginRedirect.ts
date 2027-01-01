/** Where sign-in sends people, and how signed-out pages get there (US-47). */
import { sessionExpiredRedirecting } from "./api";

/** Only same-origin paths inside the app; anything else falls back to the role default. */
export function safeNext(raw: string | null | undefined): string | null {
  if (!raw?.startsWith("/")) return null;
  // Read it as the browser will: it drops tabs and line breaks and takes "\" for
  // "/", so "/<tab>/other.site" is an address of another site.
  const origin = window.location.origin;
  let url: URL;
  try {
    url = new URL(raw, origin);
  } catch {
    return null;
  }
  if (url.origin !== origin || url.pathname.startsWith("//")) return null;
  if (url.pathname.startsWith("/login") || url.pathname.startsWith("/api/")) return null;
  return url.pathname + url.search + url.hash;
}

/** The dashboard for a signed-in user: students to /student, everyone else to /admin. */
export function homeFor(me: { roles: string[]; is_super_admin: boolean }): string {
  const studentOnly = !me.is_super_admin && me.roles.length > 0 && me.roles.every((r) => r === "student");
  return studentOnly ? "/student" : "/admin";
}

/** Send a signed-out visitor to /login, returning to the current page afterwards. */
export function redirectToLogin(): void {
  // The API client is already sending the user to sign in with a "session expired" note.
  if (typeof window === "undefined" || sessionExpiredRedirecting()) return;
  const here = window.location.pathname + window.location.search;
  window.location.replace(`/login?next=${encodeURIComponent(here)}`);
}

/** Sign out, then show the sign-in page (no return path: the next person may be someone else). */
export async function signOutToLogin(signOut: () => Promise<void>): Promise<void> {
  await signOut();
  if (typeof window !== "undefined") window.location.replace("/login");
}
