"use client";

/* US-58: the Super Admin resets the passwords of a whole college: check first,
   confirm with the college code and an authenticator code, follow the emails,
   and download the links of people without an email once. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { newId } from "@/lib/integrity";
import { Icon } from "@/components/icons";
import type { InstitutionProfile } from "@/components/Institution";
import {
  Alert, AsyncView, Button, Card, CardHeader, ConfirmDialog, EmptyState, Field, Input, PageHeader, Stat, Table, useAsync,
} from "@/components/ui";
import { tr, type MessageKey } from "@/lib/i18n";

type Scope = "all" | "students" | "staff";
type Counts = { accounts: number; links: number; without_email: number; skipped: Record<string, number> };
type Preview = Counts & {
  scope: Scope;
  email_ready: boolean;
  active: boolean;
  blocking_exams: { id: number; title: string; start_at: string | null }[];
};
type Reset = Counts & {
  id: number;
  scope: Scope;
  reason: string;
  created_at: string;
  by_name: string | null;
  delivery: { sent: number; waiting: number; failed: number; not_sent: number } | null;
  links_ready: boolean;
};

const SCOPES: Record<Scope, MessageKey> = { all: "bulkReset.all", students: "bulkReset.students", staff: "bulkReset.staff" };
const SKIPPED: Record<string, MessageKey> = {
  self: "bulkReset.skipSelf",
  super_admin: "bulkReset.skipSuper",
  disabled: "bulkReset.skipDisabled",
  pending: "bulkReset.skipPending",
  writing_exam: "bulkReset.skipWriting",
};
const REFRESH_MS = 10_000;

const when = (iso: string) => new Date(iso).toLocaleString();
const message = (err: unknown) => (err instanceof Error ? err.message : tr("bulkReset.failed"));

export default function PasswordResetsPage() {
  const { institutionId } = useParams<{ institutionId: string }>();
  const id = Number(institutionId);
  const path = `/admin/institutions/${id}/password-resets`;
  const college = useAsync<InstitutionProfile>(() => api<InstitutionProfile>(`/institutions/${id}/profile`), [id]);
  const resets = useAsync<Reset[]>(() => api<Reset[]>(path), [path]);
  const [scope, setScope] = useState<Scope>("students");
  const [preview, setPreview] = useState<Preview | null>(null);
  // One key per check: sending the same confirmation again resets nobody twice.
  const [key, setKey] = useState("");
  const [code, setCode] = useState("");
  const [reason, setReason] = useState("");
  const [totp, setTotp] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const waiting = resets.data?.some((r) => (r.delivery?.waiting ?? 0) > 0) ?? false;
  const { reload } = resets;
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => void reload(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [waiting, reload]);

  async function run(task: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await task();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  const check = () =>
    run(async () => {
      setDone(false);
      setPreview(await api<Preview>(`${path}/preview`, { method: "POST", body: { scope } }));
      setKey(newId());
    });

  const confirm = () =>
    run(async () => {
      try {
        await api<Reset>(path, {
          method: "POST",
          body: { scope, reason: reason.trim(), college_code: code, totp_code: totp.trim(), idempotency_key: key },
        });
      } finally {
        setTotp("");
      }
      setPreview(null);
      setCode("");
      setReason("");
      setDone(true);
      await reload();
    });

  const blocked = !!preview && (!preview.active || preview.blocking_exams.length > 0);
  const collegeCode = college.data?.code ?? "";
  const ready =
    code.trim().toUpperCase() === collegeCode.toUpperCase() && reason.trim().length >= 3 && /^\d{6}$/.test(totp.trim());

  return (
    <>
      <PageHeader
        title={college.data ? tr("bulkReset.title", { name: college.data.name }) : tr("adminInstitutions.resetPasswords")}
        subtitle={tr("bulkReset.subtitle")}
        actions={
          <Link href="/admin/institutions" className="btn btn-secondary">
            {tr("adminInstitutionsInstitutionIdImport.backToInstitutions")}
          </Link>
        }
      />
      <div className="stack gap-5">
      {college.error && <Alert tone="error">{college.error}</Alert>}
      <Card>
        <div className="stack gap-4">
          <div className="row gap-4 wrap" role="radiogroup" aria-label={tr("bulkReset.who")}>
            <strong>{tr("bulkReset.who")}</strong>
            {(Object.keys(SCOPES) as Scope[]).map((s) => (
              <label key={s} className="row gap-2">
                <input
                  type="radio"
                  name="scope"
                  checked={scope === s}
                  disabled={busy}
                  onChange={() => {
                    setScope(s);
                    setPreview(null);
                    setError(null);
                  }}
                />
                {tr(SCOPES[s])}
              </label>
            ))}
          </div>
          <div>
            <Button variant="secondary" onClick={() => void check()} loading={busy && !preview} disabled={busy} icon={<Icon.Search size={16} />}>
              {tr("bulkReset.check")}
            </Button>
          </div>
          {done && <Alert tone="success">{tr("bulkReset.done")}</Alert>}
          {error && <Alert tone="error">{error}</Alert>}
        </div>
      </Card>

      {preview && (
        <Card pad={false}>
          <CardHeader title={tr("bulkReset.preview")} />
          <div className="card-pad stack gap-4">
            <div className="grid grid-stats">
              <Stat label={tr("bulkReset.accounts")} value={preview.accounts} icon={<Icon.User size={18} />} />
              <Stat label={tr("bulkReset.noEmail")} value={preview.without_email} icon={<Icon.AlertCircle size={18} />} />
              <Stat
                label={tr("bulkReset.skipped")}
                value={Object.values(preview.skipped).reduce((a, b) => a + b, 0)}
                icon={<Icon.CheckCircle size={18} />}
              />
            </div>
            {Object.keys(preview.skipped).length > 0 && (
              <ul className="muted" style={{ margin: 0 }}>
                {Object.entries(preview.skipped).map(([why, n]) => (
                  <li key={why}>{SKIPPED[why] ? tr(SKIPPED[why], { n }) : `${why}: ${n}`}</li>
                ))}
              </ul>
            )}
            {!preview.active && <Alert tone="error">{tr("bulkReset.notActive")}</Alert>}
            {preview.blocking_exams.length > 0 && (
              <Alert tone="error">
                {tr("bulkReset.examsBlock")}
                <ul style={{ margin: 0 }}>
                  {preview.blocking_exams.map((e) => (
                    <li key={e.id}>{e.start_at ? tr("bulkReset.examStarts", { title: e.title, when: when(e.start_at) }) : e.title}</li>
                  ))}
                </ul>
              </Alert>
            )}
            {!preview.email_ready ? (
              <Alert tone="warning">{tr("bulkReset.emailOff")}</Alert>
            ) : (
              preview.links > 0 && <Alert tone="info">{tr("bulkReset.listNeeded", { n: preview.links })}</Alert>
            )}
            {!blocked && preview.accounts > 0 && (
              <form
                className="stack gap-4"
                aria-label={tr("bulkReset.confirmTitle")}
                onSubmit={(e) => {
                  e.preventDefault();
                  if (ready && !busy) void confirm();
                }}
              >
                <h3 style={{ margin: 0 }}>{tr("bulkReset.confirmTitle")}</h3>
                <Field label={tr("bulkReset.code")} htmlFor="reset-code" hint={tr("bulkReset.codeHint", { code: collegeCode })}>
                  <Input id="reset-code" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" spellCheck={false} maxLength={64} />
                </Field>
                <Field label={tr("bulkReset.reason")} htmlFor="reset-reason" hint={tr("bulkReset.reasonHint")}>
                  <Input id="reset-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
                </Field>
                <Field label={tr("bulkReset.totp")} htmlFor="reset-totp" hint={tr("bulkReset.totpHint")}>
                  <Input id="reset-totp" value={totp} onChange={(e) => setTotp(e.target.value)} inputMode="numeric" autoComplete="one-time-code" maxLength={6} />
                </Field>
                <div>
                  <Button type="submit" variant="danger" loading={busy} disabled={!ready}>
                    {tr("bulkReset.button", { n: preview.accounts })}
                  </Button>
                </div>
              </form>
            )}
          </div>
        </Card>
      )}

      <Card pad={false}>
        <CardHeader title={tr("bulkReset.history")} />
        <AsyncView state={resets} isEmpty={(d) => d.length === 0} empty={<EmptyState title={tr("bulkReset.none")} />}>
          {(rows) => (
            <>
              <Table columns={[tr("bulkReset.colWhen"), tr("bulkReset.colWho"), tr("bulkReset.reason"), tr("bulkReset.colEmails"), tr("bulkReset.colLinks")]}>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>
                      {when(r.created_at)}
                      {r.by_name && <div className="muted text-sm">{r.by_name}</div>}
                    </td>
                    <td>{tr(SCOPES[r.scope])}: {r.accounts}</td>
                    <td>{r.reason}</td>
                    <td>
                      {r.delivery ? tr("bulkReset.delivery", r.delivery) : tr("bulkReset.deliveryOld")}
                      {!!r.delivery?.not_sent && <div className="muted text-sm">{tr("bulkReset.notSent", { n: r.delivery.not_sent })}</div>}
                    </td>
                    <td>
                      {r.links_ready ? (
                        <DownloadLinks path={`${path}/${r.id}/links`} count={r.links} file={`password-links-${collegeCode.toLowerCase()}-${r.id}.csv`} onDone={reload} />
                      ) : r.links > 0 ? (
                        tr("bulkReset.downloaded")
                      ) : (
                        "0"
                      )}
                    </td>
                  </tr>
                ))}
              </Table>
              {rows.some((r) => r.delivery?.failed) && (
                <div className="card-pad"><Alert tone="warning">{tr("bulkReset.failedHint")}</Alert></div>
              )}
            </>
          )}
        </AsyncView>
      </Card>
      </div>
    </>
  );
}

function DownloadLinks({ path, count, file, onDone }: { path: string; count: number; file: string; onDone: () => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download() {
    setBusy(true);
    setError(null);
    try {
      const { csv } = await api<{ csv: string }>(path, { method: "POST" });
      // The mark at the start lets Excel read names in Indian scripts.
      const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = file;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      await onDone();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
      setOpen(false);
    }
  }

  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>{tr("bulkReset.download", { n: count })}</Button>
      {error && <Alert tone="error">{error}</Alert>}
      <ConfirmDialog
        open={open}
        onClose={() => setOpen(false)}
        onConfirm={() => void download()}
        title={tr("bulkReset.downloadTitle")}
        message={tr("bulkReset.downloadBody")}
        confirmLabel={tr("bulkReset.download", { n: count })}
        tone="danger"
        loading={busy}
      />
    </>
  );
}
