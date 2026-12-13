"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { formatInZone } from "@/lib/zonedTime";
import { Alert, Badge, Button, Dialog, Field, Input, LoadingState, Table, Textarea, useAsync, useToast } from "./ui";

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
      setError(`Enter a whole number from 0 to ${total}.`);
      return;
    }
    if (!reason.trim()) {
      setError("A reason is required");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api(`/institutions/${institutionId}/attempts/${row.attempt_id}/correct`, {
        method: "POST",
        body: { awarded_marks: value, reason: reason.trim() },
      });
      toast.push(`Score corrected to ${value} / ${total}.`, "success");
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the correction.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={`Correct score: ${row.student_name ?? "student"}`}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button onClick={save} loading={saving}>Save correction</Button>
        </>
      }
    >
      <div className="stack gap-4">
        <p className="muted text-sm" style={{ margin: 0 }}>
          Current score: <strong>{row.awarded_marks ?? "—"} / {total}</strong>. The change is recorded in the score
          history and the audit log with your name and reason. Re-scoring the exam will keep this correction.
        </p>
        <Field label={`New score (0–${total})`}>
          <Input
            type="number"
            min={0}
            max={total}
            step={1}
            value={marks}
            onChange={(e) => setMarks(e.target.value)}
            aria-label="New score"
          />
        </Field>
        <Field label="Reason" hint="Required. For example: Q3 answer key was wrong; accepted after appeal.">
          <Textarea value={reason} maxLength={500} rows={3} onChange={(e) => setReason(e.target.value)} aria-label="Reason" />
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
    <Dialog open onClose={onClose} title={`Score history: ${row.student_name ?? "student"}`} actions={<Button onClick={onClose}>Done</Button>}>
      {history.loading && !history.data ? (
        <LoadingState />
      ) : history.error ? (
        <Alert tone="error">{history.error}</Alert>
      ) : (
        <Table columns={["When", "Change", "Score", "Reason", "By"]}>
          {[...(history.data?.entries ?? [])].reverse().map((h) => (
            <tr key={h.score_version}>
              <td className="text-sm" style={{ whiteSpace: "nowrap" }}>{formatInZone(h.at, history.data?.time_zone ?? "UTC")}</td>
              <td>
                <Badge tone={h.kind === "correction" ? "warning" : "neutral"}>
                  {h.kind === "correction" ? "Correction" : "Automatic"}
                </Badge>
              </td>
              <td className="tabular" style={{ whiteSpace: "nowrap" }}>
                {h.previous_marks !== null ? `${h.previous_marks} → ` : ""}
                <strong>{h.awarded_marks}</strong> / {h.total_marks}
              </td>
              <td className="text-sm">{h.reason ?? <span className="muted">—</span>}</td>
              <td className="text-sm">{h.by_name ?? <span className="muted">System</span>}</td>
            </tr>
          ))}
        </Table>
      )}
    </Dialog>
  );
}
