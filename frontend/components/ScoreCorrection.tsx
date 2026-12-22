"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { formatInZone } from "@/lib/zonedTime";
import { Alert, Badge, Button, Dialog, Field, Input, LoadingState, Table, Textarea, useAsync, useToast } from "./ui";
import { tr } from "@/lib/i18n";

export type CorrectableRow = {
  attempt_id: number;
  student_name?: string;
  awarded_marks: number | null;
  total_marks: number | null;
};

type HistoryEntry = {
  score_version: number;
  kind: "automatic" | "correction";
  previous_marks: number | null;
  awarded_marks: number;
  total_marks: number;
  reason: string | null;
  by_name: string | null;
  at: string;
};

/** Institution Admin corrects one attempt's score, with a required reason (US-09). */
export function CorrectScoreDialog({
  institutionId,
  row,
  onClose,
  onSaved,
}: {
  institutionId: number;
  row: CorrectableRow;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const total = row.total_marks ?? 0;
  const [marks, setMarks] = useState(String(row.awarded_marks ?? ""));
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function save() {
    const value = Number(marks);
    if (marks.trim() === "" || !Number.isInteger(value) || value < 0 || value > total) {
      setError(tr("scoreCorrection.enterAWholeNumberFrom", { total }));
      return;
    }
    if (!reason.trim()) {
      setError(tr("scoreCorrection.aReasonIsRequired"));
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api(`/institutions/${institutionId}/attempts/${row.attempt_id}/correct`, {
        method: "POST",
        body: { awarded_marks: value, reason: reason.trim() },
      });
      toast.push(tr("scoreCorrection.scoreCorrectedTo", { value, total }), "success");
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("scoreCorrection.couldNotSaveTheCorrection"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("scoreCorrection.correctScore", { v: row.student_name ?? "student" })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>{tr("scoreCorrection.cancel")}</Button>
          <Button onClick={save} loading={saving}>{tr("scoreCorrection.saveCorrection")}</Button>
        </>
      }
    >
      <div className="stack gap-4">
        <p className="muted text-sm" style={{ margin: 0 }}>
          {tr("scoreCorrection.currentScore")}{" "}<strong>{row.awarded_marks ?? "—"} / {total}</strong>{tr("scoreCorrection.theChangeIsRecordedIn")}
        </p>
        <Field label={tr("scoreCorrection.newScore0", { total })}>
          <Input
            type="number"
            min={0}
            max={total}
            step={1}
            value={marks}
            onChange={(e) => setMarks(e.target.value)}
            aria-label={tr("scoreCorrection.newScore")}
          />
        </Field>
        <Field label={tr("scoreCorrection.reason")} hint={tr("scoreCorrection.requiredForExampleQ3Answer")}>
          <Textarea value={reason} maxLength={500} rows={3} onChange={(e) => setReason(e.target.value)} aria-label={tr("scoreCorrection.reason")} />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}

/** Every score an attempt has had: old and new score, reason, who and when. */
export function ScoreHistoryDialog({
  institutionId,
  row,
  onClose,
}: {
  institutionId: number;
  row: CorrectableRow;
  onClose: () => void;
}) {
  const history = useAsync<{ entries: HistoryEntry[]; time_zone: string }>(
    () => api(`/institutions/${institutionId}/attempts/${row.attempt_id}/score-history`),
    [institutionId, row.attempt_id],
  );
  return (
    <Dialog open onClose={onClose} title={tr("scoreCorrection.scoreHistory", { v: row.student_name ?? "student" })} actions={<Button onClick={onClose}>{tr("scoreCorrection.done")}</Button>}>
      {history.loading && !history.data ? (
        <LoadingState />
      ) : history.error ? (
        <Alert tone="error">{history.error}</Alert>
      ) : (
        <Table columns={[tr("scoreCorrection.when"), tr("scoreCorrection.change"), tr("scoreCorrection.score"), tr("scoreCorrection.reason"), tr("scoreCorrection.by")]}>
          {[...(history.data?.entries ?? [])].reverse().map((h) => (
            <tr key={h.score_version}>
              <td className="text-sm" style={{ whiteSpace: "nowrap" }}>{formatInZone(h.at, history.data?.time_zone ?? "UTC")}</td>
              <td>
                <Badge tone={h.kind === "correction" ? "warning" : "neutral"}>
                  {h.kind === "correction" ? tr("scoreCorrection.correction") : tr("scoreCorrection.automatic")}
                </Badge>
              </td>
              <td className="tabular" style={{ whiteSpace: "nowrap" }}>
                {h.previous_marks !== null ? `${h.previous_marks} → ` : ""}
                <strong>{h.awarded_marks}</strong> / {h.total_marks}
              </td>
              <td className="text-sm">{h.reason ?? <span className="muted">—</span>}</td>
              <td className="text-sm">{h.by_name ?? <span className="muted">{tr("scoreCorrection.system")}</span>}</td>
            </tr>
          ))}
        </Table>
      )}
    </Dialog>
  );
}
