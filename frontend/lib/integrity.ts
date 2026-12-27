/* US-18 (gap #10): record when a student leaves the exam tab for 3+ seconds.
   Evidence for a College Admin to review, never an automatic penalty. Events
   are queued in localStorage so a dropped connection does not lose them, and
   carry a random id so a retried batch is not counted twice. */
import { api } from "@/lib/api";

export const MIN_SECONDS = 3;
const BATCH = 50;

export type IntegrityEvent = { client_event_id: string; started_at: string; duration_seconds: number };

const key = (attemptId: string | number) => `mm_integrity_${attemptId}`;

function read(attemptId: string | number): IntegrityEvent[] {
  try {
    const raw = localStorage.getItem(key(attemptId));
    const list = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

function write(attemptId: string | number, list: IntegrityEvent[]): void {
  try {
    if (list.length) localStorage.setItem(key(attemptId), JSON.stringify(list));
    else localStorage.removeItem(key(attemptId));
  } catch {
    /* storage blocked: events stay in memory only for this call */
  }
}

export function newId(): string {
  const c = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID().replace(/-/g, "");
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;
}

/** Sends queued events; keeps them for later when the request fails. */
export async function flushIntegrity(attemptId: string | number): Promise<void> {
  const pending = read(attemptId);
  if (!pending.length) return;
  const batch = pending.slice(0, BATCH);
  try {
    await api(`/attempts/${attemptId}/integrity-events`, { method: "POST", body: { events: batch } });
  } catch (err) {
    // 404/409/422: the server will never take these (attempt ended or invalid), so drop them.
    const status = (err as { status?: number }).status;
    if (!status || status >= 500 || status === 408 || status === 429 || status === 401) return;
  }
  const sent = new Set(batch.map((e) => e.client_event_id));
  write(attemptId, read(attemptId).filter((e) => !sent.has(e.client_event_id)));
}

/**
 * Starts watching the tab; returns a function that stops watching.
 * `serverOffset` gives the milliseconds to add to this device's clock to get
 * the server's time: the server skips events outside the attempt, so a wrong
 * device clock would lose them.
 */
export function watchTabLeaving(attemptId: string | number, serverOffset: () => number): () => void {
  let hiddenAt: number | null = document.visibilityState === "hidden" ? Date.now() : null;
  let offset = serverOffset();
  const onChange = () => {
    if (document.visibilityState === "hidden") {
      hiddenAt = Date.now();
      offset = serverOffset();
      return;
    }
    if (hiddenAt === null) return;
    const seconds = Math.round((Date.now() - hiddenAt) / 1000);
    const startedAt = new Date(hiddenAt + offset).toISOString();
    hiddenAt = null;
    if (seconds < MIN_SECONDS) return;
    write(attemptId, [...read(attemptId), { client_event_id: newId(), started_at: startedAt, duration_seconds: seconds }]);
    void flushIntegrity(attemptId);
  };
  const onOnline = () => void flushIntegrity(attemptId);
  document.addEventListener("visibilitychange", onChange);
  window.addEventListener("online", onOnline);
  void flushIntegrity(attemptId); // anything left from an earlier visit
  return () => {
    document.removeEventListener("visibilitychange", onChange);
    window.removeEventListener("online", onOnline);
  };
}
