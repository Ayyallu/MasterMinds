"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { redirectToLogin } from "@/lib/loginRedirect";
import { sendSignals } from "@/lib/examSignal";
import { watchTabLeaving } from "@/lib/integrity";
import { ApiError, api, clearTokens, getToken } from "@/lib/api";
import {
  backoffMs,
  clearPending,
  dirtyIds,
  isRetryable,
  loadPending,
  mergeRestored,
  pendingSubset,
  savePending,
} from "@/lib/answerQueue";
import { Icon } from "@/components/icons";
import { Alert, Card, LoadingState, Spinner } from "@/components/ui";
import { type Answer, ExamScreen, isValidNumber, type Question } from "@/components/ExamScreen";
import { tr, useT } from "@/lib/i18n";

type Attempt = {
  id: number;
  exam_id: number;
  /** US-106: a practice attempt's result opens straight after submitting. */
  practice?: boolean;
  status: string;
  attempt_no: number;
  started_at: string;
  deadline_at: string;
  submitted_at: string | null;
  seconds_remaining: number;
  questions: Question[];
};
const RESYNC_RETRY_MS = 5000;
/** Date and performance.now() moving this far apart means sleep or a changed clock. */
const CLOCK_JUMP_MS = 3000;

/** US-51: flags are a personal reminder, kept on this device only. */
function flagKey(attemptId: string) {
  return `mm_flags_${attemptId}`;
}
function loadFlags(attemptId: string): number[] {
  try {
    const raw = window.localStorage.getItem(flagKey(attemptId));
    const ids = raw ? JSON.parse(raw) : [];
    return Array.isArray(ids) ? ids.filter((x) => typeof x === "number") : [];
  } catch {
    return [];
  }
}
function saveFlags(attemptId: string, ids: number[]) {
  try {
    if (ids.length) window.localStorage.setItem(flagKey(attemptId), JSON.stringify(ids));
    else window.localStorage.removeItem(flagKey(attemptId));
  } catch {
    /* storage unavailable: flags last for this page only */
  }
}

export default function StudentAttemptPage() {
  const { t } = useT();
  const params = useParams<{ attemptId: string }>();
  const attemptId = params.attemptId;
  const [attempt, setAttempt] = useState<Attempt | null>(null);
  const [answers, setAnswers] = useState<Record<number, Answer>>({});
  const [remaining, setRemaining] = useState(0);
  const [current, setCurrent] = useState(0);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [saveState, setSaveState] = useState<
    "saved" | "saving" | "retrying" | "failed" | "submitting" | "submitted"
  >("saved");
  const [pendingCount, setPendingCount] = useState(0);
  const [flags, setFlags] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const submittedRef = useRef(false);
  const answersRef = useRef<Record<number, Answer>>({});
  // JSON of each answer as last confirmed by the server — avoids re-sending.
  const lastSaved = useRef<Record<string, string>>({});
  // Answers the server refused (400 or 422), by JSON, so one bad value does not block
  // the rest of the queue; editing that answer makes it eligible again.
  const rejected = useRef<Record<string, string>>({});
  const flushInFlight = useRef<Promise<boolean> | null>(null);
  const flushRef = useRef<() => Promise<boolean>>(async () => true);
  const failures = useRef(0);
  const retryTimer = useRef<number | null>(null);
  // The end of the attempt on the performance.now() scale, so a wrong device
  // clock cannot change the time left.
  const endsAt = useRef(0);
  // Add to Date.now() to get the server's time.
  const serverOffset = useRef(0);
  const syncId = useRef(0);
  const syncTimer = useRef<number | null>(null);
  // Failed automatic submits, and the earliest next try (performance.now()).
  const submitFailures = useRef(0);
  const submitNotBefore = useRef(0);

  useEffect(() => {
    answersRef.current = answers;
  }, [answers]);

  /** Take the time left from a response that has just arrived. */
  const setClock = useCallback((data: Attempt) => {
    const leftMs = data.seconds_remaining * 1000;
    endsAt.current = performance.now() + leftMs;
    const offset = Date.parse(data.deadline_at) - leftMs - Date.now();
    serverOffset.current = Number.isFinite(offset) ? offset : 0;
    setRemaining(data.seconds_remaining);
  }, []);

  const loadAttempt = useCallback(async () => {
    if (!getToken()) {
      redirectToLogin(); // returns to this attempt after sign-in (US-47)
      return;
    }
    try {
      const data = await api<Attempt>(`/attempts/${attemptId}`);
      setAttempt(data);
      setClock(data);
      const restored: Record<number, Answer> = {};
      for (const question of data.questions) {
        if (question.answer) restored[question.question_version_id] = question.answer;
      }
      lastSaved.current = Object.fromEntries(Object.entries(restored).map(([k, v]) => [k, JSON.stringify(v)]));
      if (data.status === "in_progress") {
        // Answers typed on this device that never reached the server (offline,
        // reload, browser restart) win over the server copy and are re-sent.
        const ids = data.questions.map((question) => question.question_version_id);
        const merged = mergeRestored(restored, loadPending(attemptId), ids);
        answersRef.current = merged;
        setAnswers(merged);
        setFlags(loadFlags(attemptId).filter((id) => ids.includes(id)));
      } else {
        clearPending(attemptId);
        saveFlags(attemptId, []);
        setAnswers(restored);
        submittedRef.current = true;
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : tr("exam.loadFailed");
      if (message.toLowerCase().includes("token")) clearTokens();
      setError(message);
    } finally {
      setLoading(false);
    }
  }, [attemptId, setClock]);

  useEffect(() => {
    void loadAttempt();
  }, [loadAttempt]);

  /**
   * Correct the timer from the server. Takes only the clock from the response:
   * its answers can be older than those saved while it was on its way.
   */
  const syncClock = useCallback(async () => {
    if (submittedRef.current) return;
    if (syncTimer.current !== null) window.clearTimeout(syncTimer.current);
    syncTimer.current = null;
    const id = ++syncId.current; // only the newest request counts
    try {
      const data = await api<Attempt>(`/attempts/${attemptId}`);
      if (id !== syncId.current || submittedRef.current) return;
      if (data.status === "in_progress") {
        setClock(data);
      } else {
        // The server already closed this attempt (deadline or Close exam).
        submittedRef.current = true;
        clearPending(attemptId);
        void loadAttempt();
      }
    } catch (err) {
      if (id !== syncId.current || !isRetryable(err)) return;
      syncTimer.current = window.setTimeout(() => void syncClock(), RESYNC_RETRY_MS);
    }
  }, [attemptId, loadAttempt, setClock]);

  const isReady = useCallback((a: Answer, id: number) => {
    if (a.numerical_value !== undefined && a.numerical_value.trim() !== "" && !isValidNumber(a.numerical_value)) return false;
    return rejected.current[String(id)] !== JSON.stringify(a);
  }, []);

  /** Mirror every unconfirmed answer to localStorage and update the counter. */
  const persistPending = useCallback(() => {
    const pending = pendingSubset(answersRef.current, lastSaved.current);
    savePending(attemptId, pending);
    setPendingCount(Object.keys(pending).length);
  }, [attemptId]);

  /**
   * Send every unsaved answer. Resolves true when nothing is left to send.
   * Transient failures schedule an automatic retry with backoff, so the student
   * never has to touch the answer again for it to be saved.
   */
  const flush = useCallback((): Promise<boolean> => {
    if (flushInFlight.current) return flushInFlight.current;
    if (retryTimer.current !== null) {
      window.clearTimeout(retryTimer.current);
      retryTimer.current = null;
    }
    const busy = (state: typeof saveState) => state === "submitting" || state === "submitted";
    const run = (async () => {
      try {
        for (;;) {
          const ids = dirtyIds(answersRef.current, lastSaved.current, isReady);
          if (ids.length === 0) break;
          setSaveState((st) => (busy(st) ? st : "saving"));
          for (const id of ids) {
            const body = answersRef.current[id];
            const sent = JSON.stringify(body);
            try {
              await api(`/attempts/${attemptId}/answers/${id}`, { method: "PUT", body });
              lastSaved.current[String(id)] = sent;
            } catch (err) {
              if (err instanceof ApiError && (err.status === 400 || err.status === 422)) {
                rejected.current[String(id)] = sent;
                setError(err.message);
                continue;
              }
              throw err;
            }
            persistPending();
          }
        }
        failures.current = 0;
        persistPending();
        setSaveState((st) => (busy(st) ? st : "saved"));
        if (Object.keys(rejected.current).length === 0) setError(null);
        return true;
      } catch (err) {
        persistPending();
        if (isRetryable(err)) {
          failures.current += 1;
          const delay = backoffMs(failures.current);
          setSaveState((st) => (busy(st) ? st : "retrying"));
          retryTimer.current = window.setTimeout(() => {
            retryTimer.current = null;
            void flushRef.current();
          }, delay);
        } else if (err instanceof ApiError && err.status === 409) {
          // The server already closed this attempt (deadline or Close exam).
          submittedRef.current = true;
          clearPending(attemptId);
          void loadAttempt();
        } else {
          setSaveState((st) => (busy(st) ? st : "failed"));
          setError(
            err instanceof ApiError && err.status === 401
              ? tr("exam.sessionExpired")
              : err instanceof Error
                ? err.message
                : tr("exam.saveOneFailed"),
          );
        }
        return false;
      } finally {
        flushInFlight.current = null;
      }
    })();
    flushInFlight.current = run;
    return run;
  }, [attemptId, isReady, loadAttempt, persistPending]);

  useEffect(() => {
    flushRef.current = flush;
  }, [flush]);

  // US-18: record leaving the exam tab (3+ seconds) while the attempt is open.
  const attemptStatus = attempt?.status;
  useEffect(() => {
    if (attemptStatus !== "in_progress") return;
    return watchTabLeaving(attemptId, () => serverOffset.current);
  }, [attemptStatus, attemptId]);

  // US-112: the staff's live view shows whether this screen is connected.
  useEffect(() => {
    if (attemptStatus !== "in_progress") return;
    return sendSignals(attemptId);
  }, [attemptStatus, attemptId]);

  // Retry at once when the connection or the tab comes back, and correct the
  // timer: performance.now() can stand still while the device sleeps.
  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;
    const retryNow = () => {
      if (submittedRef.current) return;
      failures.current = 0;
      submitFailures.current = 0;
      submitNotBefore.current = 0;
      void flushRef.current();
      void syncClock();
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") retryNow();
    };
    window.addEventListener("online", retryNow);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.removeEventListener("online", retryNow);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [attempt, syncClock]);

  useEffect(
    () => () => {
      if (retryTimer.current !== null) window.clearTimeout(retryTimer.current);
      if (syncTimer.current !== null) window.clearTimeout(syncTimer.current);
      syncId.current += 1; // ignore a sync still on its way
    },
    [],
  );

  const submitAttempt = useCallback(
    async (automatic = false) => {
      if (submittedRef.current || submitting) return;
      if (!automatic) {
        // A half-typed number or an answer the server refused is never sent,
        // so submitting now would lose it without a word.
        const wrong = (attempt?.questions ?? []).flatMap((question, i) => {
          const answer = answersRef.current[question.question_version_id];
          return answer && !isReady(answer, question.question_version_id) ? [i + 1] : [];
        });
        if (wrong.length > 0) {
          setCurrent(wrong[0] - 1);
          setError(tr("exam.correctFirst", { questions: wrong.join(", ") }));
          return;
        }
      }
      submittedRef.current = true;
      setSubmitting(true);
      setError(null);
      setSaveState("submitting");
      try {
        // Send every unsaved answer first so a click just after a selection
        // cannot race the debounced autosave. A manual submit waits until they
        // are saved; at the deadline the server keeps what it already has.
        const allSaved = await flush();
        if (!allSaved && !automatic) {
          const left = pendingSubset(answersRef.current, lastSaved.current);
          const n = Object.keys(left).length;
          throw new Error(
            n > 0
              ? (n === 1 ? tr("exam.notYetSavedOne") : tr("exam.notYetSaved", { n }))
              : tr("exam.saveAllFailed"),
          );
        }
        const data = await api<Attempt>(`/attempts/${attemptId}/submit`, { method: "POST" });
        if (retryTimer.current !== null) {
          window.clearTimeout(retryTimer.current);
          retryTimer.current = null;
        }
        clearPending(attemptId);
        saveFlags(attemptId, []);
        setPendingCount(0);
        setAttempt(data);
        setRemaining(0);
        setSaveState("submitted");
      } catch (err) {
        submittedRef.current = false;
        if (automatic) {
          // Spread the retries (half to one and a half times the delay): a
          // whole class reaches the deadline in the same second.
          submitFailures.current += 1;
          submitNotBefore.current = performance.now() + backoffMs(submitFailures.current) * (0.5 + Math.random());
        }
        setError(err instanceof Error ? err.message : tr("exam.submitFailed"));
        setSaveState(retryTimer.current !== null ? "retrying" : "failed");
      } finally {
        setSubmitting(false);
      }
    },
    [attempt, attemptId, flush, isReady, submitting],
  );

  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;
    let lastGap = Date.now() - performance.now();
    const tick = () => {
      // Waking up with the tab still open fires no visibilitychange.
      const gap = Date.now() - performance.now();
      if (Math.abs(gap - lastGap) > CLOCK_JUMP_MS) void syncClock();
      lastGap = gap;
      const seconds = Math.max(0, Math.ceil((endsAt.current - performance.now()) / 1000));
      setRemaining(seconds);
      if (seconds <= 0 && performance.now() >= submitNotBefore.current) {
        window.clearInterval(timer);
        void submitAttempt(true);
      }
    };
    const timer = window.setInterval(tick, 1000);
    tick();
    return () => window.clearInterval(timer);
  }, [attempt, submitAttempt, syncClock]);

  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress" || submittedRef.current) return;
    // Mirror unsaved answers locally right away, then send them after a short
    // pause so typing a number does not fire a request per keystroke.
    persistPending();
    if (dirtyIds(answers, lastSaved.current, isReady).length === 0) return;
    setSaveState((st) => (st === "retrying" ? st : "saving"));
    const timer = window.setTimeout(() => {
      void flush();
    }, 450);
    return () => window.clearTimeout(timer);
  }, [answers, attempt, flush, isReady, persistPending]);

  // Guard against accidental navigation while the exam is in progress.
  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [attempt]);

  function toggleFlag(questionId: number) {
    setFlags((prev) => {
      const next = prev.includes(questionId) ? prev.filter((id) => id !== questionId) : [...prev, questionId];
      saveFlags(attemptId, next);
      return next;
    });
  }

  function setQuestionAnswer(questionId: number, answer: Answer) {
    const next = { ...answersRef.current, [questionId]: answer };
    answersRef.current = next;
    setAnswers(next);
    setError(null);
  }

  if (loading) {
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
        <LoadingState label={t("exam.loading")} />
      </div>
    );
  }
  if (!attempt) {
    return (
      <main style={{ maxWidth: 520, margin: "10vh auto", padding: "0 var(--s-4)" }}>
        <Card className="stack gap-4">
          <h1>{t("exam.unable")}</h1>
          {error && <Alert tone="error">{error}</Alert>}
          <Link href="/student" className="btn btn-primary" style={{ width: "fit-content" }}>
            {t("exam.backToPortal")}
          </Link>
        </Card>
      </main>
    );
  }

  const isOpen = attempt.status === "in_progress";
  const questions = attempt.questions;

  if (!isOpen) {
    return (
      <main style={{ maxWidth: 560, margin: "8vh auto", padding: "0 var(--s-4)" }}>
        <Card className="stack gap-4" style={{ textAlign: "center" }}>
          <span className="state-icon" style={{ margin: "0 auto", background: "var(--success-50)", color: "var(--success-500)", width: 56, height: 56 }}>
            <Icon.CheckCircle size={28} />
          </span>
          <h1>{t("exam.submittedTitle")}</h1>
          <p className="muted">
            {attempt.practice ? t("exam.practiceSubmittedBody") : t("exam.submittedBody")}
          </p>
          {attempt.practice && (
            <Link href={`/student/results/${attempt.id}`} className="btn btn-primary" style={{ margin: "0 auto" }}>
              {t("exam.seeAnswers")}
            </Link>
          )}
          <Link href="/student" className={`btn ${attempt.practice ? "btn-secondary" : "btn-primary"}`} style={{ margin: "0 auto" }}>
            {t("common.backToDashboard")}
          </Link>
        </Card>
      </main>
    );
  }

  if (questions.length === 0) {
    return (
      <main style={{ maxWidth: 520, margin: "10vh auto", padding: "0 var(--s-4)" }}>
        <Card className="stack gap-4">
          <h1>{t("exam.noQuestions")}</h1>
          <p className="muted">{t("exam.noQuestionsBody")}</p>
          <Link href="/student" className="btn btn-primary" style={{ width: "fit-content" }}>
            {t("common.backToDashboard")}
          </Link>
        </Card>
      </main>
    );
  }

  return (
    <ExamScreen
      heading={t("exam.inProgress")}
      subheading={t("exam.attemptN", { n: attempt.attempt_no })}
      saveState={saveState}
      status={
        <>
          {saveState === "saving" ? (
                <>
                  <Spinner /> {t("exam.saving")}
                </>
              ) : saveState === "retrying" ? (
                <span style={{ color: "var(--warning-700)" }} className="row gap-1">
                  <Icon.AlertCircle size={14} /> {t("exam.savedLocally")}
                  {pendingCount > 0 ? t("exam.waitingN", { n: pendingCount }) : ""}
                </span>
              ) : saveState === "failed" ? (
                <span style={{ color: "var(--danger-700)" }} className="row gap-1">
                  <Icon.AlertCircle size={14} /> {t("exam.saveFailed")}
                </span>
              ) : (
                <span className="row gap-1" style={{ color: "var(--success-700)" }}>
                  <Icon.CheckCircle size={14} /> {t("exam.saved")}
                </span>
              )}
        </>
      }
      note={t("exam.autosaveNote")}
      remaining={remaining}
      error={error}
      questions={questions}
      answers={answers}
      onAnswer={setQuestionAnswer}
      flags={flags}
      onToggleFlag={toggleFlag}
      current={current}
      setCurrent={setCurrent}
      submitting={submitting}
      onSubmit={() => void submitAttempt(false)}
    />
  );
}
