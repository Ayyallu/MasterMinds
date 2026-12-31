"use client";

import { MathText } from "@/components/MathText";
import { QuestionImage, type QuestionImageRef } from "@/components/QuestionImage";
import { ReportQuestion, type ReportSource, type ReportState } from "@/components/ReportQuestion";
import { useT } from "@/lib/i18n";
import { Badge, Card } from "@/components/ui";

/** The question as the student saw it and their own response; the key only for practice tests. */
export type AnsweredQuestionData = {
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
  /** US-129: what this student reported about it, if anything. */
  report?: ReportState | null;
};

const WRITTEN = ["short_answer", "essay"];

/** One question after it was answered: in a result, and in practice (US-124), where marks do not matter. */
export function AnsweredQuestion({
  question,
  number,
  withKey = false,
  showMarks = true,
  source,
}: {
  question: AnsweredQuestionData;
  number: number;
  withKey?: boolean;
  showMarks?: boolean;
  /** Where the student sees it, for a report (US-129). */
  source?: ReportSource;
}) {
  const { t } = useT();
  return (
    <Card className="stack gap-3">
      <div className="row between wrap gap-2" style={{ alignItems: "center" }}>
        <span className="muted text-sm">{t("result.questionN", { n: number })}</span>
        <div className="row gap-2" style={{ alignItems: "center" }}>
          {showMarks && (
            <span className="tabular" style={{ fontWeight: 700 }}>
              {question.awarded} / {question.marks}
            </span>
          )}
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
      {withKey && question.type === "numerical" && question.correct_answer != null && (
        <p style={{ margin: 0 }}>
          <span className="muted">{t("result.correctAnswerIs")}</span>
          <span className="tabular">
            {question.correct_answer}
            {question.tolerance && Number(question.tolerance) !== 0 ? ` ± ${question.tolerance}` : ""}
          </span>
        </p>
      )}
      {withKey && question.explanation && (
        <div className="stack gap-1" style={{ padding: "var(--s-3)", borderRadius: "var(--r-md)", background: "var(--bg-subtle)" }}>
          <span className="muted text-sm">{t("result.explanation")}</span>
          <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.6, margin: 0, overflowWrap: "anywhere" }}>
            <MathText text={question.explanation} />
          </p>
        </div>
      )}
      {source && question.report !== undefined && (
        <ReportQuestion source={source} versionId={question.version_id} number={number} report={question.report} />
      )}
    </Card>
  );
}
