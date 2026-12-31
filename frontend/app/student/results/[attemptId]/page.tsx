"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { StudentShell } from "@/components/StudentShell";
import { Icon } from "@/components/icons";
import { MathText } from "@/components/MathText";
import { QuestionImage, type QuestionImageRef } from "@/components/QuestionImage";
import { tr, useT } from "@/lib/i18n";
import { Alert, Badge, Card, LoadingState } from "@/components/ui";

type Result = {
  attempt_id: number;
  exam_id: number;
  exam_title?: string;
  attempt_no?: number;
  /** US-106: a practice attempt, whose result includes the correct answers. */
  practice?: boolean;
  total_marks: number;
  awarded_marks: number;
  questions: ResultQuestion[];
};

/** The question as the student saw it and their own response; the key only for practice tests. */
type ResultQuestion = {
  version_id: number;
  type?: string;
  text?: string;
  options?: { id: number; text: string; selected: boolean; is_correct?: boolean; image?: QuestionImageRef }[];
  /** US-12: an image shown with the question (and alt text). */
  image?: QuestionImageRef;
  your_answer?: string | null;
  correct_answer?: string | null;
  tolerance?: string | null;
  explanation?: string | null;
  answered?: boolean;
  marks: number;
  awarded: number;
  correct: boolean | null;
  /** US-11: the staff comment on a short-answer or essay answer. */
  comment?: string | null;
};

const WRITTEN = ["short_answer", "essay"];

export default function StudentResultPage() {
  const { t } = useT();
  const params = useParams<{ attemptId: string }>();
  const [result, setResult] = useState<Result | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Result>(`/attempts/${params.attemptId}/result`)
      .then(setResult)
      .catch((err) => setError(err instanceof Error ? err.message : tr("result.loadFailed")))
      .finally(() => setLoading(false));
  }, [params.attemptId]);

  const right = (
    <Link href="/student" className="btn btn-secondary btn-sm" aria-label={t("common.dashboard")}>
      <Icon.ChevronLeft size={16} /> <span className="btn-label">{t("common.dashboard")}</span>
    </Link>
  );

  const pct = result && result.total_marks > 0 ? Math.round((result.awarded_marks / result.total_marks) * 100) : null;

  return (
    <StudentShell right={right} maxWidth={820}>
      <div style={{ marginBottom: "var(--s-6)" }}>
        <span className="badge badge-accent">{result?.practice ? t("result.practiceBadge") : t("result.badge")}</span>
        <h1 className="page-title" style={{ marginTop: "var(--s-3)" }}>
          {t("result.title")}
        </h1>
      </div>

      {loading && <LoadingState label={t("result.loading")} />}
      {error && <Alert tone="error">{error}</Alert>}

      {result && (
        <div className="stack gap-6">
          <Card className="row between wrap gap-4" style={{ alignItems: "center" }}>
            <div>
              <p className="muted text-sm">
                {result.exam_title ?? t("result.exam")}
                {result.attempt_no ? t("result.attemptN", { n: result.attempt_no }) : ""}
              </p>
              <div style={{ fontSize: "var(--text-3xl)", fontWeight: 750, marginTop: "var(--s-2)" }}>
                {result.awarded_marks}
                <span className="muted" style={{ fontSize: "var(--text-lg)", fontWeight: 500 }}>
                  {" "}
                  {t("result.marksOf", { total: result.total_marks })}
                </span>
              </div>
            </div>
            {pct != null && (
              <div
                style={{
                  display: "grid",
                  placeItems: "center",
                  width: 92,
                  height: 92,
                  borderRadius: "50%",
                  background: `conic-gradient(var(--indigo-500) ${pct * 3.6}deg, var(--grey-150) 0deg)`,
                }}
              >
                <div style={{ width: 70, height: 70, borderRadius: "50%", background: "var(--bg-surface)", display: "grid", placeItems: "center", fontWeight: 750 }}>
                  {pct}%
                </div>
              </div>
            )}
          </Card>

          <section className="stack gap-4" aria-label={t("result.yourAnswers")}>
            <h2 className="card-title" style={{ margin: 0 }}>{t("result.yourAnswers")}</h2>
            {result.questions.map((question, index) => (
              <Card key={question.version_id} className="stack gap-3">
                <div className="row between wrap gap-2" style={{ alignItems: "center" }}>
                  <span className="muted text-sm">{t("result.questionN", { n: index + 1 })}</span>
                  <div className="row gap-2" style={{ alignItems: "center" }}>
                    <span className="tabular" style={{ fontWeight: 700 }}>
                      {question.awarded} / {question.marks}
                    </span>
                    {WRITTEN.includes(question.type ?? "") ? (
                      <Badge tone="neutral" dot>{t("result.marked")}</Badge>
                    ) : (
                      <Badge tone={question.correct === null ? "neutral" : question.correct ? "success" : "danger"} dot>
                        {question.correct === null ? t("result.reviewed") : question.correct ? t("result.correct") : t("result.incorrect")}
                      </Badge>
                    )}
                  </div>
                </div>
                {question.text && (
                  <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.6, margin: 0, overflowWrap: "anywhere" }}>
                    <MathText text={question.text} />
                  </p>
                )}
                <QuestionImage image={question.image} />
                {question.options && question.options.length > 0 && (
                  <ul className="stack gap-2" style={{ listStyle: "none", padding: 0, margin: 0 }}>
                    {question.options.map((option) => (
                      <li
                        key={option.id}
                        className="row gap-2"
                        style={{
                          alignItems: "flex-start",
                          padding: "var(--s-2) var(--s-3)",
                          borderRadius: "var(--r-md)",
                          border: `1px solid ${option.selected ? "var(--border-strong)" : "var(--border)"}`,
                          background: option.selected ? "var(--bg-subtle)" : "transparent",
                        }}
                      >
                        <span className="stack gap-2" style={{ flex: 1, overflowWrap: "anywhere" }}>
                          <MathText text={option.text} />
                          <QuestionImage image={option.image} maxHeight={200} />
                        </span>
                        {option.is_correct && <Badge tone="success">{t("result.correctAnswer")}</Badge>}
                        {option.selected && <Badge tone="neutral">{t("result.yourAnswer")}</Badge>}
                      </li>
                    ))}
                  </ul>
                )}
                {question.type === "numerical" && (
                  <p style={{ margin: 0 }}>
                    <span className="muted">{t("result.yourAnswerIs")}</span>
                    <span className="tabular">{question.your_answer ?? t("result.notAnswered")}</span>
                  </p>
                )}
                {WRITTEN.includes(question.type ?? "") && question.answered !== false && (
                  <div
                    style={{
                      whiteSpace: "pre-wrap",
                      lineHeight: 1.6,
                      overflowWrap: "anywhere",
                      padding: "var(--s-3)",
                      borderRadius: "var(--r-md)",
                      border: "1px solid var(--border)",
                      background: "var(--bg-subtle)",
                    }}
                  >
                    <span className="muted text-sm" style={{ display: "block" }}>{t("result.yourAnswer")}</span>
                    {question.your_answer}
                  </div>
                )}
                {question.comment && (
                  <p style={{ margin: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
                    <span className="muted">{t("result.teacherComment")}</span> {question.comment}
                  </p>
                )}
                {question.answered === false && question.type !== "numerical" && (
                  <p className="muted text-sm" style={{ margin: 0 }}>{t("result.notAnswered")}</p>
                )}
                {result.practice && question.type === "numerical" && question.correct_answer != null && (
                  <p style={{ margin: 0 }}>
                    <span className="muted">{t("result.correctAnswerIs")}</span>
                    <span className="tabular">
                      {question.correct_answer}
                      {question.tolerance && Number(question.tolerance) !== 0 ? ` ± ${question.tolerance}` : ""}
                    </span>
                  </p>
                )}
                {result.practice && question.explanation && (
                  <div className="stack gap-1" style={{ padding: "var(--s-3)", borderRadius: "var(--r-md)", background: "var(--bg-subtle)" }}>
                    <span className="muted text-sm">{t("result.explanation")}</span>
                    <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.6, margin: 0, overflowWrap: "anywhere" }}>
                      <MathText text={question.explanation} />
                    </p>
                  </div>
                )}
              </Card>
            ))}
          </section>

          <Alert tone="info">
            {result.practice ? t("result.practiceNote") : t("result.noKeyNote")}
          </Alert>

          <div>
            <Link href="/student" className="btn btn-primary">
              {t("common.backToDashboard")}
            </Link>
          </div>
        </div>
      )}
    </StudentShell>
  );
}
