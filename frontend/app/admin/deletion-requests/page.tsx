"use client";

/* US-105: the College Admin completes or declines account deletion requests. */
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { tr, useT } from "@/lib/i18n";
import { useMe } from "@/components/SessionProvider";
import {
  Alert, AsyncView, Button, Card, ConfirmDialog, Dialog, EmptyState, Field, Input, PageHeader, Tabs, Textarea,
  useAsync, useToast,
} from "@/components/ui";

type Request = {
  id: number;
  full_name: string;
  email: string | null;
  roll_number: string | null;
  requested_at: string;
  decided_at: string | null;
  reason: string | null;
};
type Listed = { records_kept_years: number | null; items: Request[] };
type Tab = "open" | "done" | "declined";

export default function DeletionRequestsPage() {
  const me = useMe();
  const { lang } = useT();
  const toast = useToast();
  const base = `/institutions/${me.active_institution_id}/deletion-requests`;
  const [tab, setTab] = useState<Tab>("open");
  const state = useAsync<Listed>(() => api<Listed>(`${base}?status=${tab}`), [base, tab]);
  const [chosen, setChosen] = useState<{ request: Request; action: "delete" | "decline" } | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const date = (value: string) => new Date(value).toLocaleDateString(lang, { dateStyle: "medium" });

  if (!me.roles.includes("institution_admin")) return <Alert tone="error">{tr("deletionAdmin.adminsOnly")}</Alert>;

  function close() {
    setChosen(null);
    setReason("");
  }

  async function decide() {
    if (!chosen) return;
    setBusy(true);
    try {
      if (chosen.action === "delete") {
        const r = await api<{ account_emptied: boolean }>(`${base}/${chosen.request.id}/complete`, { method: "POST" });
        toast.push(tr(r.account_emptied ? "deletionAdmin.deleted" : "deletionAdmin.left"), "success");
      } else {
        await api(`${base}/${chosen.request.id}/decline`, { method: "POST", body: { reason: reason.trim() } });
        toast.push(tr("deletionAdmin.declined"), "success");
      }
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("deletion.failed"), "error");
    } finally {
      setBusy(false);
      close();
      state.reload();
    }
  }

  return (
    <>
      <PageHeader title={tr("deletionAdmin.title")} subtitle={tr("deletionAdmin.subtitle")} />
      <div className="stack gap-4" style={{ maxWidth: 860 }}>
        <Tabs
          tabs={[
            { id: "open", label: tr("deletionAdmin.open") },
            { id: "done", label: tr("deletionAdmin.done") },
            { id: "declined", label: tr("deletionAdmin.declinedTab") },
          ]}
          value={tab}
          onChange={setTab}
        />
        <AsyncView state={state}>
          {(data) => (
            <div className="stack gap-6">
              {data.items.length === 0 ? (
                <Card><EmptyState title={tr("deletionAdmin.none")} /></Card>
              ) : (
                <Card pad={false}>
                  <ul className="dash-list">
                    {data.items.map((r) => (
                      <li key={r.id} className="dash-row wrap">
                        <div className="stack" style={{ minWidth: 0 }}>
                          <span className="strong break-any">{r.full_name}</span>
                          <span className="muted text-sm break-any">{[r.roll_number, r.email].filter(Boolean).join(" · ")}</span>
                          <span className="muted text-sm">
                            {r.decided_at
                              ? tr("deletionAdmin.decided", { date: date(r.decided_at) })
                              : tr("deletionAdmin.requested", { date: date(r.requested_at) })}
                          </span>
                          {r.reason && <span className="text-sm break-any">{r.reason}</span>}
                        </div>
                        {tab === "open" && (
                          <div className="row gap-2">
                            <Button size="sm" variant="secondary" onClick={() => setChosen({ request: r, action: "decline" })}>
                              {tr("deletionAdmin.decline")}
                            </Button>
                            <Button size="sm" variant="danger" onClick={() => setChosen({ request: r, action: "delete" })}>
                              {tr("deletionAdmin.delete")}
                            </Button>
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                </Card>
              )}
              {tab === "open" && <KeptYears base={base} years={data.records_kept_years} />}
            </div>
          )}
        </AsyncView>
      </div>

      <ConfirmDialog
        open={chosen?.action === "delete"}
        onClose={close}
        onConfirm={() => void decide()}
        title={tr("deletionAdmin.confirmTitle", { name: chosen?.request.full_name ?? "" })}
        message={tr("deletionAdmin.confirmBody")}
        confirmLabel={tr("deletionAdmin.delete")}
        tone="danger"
        loading={busy}
      />
      <Dialog
        open={chosen?.action === "decline"}
        onClose={close}
        title={tr("deletionAdmin.declineTitle", { name: chosen?.request.full_name ?? "" })}
        actions={
          <>
            <Button variant="secondary" onClick={close} disabled={busy}>{tr("deletionAdmin.cancel")}</Button>
            <Button loading={busy} disabled={reason.trim().length < 3} onClick={() => void decide()}>
              {tr("deletionAdmin.decline")}
            </Button>
          </>
        }
      >
        <Field label={tr("deletionAdmin.reason")} hint={tr("deletionAdmin.reasonHint")} htmlFor="decline-reason">
          <Textarea id="decline-reason" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      </Dialog>
    </>
  );
}

function KeptYears({ base, years }: { base: string; years: number | null }) {
  const toast = useToast();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => setValue(years ? String(years) : ""), [years]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api(`${base}/records-kept`, { method: "PUT", body: { years: value ? Number(value) : null } });
      toast.push(tr("deletionAdmin.saved"), "success");
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("deletion.failed"), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <form className="stack gap-3" onSubmit={save}>
        <Field label={tr("deletionAdmin.years")} hint={tr("deletionAdmin.yearsHint")} htmlFor="kept-years">
          <Input id="kept-years" type="number" min={1} max={99} value={value} onChange={(e) => setValue(e.target.value)} style={{ maxWidth: 140 }} />
        </Field>
        <div><Button type="submit" variant="secondary" loading={busy}>{tr("deletionAdmin.save")}</Button></div>
      </form>
    </Card>
  );
}
