"use client";

/* US-130 and US-131: the certificates of one skill test, for staff. */
import { useState } from "react";
import { api } from "@/lib/api";
import { certificateDate } from "@/lib/certificateDate";
import { tr, useT } from "@/lib/i18n";
import { Alert, AsyncView, Badge, Button, Card, CardHeader, Dialog, Field, Table, Textarea, useAsync, useToast } from "./ui";

type Row = {
  id: number;
  number: string;
  full_name: string;
  register_number: string | null;
  issued_on: string;
  status: "valid" | "score" | "withdrawn" | "account";
  reason: string | null;
};

const STATUS = {
  valid: "certificates.valid",
  score: "certificates.score",
  withdrawn: "certificates.withdrawn",
  account: "certificates.account",
} as const;

/** `version` changes when the scores do, which can end or bring back certificates. */
export function ExamCertificates({ institutionId, examId, canWithdraw, version }: { institutionId: number; examId: number; canWithdraw: boolean; version: unknown }) {
  const { lang } = useT();
  const toast = useToast();
  const state = useAsync<{ certificates: Row[] }>(() => api(`/institutions/${institutionId}/exams/${examId}/certificates`), [institutionId, examId, version]);
  const [row, setRow] = useState<Row | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function withdraw() {
    if (!row) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/institutions/${institutionId}/certificates/${row.id}/withdraw`, { method: "POST", body: { reason } });
      toast.push(tr("certificates.done"), "success");
      setRow(null);
      state.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminResults.actionFailed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card pad={false} style={{ marginTop: "var(--s-6)" }}>
      <CardHeader title={tr("certificates.title")} />
      <div className="card-pad">
        <AsyncView state={state}>
          {({ certificates }) =>
            certificates.length === 0 ? (
              <p className="muted text-sm" style={{ margin: 0 }}>{tr("certificates.none")}</p>
            ) : (
              <Table columns={[tr("certificates.roll"), tr("certificates.student"), tr("certificates.number"), tr("certificates.date"), tr("certificates.status"), ...(canWithdraw ? [""] : [])]}>
                {certificates.map((c) => (
                  <tr key={c.id}>
                    <td>{c.register_number ?? ""}</td>
                    <td>{c.full_name}</td>
                    <td className="mono" style={{ whiteSpace: "nowrap" }}>{c.number}</td>
                    <td>{certificateDate(c.issued_on, lang)}</td>
                    <td>
                      <Badge tone={c.status === "valid" ? "success" : "danger"}>{tr(STATUS[c.status])}</Badge>
                      {c.reason && <div className="muted text-sm break-any">{c.reason}</div>}
                    </td>
                    {canWithdraw && (
                      <td>
                        {c.status === "valid" && (
                          <Button size="sm" variant="ghost" aria-label={tr("certificates.withdrawOf", { name: c.full_name })} onClick={() => { setReason(""); setError(null); setRow(c); }}>
                            {tr("certificates.withdraw")}
                          </Button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </Table>
            )
          }
        </AsyncView>
      </div>
      <Dialog
        open={row !== null}
        onClose={() => setRow(null)}
        title={tr("certificates.withdrawTitle", { name: row?.full_name ?? "" })}
        actions={
          <>
            <Button variant="secondary" disabled={busy} onClick={() => setRow(null)}>{tr("examForm.cancel")}</Button>
            <Button variant="danger" loading={busy} disabled={reason.trim().length < 3} onClick={() => void withdraw()}>{tr("certificates.withdraw")}</Button>
          </>
        }
      >
        <div className="stack gap-4">
          <p style={{ margin: 0 }}>{tr("certificates.withdrawBody")}</p>
          <Field label={tr("certificates.reason")} hint={tr("certificates.reasonHint")} htmlFor="withdraw-reason">
            <Textarea id="withdraw-reason" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
        </div>
      </Dialog>
    </Card>
  );
}
