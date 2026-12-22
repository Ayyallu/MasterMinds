"use client";

import { useEffect, useRef, useState } from "react";

import { API_BASE_URL } from "@/lib/api";
import { tr } from "@/lib/i18n";

const BASE_INTERVAL_MS = 10_000;
const MAX_INTERVAL_MS = 60_000;
const REQUEST_TIMEOUT_MS = 5_000;

type Status = "checking" | "ok" | "unavailable";

export default function HealthStatus() {
  const [status, setStatus] = useState<Status>("checking");

  // Mutable refs so the single polling loop can read current state without
  // being re-created on every change.
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inFlightRef = useRef<AbortController | null>(null);
  const failuresRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;

    const clearTimer = () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };

    const scheduleNext = () => {
      clearTimer();
      if (document.hidden) return; // don't poll while the tab is hidden
      // Exponential backoff on consecutive failures, capped.
      const backoff = Math.min(
        BASE_INTERVAL_MS * 2 ** Math.max(0, failuresRef.current - 1),
        MAX_INTERVAL_MS,
      );
      const delay = failuresRef.current > 0 ? backoff : BASE_INTERVAL_MS;
      timerRef.current = setTimeout(poll, delay);
    };

    async function poll() {
      // Prevent overlapping requests: abort nothing, just skip if one is live.
      if (inFlightRef.current) return;
      if (document.hidden) return;

      const controller = new AbortController();
      inFlightRef.current = controller;
      const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

      try {
        const resp = await fetch(`${API_BASE_URL}/health`, {
          signal: controller.signal,
        });
        const data = await resp.json().catch(() => null);
        if (!mountedRef.current) return;
        if (resp.ok && data?.status === "ok") {
          failuresRef.current = 0;
          setStatus("ok");
        } else {
          failuresRef.current += 1;
          setStatus("unavailable");
        }
      } catch {
        if (!mountedRef.current) return;
        failuresRef.current += 1;
        setStatus("unavailable");
      } finally {
        clearTimeout(timeout);
        inFlightRef.current = null;
        if (mountedRef.current) scheduleNext();
      }
    }

    const onVisibility = () => {
      if (document.hidden) {
        clearTimer();
      } else {
        // Refresh immediately when the tab becomes visible again.
        poll();
      }
    };

    document.addEventListener("visibilitychange", onVisibility);
    poll();

    return () => {
      mountedRef.current = false;
      document.removeEventListener("visibilitychange", onVisibility);
      clearTimer();
      inFlightRef.current?.abort();
      inFlightRef.current = null;
    };
  }, []);

  const label =
    status === "ok"
      ? tr("healthStatus.backendOnline")
      : status === "unavailable"
        ? tr("healthStatus.backendUnavailable")
        : tr("healthStatus.backendChecking");

  const color =
    status === "ok" ? "var(--success-500)" : status === "unavailable" ? "var(--danger-500)" : "var(--grey-400)";

  return (
    <span className="row gap-2 text-sm muted" role="status" style={{ display: "inline-flex" }}>
      <span
        aria-hidden
        style={{
          display: "inline-block",
          width: 8,
          height: 8,
          borderRadius: "50%",
          background: color,
        }}
      />
      {label}
    </span>
  );
}
