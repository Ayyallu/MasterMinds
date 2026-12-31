"use client";

import { useState } from "react";
import { Alert, Badge, Button, Dialog, Field, StatusBadge, Textarea } from "./ui";
import { Icon } from "./icons";
import { MathText } from "./MathText";
import { QuestionImage, type QuestionImageRef } from "./QuestionImage";
import { bloomLabel } from "@/lib/outcomes";
import { tr } from "@/lib/i18n";

export type QuestionOption = {
  id: number;
  text: string;
  order_index?: number;
  is_correct: boolean | null;
  /** US-12: an optional image with its alt text. */
  image?: QuestionImageRef | null;
};
export type QuestionVersion = {
  /** From question search: whether this user may approve/reject it (admin, or HoD of its course's department). */
  can_review?: boolean;
  /** US-110: this user wrote this version (from question search). */
  mine?: boolean;
  /** US-13: the question is retired (left out of search and new exam pools). */
  retired?: boolean;
  question_id: number;
  version_id: number;
  version_no: number;
  type: string;
  text: string;
  explanation: string | null;
  difficulty: string;
  marks: number;
  status: string;
  options: QuestionOption[];
  numerical_answer: string | null;
  numerical_tolerance: string | null;
  /** US-11: model answer of a short-answer or essay question (staff only). */
  model_answer?: string | null;
  /** Institution-independent classification used to match across institutions. */
  subject?: string | null;
  grade?: string | null;
  topics?: string[];
  ai_generated?: boolean;
  /** US-42 tags (staff only). */
  bloom_level?: string | null;
  co_id?: number | null;
  co_code?: string | null;
  course_id?: number | null;
  /** US-43, US-136: the chapter and page an AI question was written from (staff only). */
  source_section?: string | null;
  /** Gap #3: the reviewer's reason when this version was sent back (staff only). */
  review_note?: string | null;
  /** US-106: the question may be used in practice tests (from question search). */
  allowed_in_practice?: boolean;
  /** US-115, when choosing for an exam: exams of this course that used it, and whether it is a shared library question. */
  used_in?: string[];
  shared?: boolean;
  /** US-115, in an exam's preview: chosen, but no longer usable. */
  unavailable?: boolean;
  /** US-12: an image shown with the question. */
  image?: QuestionImageRef | null;
};

const TYPE_LABEL: Record<string, string> = {
  get single_mcq() {
    return tr("questionView.singleChoice");
  },
  get multi_mcq() {
    return tr("questionView.multiSelect");
  },
  get true_false() {
    return tr("questionView.trueFalse");
  },
  get numerical() {
    return tr("questionView.numerical");
  },
  get short_answer() {
    return tr("descriptive.shortAnswer");
  },
  get essay() {
    return tr("descriptive.essay");
  },
};

const DIFF_TONE: Record<string, "success" | "warning" | "danger"> = {
  easy: "success",
  medium: "warning",
  hard: "danger",
};

/** Renders a serialized question version. Answer keys show only when present
    (staff serializer); student/preview serializers return null keys. */
export function QuestionCard({
  q,
  index,
  selectable,
  selected,
  onToggle,
}: {
  q: QuestionVersion;
  index?: number;
  selectable?: boolean;
  selected?: boolean;
  onToggle?: () => void;
}) {
  const showsKeys = q.options.some((o) => o.is_correct !== null) || q.numerical_answer != null;

  return (
    <div
      className="card card-pad stack gap-3"
      style={selected ? { borderColor: "var(--indigo-500)", boxShadow: "var(--shadow-focus)" } : undefined}
    >
      <div className="row between gap-3 wrap">
        <div className="row gap-2 wrap">
          {index != null && <Badge tone="neutral">Q{index + 1}</Badge>}
          <Badge tone="accent">{TYPE_LABEL[q.type] ?? q.type}</Badge>
          <Badge tone={DIFF_TONE[q.difficulty] ?? "neutral"}>{q.difficulty}</Badge>
          <Badge tone="neutral">{tr("questionView.mark", { marks: q.marks })}</Badge>
          <Badge tone="neutral">v{q.version_no}</Badge>
          <StatusBadge status={q.status} />
          {q.subject && <Badge tone="neutral">{q.subject}</Badge>}
          {q.grade && <Badge tone="neutral">{q.grade}</Badge>}
          {(q.topics ?? []).map((t) => (
            <Badge key={t} tone="neutral">#{t}</Badge>
          ))}
          {q.co_code && <Badge tone="accent">{q.co_code}</Badge>}
          {q.bloom_level && <Badge tone="accent">{tr("questionView.bloom", { bloomLabel: bloomLabel(q.bloom_level) })}</Badge>}
          {q.ai_generated && <Badge tone="accent">{tr("questionView.ai")}</Badge>}
        </div>
        {selectable && (
          <label className="row gap-2 text-sm" style={{ cursor: "pointer" }}>
            <input type="checkbox" checked={!!selected} onChange={onToggle} aria-label={`${tr("questionView.selectQuestion")}: ${q.text.slice(0, 80)}`} />
            {tr("questionView.select")}
          </label>
        )}
      </div>

      {q.review_note && (q.status === "rejected" || q.status === "in_review" || q.status === "draft") && (
        <Alert tone="warning">
          <strong>{q.status === "rejected" ? tr("reviewReason.sentBackBecause") : tr("reviewReason.lastSentBackBecause")}</strong>{" "}
          {q.review_note}
        </Alert>
      )}

      <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.6, margin: 0 }}><MathText text={q.text} /></p>
      <QuestionImage image={q.image} />

      {q.type === "short_answer" || q.type === "essay" ? (
        q.model_answer ? (
          <p className="muted text-sm" style={{ margin: 0, whiteSpace: "pre-wrap" }}>
            <strong className="strong">{tr("descriptive.modelAnswer")}</strong> {q.model_answer}
          </p>
        ) : null
      ) : q.type === "numerical" ? (
        <div className="muted text-sm">
          {showsKeys && q.numerical_answer != null ? (
            <span>
              <Icon.CheckCircle size={14} />{" "}{tr("questionView.answer")}{" "}<strong className="strong">{q.numerical_answer}</strong>
              {q.numerical_tolerance ? ` (±${q.numerical_tolerance})` : ""}
            </span>
          ) : (
            <span className="faint">{tr("questionView.numericalAnswerHidden")}</span>
          )}
        </div>
      ) : (
        <ul className="stack gap-2" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {q.options.map((o) => {
            const correct = o.is_correct === true;
            return (
              <li
                key={o.id}
                className="row gap-2"
                style={{
                  padding: "var(--s-2) var(--s-3)",
                  borderRadius: "var(--r-sm)",
                  background: correct ? "var(--success-50)" : "var(--grey-50)",
                  border: correct ? "1px solid var(--success-200)" : "1px solid var(--border)",
                }}
              >
                {showsKeys &&
                  (correct ? (
                    <Icon.CheckCircle size={16} style={{ color: "var(--success-500)" }} />
                  ) : (
                    <span style={{ width: 16, flex: "none" }} />
                  ))}
                <span className="stack gap-2">
                  <MathText text={o.text} />
                  <QuestionImage image={o.image} maxHeight={200} />
                </span>
              </li>
            );
          })}
        </ul>
      )}

      {showsKeys && q.source_section && (
        <p className="muted text-sm break-any" style={{ margin: 0 }}>{tr("chapterAi.source", { source: q.source_section })}</p>
      )}
      {showsKeys && q.explanation && (
        <p className="muted text-sm" style={{ margin: 0 }}>
          <strong className="strong">{tr("questionView.explanation")}</strong> <MathText text={q.explanation} />
        </p>
      )}
    </div>
  );
}


/** Gap #3: ask the reviewer why a question is sent back; the author sees the reason. */
export function SendBackDialog({
  open,
  busy,
  onClose,
  onConfirm,
}: {
  open: boolean;
  busy: boolean;
  onClose: () => void;
  onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  const close = () => {
    setReason("");
    onClose();
  };
  return (
    <Dialog
      open={open}
      onClose={close}
      title={tr("reviewReason.sendBackQuestion")}
      actions={
        <>
          <Button variant="secondary" onClick={close} disabled={busy}>
            {tr("reviewReason.cancel")}
          </Button>
          <Button
            loading={busy}
            disabled={reason.trim().length < 3}
            onClick={() => {
              onConfirm(reason.trim());
              setReason("");
            }}
          >
            {tr("reviewReason.sendBack")}
          </Button>
        </>
      }
    >
      <Field label={tr("reviewReason.reason")} hint={tr("reviewReason.shownToAuthor")} htmlFor="send-back-reason">
        <Textarea
          id="send-back-reason"
          rows={3}
          maxLength={500}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder={tr("reviewReason.questionPlaceholder")}
        />
      </Field>
    </Dialog>
  );
}
