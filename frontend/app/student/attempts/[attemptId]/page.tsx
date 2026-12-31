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
import { Alert, Badge, Button, Card, ConfirmDialog, Dialog, LoadingState, Spinner } from "@/components/ui";
import "../../exam.css";
import { MathText } from "@/components/MathText";
import { QuestionImage, type QuestionImageRef } from "@/components/QuestionImage";
import { tr, useT } from "@/lib/i18n";

type Question = {
  question_version_id: number;
  type: string;
  text: string;
  marks: number;
  options: { id: number; text: string; image?: QuestionImageRef }[];
  /** US-12: an image shown with the question (and alt text). */
  image?: QuestionImageRef;
  answer: { selected_option_ids?: number[]; numerical_value?: string; text?: string } | null;
};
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
type Answer = { selected_option_ids?: number[]; numerical_value?: string; text?: string };

/** US-11: longest answer to a short-answer or essay question (as the server checks). */
const TEXT_LIMITS: Record<string, number> = { short_answer: 1000, essay: 10000 };

const RESYNC_RETRY_MS = 5000;
/** Date and performance.now() moving this far apart means sleep or a changed clock. */
const CLOCK_JUMP_MS = 3000;

function formatTime(seconds: number) {
  const s = Math.max(0, seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const mm = m.toString().padStart(2, "0");
  const ss = sec.toString().padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

const MAX_NUMBER_LENGTH = 40;
const MAX_NUMBER_EXPONENT = 30;

/**
 * A complete decimal number the server will accept (e.g. "3", "-0.5", "1e3").
 * Keep the limits the same as `parse_bounded` in backend/app/numbers.py.
 */
function isValidNumber(v: string): boolean {
  const text = v.trim();
  const m = /^[-+]?(?:(\d+)(?:\.(\d*))?|\.(\d+))(?:[eE]([-+]?\d+))?$/.exec(text);
  if (!m || text.length > MAX_NUMBER_LENGTH) return false;
  const whole = m[1] ?? "";
  const firstNonZero = (whole + (m[2] ?? m[3] ?? "")).search(/[1-9]/);
  if (firstNonZero < 0) return true; // zero
  // Power of ten of the first significant digit: 2 for "123", -2 for "0.05".
  const exponent = whole.length - 1 - firstNonZero + Number(m[4] ?? 0);
  return Math.abs(exponent) <= MAX_NUMBER_EXPONENT;
}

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

function isAnswered(a: Answer | undefined): boolean {
  if (!a) return false;
  if (a.selected_option_ids && a.selected_option_ids.length > 0) return true;
  if (a.numerical_value != null && a.numerical_value.trim() !== "") return true;
  if (a.text != null && a.text.trim() !== "") return true;
  return false;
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
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [saveState, setSaveState] = useState<
    "saved" | "saving" | "retrying" | "failed" | "submitting" | "submitted"
  >("saved");
  const [pendingCount, setPendingCount] = useState(0);
  const [flags, setFlags] = useState<number[]>([]);
  const [navOpen, setNavOpen] = useState(false);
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
  const answeredCount = questions.filter((q) => isAnswered(answers[q.question_version_id])).length;
  const total = questions.length;
  const q = questions[Math.min(current, Math.max(0, total - 1))];
  const typedNumber = q ? answers[q.question_version_id]?.numerical_value ?? "" : "";
  const numberOk = typedNumber.trim() === "" || isValidNumber(typedNumber);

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

  if (total === 0 || !q) {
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

  const isFlagged = flags.includes(q.question_version_id);
  const flaggedCount = questions.filter((x) => flags.includes(x.question_version_id)).length;
  const goTo = (i: number) => {
    setCurrent(i);
    setNavOpen(false);
    window.scrollTo({ top: 0 });
  };
  const questionMap = (
    <>
      <div className="palette-grid">
        {questions.map((question, i) => {
          const answered = isAnswered(answers[question.question_version_id]);
          const flagged = flags.includes(question.question_version_id);
          return (
            <button
              key={question.question_version_id}
              className={`palette-btn ${answered ? "answered" : ""} ${flagged ? "flagged" : ""} ${i === current ? "current" : ""}`}
              onClick={() => goTo(i)}
              aria-label={`${t("exam.questionAria", { n: i + 1 })}${answered ? t("exam.answeredAria") : t("exam.notAnsweredAria")}${flagged ? t("exam.flaggedAria") : ""}`}
              aria-current={i === current}
            >
              {i + 1}
            </button>
          );
        })}
      </div>
      <div className="palette-legend text-xs muted">
        <span className="row gap-2">
          <span className="palette-key answered" /> {t("exam.legendAnswered", { n: answeredCount })}
        </span>
        <span className="row gap-2">
          <span className="palette-key" /> {t("exam.legendNotAnswered", { n: total - answeredCount })}
        </span>
        <span className="row gap-2">
          <span className="palette-key flagged" /> {t("exam.legendFlagged", { n: flaggedCount })}
        </span>
      </div>
    </>
  );

  const timerClass = remaining <= 60 ? "danger" : remaining <= 300 ? "warn" : "";

  return (
    <div style={{ minHeight: "100vh" }}>
      <header className="exam-header">
        <div className="exam-header-inner">
          <div className="stack">
            <span className="brand" style={{ fontSize: "var(--text-md)" }}>
              <span className="sidebar-logo" style={{ width: 26, height: 26 }}>
                <Icon.GraduationCap size={16} />
              </span>
              {t("exam.inProgress")}
            </span>
            <span className="muted text-xs">{t("exam.attemptN", { n: attempt.attempt_no })}</span>
          </div>
          <div className="row gap-4 wrap">
            <span className="save-status" aria-live="polite" data-state={saveState}>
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
            </span>
            <span className={`exam-timer ${timerClass}`} aria-live="polite" role="timer">
              <Icon.Clock size={18} /> {formatTime(remaining)}
            </span>
          </div>
        </div>
      </header>

      <main>
      {error && (
        <div style={{ maxWidth: 1120, margin: "var(--s-4) auto 0", padding: "0 var(--s-6)" }}>
          <Alert tone="error">{error}</Alert>
        </div>
      )}

      <div className="exam-body">
        <div className="stack gap-5">
          <Card className="stack gap-4">
            <div className="row between wrap gap-2">
              <span className="section-title">
                {t("exam.questionOf", { n: current + 1, total })}
              </span>
              <div className="row gap-2">
                <Badge tone="neutral">
                  {t(q.marks === 1 ? "exam.mark" : "exam.marks", { n: q.marks })}
                </Badge>
                <button
                  type="button"
                  className={`flag-btn ${isFlagged ? "on" : ""}`}
                  aria-pressed={isFlagged}
                  onClick={() => toggleFlag(q.question_version_id)}
                >
                  <Icon.AlertTriangle size={14} /> {isFlagged ? t("exam.flagged") : t("exam.flag")}
                </button>
              </div>
            </div>
            <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.65, fontSize: "var(--text-md)", margin: 0 }}><MathText text={q.text} /></p>
            <QuestionImage image={q.image} />

            {TEXT_LIMITS[q.type] ? (
              <div className="field">
                <label className="label" htmlFor={`answer-${q.question_version_id}`}>
                  {t("exam.writtenLabel")}
                </label>
                <textarea
                  id={`answer-${q.question_version_id}`}
                  className="textarea"
                  rows={q.type === "essay" ? 14 : 5}
                  maxLength={TEXT_LIMITS[q.type]}
                  value={answers[q.question_version_id]?.text ?? ""}
                  onChange={(e) => setQuestionAnswer(q.question_version_id, { text: e.target.value })}
                  aria-describedby={`answer-count-${q.question_version_id}`}
                />
                <span id={`answer-count-${q.question_version_id}`} className="hint" aria-live="polite">
                  {t("exam.charCount", {
                    n: (answers[q.question_version_id]?.text ?? "").length.toLocaleString(),
                    max: TEXT_LIMITS[q.type].toLocaleString(),
                  })}
                </span>
              </div>
            ) : q.type === "numerical" ? (
              <div className="field" style={{ maxWidth: 320 }}>
                <label className="label">{t("exam.numericalLabel")}</label>
                <input
                  className="input"
                  inputMode="decimal"
                  value={answers[q.question_version_id]?.numerical_value ?? ""}
                  onChange={(e) => setQuestionAnswer(q.question_version_id, { numerical_value: e.target.value })}
                  aria-label={t("exam.numericalAria")}
                  aria-invalid={!numberOk}
                />
                {!numberOk && <span className="hint" style={{ color: "var(--danger-700)" }}>{t("exam.numberHint")}</span>}
              </div>
            ) : (
              <div className="stack gap-2">
                {q.options.map((option) => {
                  const selected = answers[q.question_version_id]?.selected_option_ids ?? [];
                  const checked = selected.includes(option.id);
                  const multi = q.type === "multi_mcq";
                  return (
                    <label key={option.id} className={`exam-option ${checked ? "selected" : ""}`}>
                      <input
                        type={multi ? "checkbox" : "radio"}
                        name={`question-${q.question_version_id}`}
                        checked={checked}
                        onChange={() => {
                          if (multi) {
                            const next = checked ? selected.filter((id) => id !== option.id) : [...selected, option.id];
                            setQuestionAnswer(q.question_version_id, { selected_option_ids: next });
                          } else {
                            setQuestionAnswer(q.question_version_id, { selected_option_ids: [option.id] });
                          }
                        }}
                      />
                      <span className="stack gap-2">
                        <MathText text={option.text} />
                        <QuestionImage image={option.image} maxHeight={240} />
                      </span>
                    </label>
                  );
                })}
              </div>
            )}
          </Card>

          <div className="row between wrap gap-3 exam-nav">
            <Button variant="secondary" disabled={current === 0} onClick={() => setCurrent((c) => Math.max(0, c - 1))} icon={<Icon.ChevronLeft size={16} />}>
              {t("exam.previous")}
            </Button>
            {current < total - 1 ? (
              <Button onClick={() => setCurrent((c) => Math.min(total - 1, c + 1))}>
                {t("exam.next")} <Icon.ChevronRight size={16} />
              </Button>
            ) : (
              <Button variant="success" icon={<Icon.Check size={16} />} onClick={() => setConfirmOpen(true)}>
                {t("exam.reviewSubmit")}
              </Button>
            )}
          </div>
        </div>

        <aside className="exam-palette">
          <Card className="stack gap-4">
            <div className="row between">
              <span className="section-title">{t("exam.questions")}</span>
              <Badge tone="accent">
                {answeredCount}/{total}
              </Badge>
            </div>
            {questionMap}
            <Button block variant="success" icon={<Icon.Check size={16} />} onClick={() => setConfirmOpen(true)}>
              {t("exam.submitExam")}
            </Button>
            <p className="text-xs muted" style={{ margin: 0, textAlign: "center" }}>
              {t("exam.autosaveNote")}
            </p>
          </Card>
        </aside>
      </div>
      </main>

      {/* Phones: Previous / question navigator / Next stay in reach of the thumb. */}
      <nav className="exam-mobile-bar" aria-label={t("exam.navAria")}>
        <Button
          variant="secondary"
          disabled={current === 0}
          onClick={() => goTo(Math.max(0, current - 1))}
          aria-label={t("exam.prevAria")}
          icon={<Icon.ChevronLeft size={18} />}
        />
        <Button variant="secondary" onClick={() => setNavOpen(true)} aria-haspopup="dialog">
          {t("exam.questions")} {answeredCount}/{total}
          {flaggedCount > 0 ? t("exam.flaggedN", { n: flaggedCount }) : ""}
        </Button>
        {current < total - 1 ? (
          <Button onClick={() => goTo(Math.min(total - 1, current + 1))} aria-label={t("exam.nextAria")} icon={<Icon.ChevronRight size={18} />} />
        ) : (
          <Button variant="success" onClick={() => setConfirmOpen(true)} icon={<Icon.Check size={18} />}>
            {t("exam.submit")}
          </Button>
        )}
      </nav>

      <Dialog
        open={navOpen}
        onClose={() => setNavOpen(false)}
        title={t("exam.questions")}
        actions={
          <Button block variant="success" icon={<Icon.Check size={16} />} onClick={() => { setNavOpen(false); setConfirmOpen(true); }}>
            {t("exam.submitExam")}
          </Button>
        }
      >
        <div className="stack gap-4 exam-navigator">{questionMap}</div>
      </Dialog>

      <ConfirmDialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={() => {
          setConfirmOpen(false);
          void submitAttempt(false);
        }}
        title={t("exam.confirmTitle")}
        message={
          answeredCount < total
            ? t("exam.confirmSome", { answered: answeredCount, total, blank: total - answeredCount })
            : t("exam.confirmAll", { total })
        }
        confirmLabel={t("exam.submitExam")}
        tone="success"
        loading={submitting}
      />
    </div>
  );
}
