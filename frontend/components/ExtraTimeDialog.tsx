"use client";

/* US-17 (gap #7): a College Admin gives one student extra time, for one exam or
   for all exams. Only College Admins see this; it applies to attempts started
   after saving. */
import { useState } from "react";
import { api } from "@/lib/api";
import { getAll } from "@/lib/paging";
import { Alert, Button, Dialog, Field, Input, Select, Table, useAsync, useToast } from "./ui";
import { tr } from "@/lib/i18n";

type Row = {
  id: number; exam_id: number | null; exam_title: string | null;
  duration_minutes: number | null; extra_percent: number;
};
type ExamRow = { id: number; title: string; status: string };

export function ExtraTimeDialog({
  institutionId, student, onClose,
}: {
  institutionId: number;
  student: { user_id: number; full_name: string };
  onClose: () => void;
}) {
  const base = `/institutions/${institutionId}`;
  const toast = useToast();
  const rows = useAsync<Row[]>(() => api(`${base}/accommodations?student_user_id=${student.user_id}`), [base, student.user_id]);
  const exams = useAsync<ExamRow[]>(() => getAll(`${base}/exams`), [base]);
  const [examId, setExamId] = useState("");
  const [percent, setPercent] = useState("25");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const n = Number(percent);
    if (!Number.isInteger(n) || n < 1 || n > 200) {
      setError(tr("extraTime.percentRange"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api(`${base}/accommodations`, {
        method: "PUT",
        body: { student_user_id: student.user_id, exam_id: examId ? Number(examId) : null, extra_percent: n },
      });
      toast.push(tr("extraTime.saved"), "success");
      await rows.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("extraTime.failed"));
    } finally {
      setBusy(false);
    }
  }

  async function remove(row: Row) {
    setBusy(true);
    setError(null);
    try {
      await api(`${base}/accommodations/${row.id}`, { method: "DELETE" });
      toast.push(tr("extraTime.removed"), "success");
      await rows.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("extraTime.failed"));
    } finally {
      setBusy(false);
    }
  }

  const list = rows.data ?? [];
  const openExams = (exams.data ?? []).filter((x) => !["cancelled", "archived"].includes(x.status));
  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("extraTime.title", { name: student.full_name })}
      actions={<Button variant="secondary" onClick={onClose}>{tr("extraTime.close")}</Button>}
    >
      <div className="stack gap-4">
        <p className="muted text-sm" style={{ margin: 0 }}>{tr("extraTime.explain")}</p>
        {list.length === 0 ? (
          <p className="muted" style={{ margin: 0 }}>{rows.loading ? tr("extraTime.loading") : tr("extraTime.none")}</p>
        ) : (
          <Table columns={[tr("extraTime.appliesTo"), tr("extraTime.extra"), ""]}>
            {list.map((r) => (
              <tr key={r.id}>
                <td>{r.exam_id ? r.exam_title : tr("extraTime.allExams")}</td>
                <td>
                  +{r.extra_percent}%
                  {r.duration_minutes ? <span className="muted text-sm"> ({tr("extraTime.minutes", { n: Math.ceil(r.duration_minutes * r.extra_percent / 100) })})</span> : null}
                </td>
                <td>
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => void remove(r)}
                    aria-label={tr("extraTime.removeFor", { what: r.exam_id ? r.exam_title ?? "" : tr("extraTime.allExams") })}>
                    {tr("extraTime.remove")}
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
        <form className="row gap-3 wrap" style={{ alignItems: "flex-end" }} onSubmit={save}>
          <Field label={tr("extraTime.exam")} htmlFor="xt-exam">
            <Select id="xt-exam" value={examId} onChange={(e) => setExamId(e.target.value)}>
              <option value="">{tr("extraTime.allExams")}</option>
              {openExams.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}
            </Select>
          </Field>
          <Field label={tr("extraTime.percentLabel")} htmlFor="xt-percent">
            <Input id="xt-percent" type="number" inputMode="numeric" value={percent}
              onChange={(e) => setPercent(e.target.value)} style={{ width: 100 }} />
          </Field>
          <Button type="submit" loading={busy}>{tr("extraTime.save")}</Button>
        </form>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
