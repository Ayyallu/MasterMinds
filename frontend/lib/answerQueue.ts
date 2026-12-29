// Offline-safe autosave helpers for the student attempt page (US-19).
//
// Unsaved answers are mirrored to localStorage per attempt so a reload or a
// browser restart does not lose them, and failed saves are retried with
// backoff without the student touching anything.
import { ApiError } from "./api";

export type Answer = { selected_option_ids?: number[]; numerical_value?: string; text?: string };
export type AnswerMap = Record<number, Answer>;

const KEY_PREFIX = "mm_pending_answers_";

function key(attemptId: number | string): string {
  return `${KEY_PREFIX}${attemptId}`;
}

/** Answers saved on this device but not yet confirmed by the server. */
export function loadPending(attemptId: number | string): AnswerMap {
  try {
    const raw = localStorage.getItem(key(attemptId));
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out: AnswerMap = {};
    for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
      const id = Number(k);
      if (!Number.isInteger(id) || !v || typeof v !== "object") continue;
      const a = v as Answer;
      const answer: Answer = {};
      if (Array.isArray(a.selected_option_ids) && a.selected_option_ids.every((n) => Number.isInteger(n))) {
        answer.selected_option_ids = a.selected_option_ids;
      }
      if (typeof a.numerical_value === "string") answer.numerical_value = a.numerical_value;
      if (typeof a.text === "string") answer.text = a.text; // US-11: short answer or essay
      out[id] = answer;
    }
    return out;
  } catch {
    return {};
  }
}

export function savePending(attemptId: number | string, pending: AnswerMap): void {
  try {
    if (Object.keys(pending).length === 0) localStorage.removeItem(key(attemptId));
    else localStorage.setItem(key(attemptId), JSON.stringify(pending));
  } catch {
    /* storage full or blocked: the in-memory queue still retries */
  }
}

export function clearPending(attemptId: number | string): void {
  try {
    localStorage.removeItem(key(attemptId));
  } catch {
    /* ignore */
  }
}

/** Ids whose current answer differs from the last server-confirmed copy. */
export function dirtyIds(
  answers: AnswerMap,
  lastSaved: Record<string, string>,
  isReady: (a: Answer, id: number) => boolean = () => true,
): number[] {
  return Object.keys(answers)
    .map(Number)
    .filter((id) => {
      const a = answers[id];
      return a !== undefined && isReady(a, id) && lastSaved[String(id)] !== JSON.stringify(a);
    });
}

/** The subset of `answers` that is still unsaved, for persisting locally. */
export function pendingSubset(answers: AnswerMap, lastSaved: Record<string, string>): AnswerMap {
  const out: AnswerMap = {};
  for (const id of dirtyIds(answers, lastSaved)) out[id] = answers[id];
  return out;
}

/**
 * Overlay unsaved local answers on the server's copy. Only questions that are
 * in this attempt are kept, so stale or tampered entries are dropped.
 */
export function mergeRestored(server: AnswerMap, pending: AnswerMap, questionIds: number[]): AnswerMap {
  const allowed = new Set(questionIds);
  const merged: AnswerMap = { ...server };
  for (const [k, v] of Object.entries(pending)) {
    const id = Number(k);
    if (allowed.has(id)) merged[id] = v;
  }
  return merged;
}

/** Retry delay after `failures` consecutive failures: 1s, 2s, 4s, 8s, then 15s. */
export function backoffMs(failures: number): number {
  const n = Math.max(1, failures);
  return Math.min(15000, 1000 * 2 ** (n - 1));
}

/**
 * Whether a failed save is worth retrying automatically. Network failures,
 * timeouts, rate limits and server errors are transient; a closed attempt
 * (409), a rejected answer (400, 422) or an expired session (401) are not.
 */
export function isRetryable(err: unknown): boolean {
  if (!(err instanceof ApiError)) return true;
  const s = err.status;
  return s === 0 || s === 408 || s === 425 || s === 429 || s >= 500;
}
