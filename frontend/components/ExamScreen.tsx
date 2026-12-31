"use client";

/* The exam screen itself: header with the time, the question, the palette and
   the phone's bottom bar. Used by real exams (app/student/attempts) and by the
   demo (app/student/try, US-127), so that both always look and work the same. */
import { type ReactNode, useState } from "react";
import "@/app/student/exam.css";
import { Icon } from "@/components/icons";
import { MathText } from "@/components/MathText";
import { QuestionImage, type QuestionImageRef } from "@/components/QuestionImage";
import { Alert, Badge, Button, Card, ConfirmDialog, Dialog } from "@/components/ui";
import { useT } from "@/lib/i18n";

export type Question = {
  question_version_id: number;
  type: string;
  text: string;
  marks: number;
  options: { id: number; text: string; image?: QuestionImageRef }[];
  /** US-12: an image shown with the question (and alt text). */
  image?: QuestionImageRef;
  answer: { selected_option_ids?: number[]; numerical_value?: string; text?: string } | null;
};
export type Answer = { selected_option_ids?: number[]; numerical_value?: string; text?: string };

/** US-11: longest answer to a short-answer or essay question (as the server checks). */
const TEXT_LIMITS: Record<string, number> = { short_answer: 1000, essay: 10000 };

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
export function isValidNumber(v: string): boolean {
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

export function isAnswered(a: Answer | undefined): boolean {
  if (!a) return false;
  if (a.selected_option_ids && a.selected_option_ids.length > 0) return true;
  if (a.numerical_value != null && a.numerical_value.trim() !== "") return true;
  if (a.text != null && a.text.trim() !== "") return true;
  return false;
}

export function ExamScreen({
  heading,
  subheading,
  status,
  saveState,
  note,
  remaining,
  error,
  questions,
  answers,
  onAnswer,
  flags,
  onToggleFlag,
  current,
  setCurrent,
  submitting = false,
  onSubmit,
}: {
  heading: string;
  subheading: string;
  /** Whether the answers are saved; in the demo, that nothing is. */
  status: ReactNode;
  saveState?: string;
  note: string;
  /** Seconds left. */
  remaining: number;
  error: string | null;
  /** At least one. */
  questions: Question[];
  answers: Record<number, Answer>;
  onAnswer: (questionId: number, answer: Answer) => void;
  flags: number[];
  onToggleFlag: (questionId: number) => void;
  current: number;
  setCurrent: (index: number) => void;
  submitting?: boolean;
  onSubmit: () => void;
}) {
  const { t } = useT();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const total = questions.length;
  const q = questions[Math.min(current, total - 1)];
  const answeredCount = questions.filter((x) => isAnswered(answers[x.question_version_id])).length;
  const typedNumber = answers[q.question_version_id]?.numerical_value ?? "";
  const numberOk = typedNumber.trim() === "" || isValidNumber(typedNumber);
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
              {heading}
            </span>
            <span className="muted text-xs">{subheading}</span>
          </div>
          <div className="row gap-4 wrap">
            <span className="save-status" aria-live="polite" data-state={saveState}>
              {status}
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
                  onClick={() => onToggleFlag(q.question_version_id)}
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
                  onChange={(e) => onAnswer(q.question_version_id, { text: e.target.value })}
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
                  onChange={(e) => onAnswer(q.question_version_id, { numerical_value: e.target.value })}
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
                            onAnswer(q.question_version_id, { selected_option_ids: next });
                          } else {
                            onAnswer(q.question_version_id, { selected_option_ids: [option.id] });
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
            <Button variant="secondary" disabled={current === 0} onClick={() => setCurrent(Math.max(0, current - 1))} icon={<Icon.ChevronLeft size={16} />}>
              {t("exam.previous")}
            </Button>
            {current < total - 1 ? (
              <Button onClick={() => setCurrent(Math.min(total - 1, current + 1))}>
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
              {note}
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
          onSubmit();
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
