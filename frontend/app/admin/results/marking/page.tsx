"use client";

/* US-11: mark short-answer and essay answers of one exam, one answer at a
   time. Same access as the exam report. The model answer is for staff only. */
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { MathText } from "@/components/MathText";
import { QuestionImage, type QuestionImageRef } from "@/components/QuestionImage";
import { Alert, Badge, Button, Card, ConfirmDialog, Field, Input, PageHeader, Spinner, Textarea, useToast } from "@/components/ui";
import { tr } from "@/lib/i18n";

type Answer = {
  attempt_id: number;
  attempt_no: number;
  student_user_id: number;
  student_name: string | null;
  register_number: string | null;
  answer: string;
  marks_awarded: number | null;
  comment: string | null;
  marked_by_name: string | null;
  marked_at: string | null;
  corrected: boolean;
  /** US-113: the AI's suggestion. Never counts: a person gives every mark. */
  suggestion?: { marks: number; covered: string[]; missing: string[]; check_closely: boolean } | null;
};
type Question = {
  no: number;
  version_id: number;
  type: string;
  text: string;
  marks: number;
  model_answer: string | null;
  /** US-12: the question's image, as the students saw it. */
  image?: QuestionImageRef | null;
  needs_marking: number;
  answers: Answer[];
  /** Only while AI mark suggestions are turned on. */
  suggest?: { waiting: number; reason: string | null; running: boolean; error: string | null };
};
type Queue = {
  exam_id: number;
  exam_title: string;
  results_published: boolean;
  needs_marking: number;
  questions: Question[];
};

const COMMENT_MAX = 1000;

export default function MarkingPage() {
  const me = useMe();
  const toast = useToast();
  const institutionId = me.active_institution_id;
  const [examId, setExamId] = useState<number | null>(null);
  const [queue, setQueue] = useState<Queue | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [qi, setQi] = useState(0);
  const [ai, setAi] = useState(0);
  const [marks, setMarks] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [askAi, setAskAi] = useState(false);
  const [asking, setAsking] = useState(false);

  useEffect(() => {
    const raw = new URLSearchParams(window.location.search).get("exam");
    setExamId(raw && /^\d+$/.test(raw) ? Number(raw) : null);
  }, []);

  const load = useCallback(async () => {
    if (!institutionId || examId == null) return null;
    try {
      const data = await api<Queue>(`/institutions/${institutionId}/exams/${examId}/marking`);
      setQueue(data);
      return data;
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      return null;
    }
  }, [institutionId, examId]);

  useEffect(() => {
    void load();
  }, [load]);

  const question = queue?.questions[qi] ?? null;
  const answer = question?.answers[ai] ?? null;

  // The form follows the answer on screen.
  useEffect(() => {
    setMarks(answer?.marks_awarded != null ? String(answer.marks_awarded) : "");
    setComment(answer?.comment ?? "");
    setSaveError(null);
  }, [answer?.attempt_id, answer?.marks_awarded, answer?.comment, question?.version_id]);

  // Suggestions arrive a few at a time while the AI works.
  const suggesting = queue?.questions.some((q) => q.suggest?.running) ?? false;
  useEffect(() => {
    if (!suggesting) return;
    const timer = setInterval(() => void load(), 3000);
    return () => clearInterval(timer);
  }, [suggesting, load]);

  if (examId == null) {
    return <Card><p className="muted">{tr("marking.noExam")}</p></Card>;
  }
  if (error) return <Alert tone="error">{error}</Alert>;
  if (!queue) return <div className="row gap-3 muted"><Spinner /></div>;

  const back = (
    <a className="btn btn-ghost" href={`/admin/results?exam=${examId}`}>{tr("marking.back")}</a>
  );
  if (queue.questions.length === 0) {
    return (
      <>
        <PageHeader title={tr("marking.title")} subtitle={queue.exam_title} actions={back} />
        <Card><p className="muted">{tr("marking.noWrittenQuestions")}</p></Card>
      </>
    );
  }

  const readOnly = queue.results_published || Boolean(answer?.corrected);
  const value = Number(marks);
  const marksOk = marks.trim() !== "" && Number.isInteger(value) && value >= 0 && question != null && value <= question.marks;

  function goTo(nextQi: number, nextAi: number) {
    setQi(nextQi);
    setAi(nextAi);
  }

  /** The next answer still to mark after the current one (any question), else the next one. */
  function nextPlace(data: Queue): [number, number] {
    const flat: [number, number][] = [];
    data.questions.forEach((q, i) => q.answers.forEach((_, j) => flat.push([i, j])));
    const at = flat.findIndex(([i, j]) => i === qi && j === ai);
    const after = flat.slice(at + 1).concat(flat.slice(0, at + 1));
    const todo = after.find(([i, j]) => data.questions[i].answers[j].marks_awarded == null);
    return todo ?? flat[Math.min(at + 1, flat.length - 1)];
  }

  async function save() {
    if (!question || !answer || !marksOk) return;
    setBusy(true);
    setSaveError(null);
    try {
      await api(`/institutions/${institutionId}/attempts/${answer.attempt_id}/marks/${question.version_id}`, {
        method: "PUT",
        body: { marks: value, comment: comment.trim() || null },
      });
      toast.push(tr("marking.saved"), "success");
      const data = await load();
      if (data) {
        const [i, j] = nextPlace(data);
        goTo(i, j);
      }
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : tr("marking.saveFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function suggest() {
    if (!question) return;
    setAsking(true);
    try {
      await api(`/institutions/${institutionId}/exams/${examId}/marking/${question.version_id}/suggestions`, { method: "POST" });
      await load();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("suggest.failed"), "error");
    } finally {
      setAsking(false);
      setAskAi(false);
    }
  }

  const total = question?.answers.length ?? 0;
  const aiHelp = question?.suggest;
  const suggestion = answer?.suggestion;

  return (
    <>
      <PageHeader title={tr("marking.title")} subtitle={queue.exam_title} actions={back} />
      {queue.results_published ? (
        <div style={{ marginBottom: "var(--s-4)" }}>
          <Alert tone="info">{tr("marking.published")}</Alert>
        </div>
      ) : (
        <div style={{ marginBottom: "var(--s-4)" }}>
          <Alert tone={queue.needs_marking ? "warning" : "success"}>
            {queue.needs_marking ? tr("marking.left", { n: queue.needs_marking }) : tr("marking.allMarked")}
          </Alert>
        </div>
      )}

      <div className="row gap-2 wrap" role="group" aria-label={tr("marking.questions")} style={{ marginBottom: "var(--s-4)" }}>
        {queue.questions.map((q, i) => (
          <Button
            key={q.version_id}
            aria-pressed={i === qi}
            size="sm"
            variant={i === qi ? "primary" : "secondary"}
            onClick={() => goTo(i, 0)}
          >
            {tr("marking.questionTab", { no: q.no })}
            {q.needs_marking > 0 && <Badge tone="warning">{q.needs_marking}</Badge>}
          </Button>
        ))}
      </div>

      {question && (
        <Card className="stack gap-4" style={{ marginBottom: "var(--s-4)" }}>
          <div className="row gap-2 wrap">
            <Badge tone="accent">{question.type === "essay" ? tr("descriptive.essay") : tr("descriptive.shortAnswer")}</Badge>
            <Badge tone="neutral">{tr("marking.outOf", { marks: question.marks })}</Badge>
          </div>
          <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.6, margin: 0 }}><MathText text={question.text} /></p>
          <QuestionImage image={question.image} />
          {question.model_answer && (
            <details>
              <summary className="strong">{tr("marking.modelAnswer")}</summary>
              <p className="muted" style={{ whiteSpace: "pre-wrap", lineHeight: 1.6 }}>{question.model_answer}</p>
            </details>
          )}
          {aiHelp && !queue.results_published && question.needs_marking > 0 && (
            <div className="stack gap-2">
              <div className="row gap-3 wrap">
                <Button
                  size="sm"
                  variant="secondary"
                  icon={<Icon.Sparkles size={16} />}
                  loading={aiHelp.running}
                  disabled={aiHelp.running || aiHelp.waiting === 0}
                  onClick={() => setAskAi(true)}
                >
                  {tr("suggest.button")}
                </Button>
                <span className="muted text-sm" role="status">
                  {aiHelp.running ? tr("suggest.running") : aiHelp.reason ?? tr("suggest.hint")}
                </span>
              </div>
              {aiHelp.error && !aiHelp.running && <Alert tone="warning">{aiHelp.error}</Alert>}
            </div>
          )}
        </Card>
      )}

      {question && total === 0 && (
        <Card><p className="muted">{tr("marking.noAnswers")}</p></Card>
      )}

      {question && answer && (
        <Card className="stack gap-4">
          <div className="row between gap-3 wrap">
            <div className="stack gap-1">
              <span className="strong">{answer.student_name ?? tr("reportView.student2", { student_user_id: answer.student_user_id })}</span>
              <span className="muted text-sm">
                {tr("marking.rollAndAttempt", { roll: answer.register_number ?? "-", attempt: answer.attempt_no })}
              </span>
            </div>
            <div className="row gap-2 wrap">
              {answer.marks_awarded == null ? (
                <Badge tone="warning">{tr("descriptive.needsMarking")}</Badge>
              ) : (
                <Badge tone="success">{tr("marking.markedBy", { name: answer.marked_by_name ?? "-" })}</Badge>
              )}
              {answer.corrected && <Badge tone="warning">{tr("reportView.corrected")}</Badge>}
              <span className="muted text-sm">{tr("marking.position", { n: ai + 1, total })}</span>
            </div>
          </div>

          <div
            className="card-pad"
            style={{ whiteSpace: "pre-wrap", lineHeight: 1.6, background: "var(--grey-50)", borderRadius: "var(--r-sm)", border: "1px solid var(--border)" }}
          >
            {answer.answer}
          </div>

          {answer.corrected && !queue.results_published && <Alert tone="info">{tr("marking.correctedNote")}</Alert>}

          {suggestion && !readOnly && (
            <section className="suggestion stack gap-3" aria-label={tr("suggest.title")}>
              <div className="row between gap-3 wrap">
                <div className="row gap-2 wrap">
                  <Icon.Sparkles size={16} />
                  <span className="strong">{tr("suggest.marks", { marks: suggestion.marks, max: question.marks })}</span>
                  {suggestion.check_closely && <Badge tone="warning">{tr("suggest.checkClosely")}</Badge>}
                </div>
                <Button size="sm" variant="secondary" onClick={() => setMarks(String(suggestion.marks))}>
                  {tr("suggest.use", { marks: suggestion.marks })}
                </Button>
              </div>
              {(["covered", "missing"] as const).map((part) =>
                suggestion[part].length ? (
                  <div key={part} className="text-sm">
                    <span className="strong">{part === "covered" ? tr("suggest.covered") : tr("suggest.missing")}</span>
                    <ul style={{ margin: "var(--s-1) 0 0", paddingInlineStart: "var(--s-5)" }}>
                      {suggestion[part].map((point, i) => (
                        <li key={i}>{point}</li>
                      ))}
                    </ul>
                  </div>
                ) : null,
              )}
              <span className="muted text-sm">{tr("suggest.note")}</span>
            </section>
          )}

          <div className="row gap-3 wrap items-start">
            <Field label={tr("marking.marks", { max: question.marks })} htmlFor="mark-value" error={marks.trim() !== "" && !marksOk ? tr("marking.marksRange", { max: question.marks }) : undefined}>
              <Input
                id="mark-value"
                type="number"
                inputMode="numeric"
                min={0}
                max={question.marks}
                step={1}
                value={marks}
                disabled={readOnly}
                onChange={(e) => setMarks(e.target.value)}
                style={{ width: 120 }}
              />
            </Field>
          </div>
          <Field label={tr("marking.comment")} hint={tr("marking.commentHint", { n: comment.length, max: COMMENT_MAX })} htmlFor="mark-comment">
            <Textarea
              id="mark-comment"
              rows={3}
              maxLength={COMMENT_MAX}
              value={comment}
              disabled={readOnly}
              onChange={(e) => setComment(e.target.value)}
            />
          </Field>
          {saveError && <Alert tone="error">{saveError}</Alert>}

          <div className="row between gap-3 wrap">
            <div className="row gap-2">
              <Button variant="secondary" disabled={ai === 0} onClick={() => setAi((x) => Math.max(0, x - 1))}>
                {tr("marking.previous")}
              </Button>
              <Button variant="secondary" disabled={ai >= total - 1} onClick={() => setAi((x) => Math.min(total - 1, x + 1))}>
                {tr("marking.next")}
              </Button>
            </div>
            {!readOnly && (
              <Button onClick={save} loading={busy} disabled={!marksOk}>
                {tr("marking.save")}
              </Button>
            )}
          </div>
        </Card>
      )}
      <ConfirmDialog
        open={askAi}
        onClose={() => setAskAi(false)}
        onConfirm={() => void suggest()}
        title={tr("suggest.confirmTitle", { n: aiHelp?.waiting ?? 0 })}
        message={tr("suggest.confirmMessage")}
        confirmLabel={tr("suggest.button")}
        loading={asking}
      />
    </>
  );
}
