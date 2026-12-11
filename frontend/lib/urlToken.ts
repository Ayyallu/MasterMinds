"use client";

import { useEffect, useState } from "react";

/**
 * Reads a one-time token from `?token=` and then removes it from the address
 * bar so it doesn't linger in history or get copied along with the page URL.
 */
export function useUrlToken(): string {
  const [token, setToken] = useState("");
  useEffect(() => {
    const url = new URL(window.location.href);
    const value = url.searchParams.get("token") ?? "";
    if (value) {
      setToken(value);
      url.searchParams.delete("token");
      window.history.replaceState(null, "", url.pathname + url.search);
    }
  }, []);
  return token;
}

/** Absolute link to a page of this app carrying a one-time token. */
export function tokenLink(path: string, token: string): string {
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  return `${origin}${path}?token=${encodeURIComponent(token)}`;
}
