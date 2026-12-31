"use client";

/* US-129: "Report this question" under a question the student looks back at,
   and what became of the report. It never changes a mark. */
import { useState } from "react";
import { api } from "@/lib/api";
import { type MessageKey, useT } from "@/lib/i18n";
import { Icon } from "@/components/icons";
import { Alert, Badge, Button, Dialog, Field, Textarea, useToast } from "@/components/ui";

export type ReportState = {
  reason: string;
  outcome: "corrected" | "retired" | "nothing_wrong" | null;
  reply: string | null;
};
/** Where the student saw it: a result, or a practice of their own. */
export type ReportSource = { attempt_id: number } | { practice_id: number };

const REASONS = ["unclear", "no_answer", "many_answers", "broken", "other"] as const;

export function ReportQuestion({
  source,
  versionId,
  number,
  report,
}: {
  source: ReportSource;
  versionId: number;
  number: number;
  report: ReportState | null;
}) {
  const { t } = useT();
  const toast = useToast();
  const [sent, setSent] = useState<ReportState | null>(null);
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const shown = report ?? sent;

  async function send() {
    setBusy(true);
    setError(null);
    try {
      setSent(await api<ReportState>("/student/question-reports", {
        method: "POST",
        body: { ...source, version_id: versionId, reason, comment: comment.trim() || null },
      }));
      setOpen(false);
      toast.push(t("questionReport.thanks"), "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : t("questionReport.failed"));
    } finally {
      setBusy(false);
    }
  }

  if (shown) {
    return (
      <div className="stack gap-1">
        <span className="muted text-sm row gap-2 wrap">
          <Icon.CheckCircle size={14} /> {t("questionReport.reported")}
          {shown.outcome && <Badge tone="neutral">{t(`questionReport.${shown.outcome}` as MessageKey)}</Badge>}
        </span>
        {shown.reply && (
          <p className="text-sm break-any" style={{ margin: 0 }}>
            <span className="muted">{t("questionReport.reply")}: </span>
            {shown.reply}
          </p>
        )}
      </div>
    );
  }
  const wordsNeeded = reason === "other";
  return (
    <>
      <div>
        <Button size="sm" variant="ghost" icon={<Icon.AlertTriangle size={14} />} onClick={() => setOpen(true)} aria-label={t("questionReport.aria", { n: number })}>
          {t("questionReport.button")}
        </Button>
      </div>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={t("questionReport.button")}
        actions={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>{t("ui.cancel")}</Button>
            <Button loading={busy} disabled={!reason || (wordsNeeded && comment.trim().length < 3)} onClick={() => void send()}>
              {t("questionReport.send")}
            </Button>
          </>
        }
      >
        <div className="stack gap-4">
          <Alert tone="info">{t("questionReport.note")}</Alert>
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="label">{t("questionReport.reason")}</legend>
            {REASONS.map((r) => (
              <label key={r} className="row gap-2" style={{ minHeight: 32 }}>
                <input type="radio" name={`reason-${versionId}`} checked={reason === r} onChange={() => setReason(r)} />
                <span>{t(`questionReport.${r}`)}</span>
              </label>
            ))}
          </fieldset>
          <Field label={t("questionReport.comment")} htmlFor={`comment-${versionId}`} hint={t("questionReport.commentHint")}>
            <Textarea id={`comment-${versionId}`} rows={3} maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
        </div>
      </Dialog>
    </>
  );
}
