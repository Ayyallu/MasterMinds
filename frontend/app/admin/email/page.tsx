"use client";

/* US-138: the College Admin sets up the college's own mail server. */
import { useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import {
  Alert, Badge, Button, Card, CardHeader, ConfirmDialog, Field, Input, LoadingState, PageHeader, Select, useAsync, useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";

type Saved = { sender_name: string; sender_email: string; host: string; port: number; username: string; updated_at: string };
type Settings = {
  saved: Saved | null; in_use: boolean; platform_sends: boolean; can_save: boolean; college_name: string;
  ports: number[]; problem: string | null; problem_at: string | null;
};
type Tested = Settings & { ok: boolean; sent_to: string | null };

export default function CollegeEmailPage() {
  const me = useMe();
  const url = `/institutions/${me.active_institution_id}/email-settings`;
  const isAdmin = me.roles.includes("institution_admin");
  const settings = useAsync<Settings | null>(async () => (isAdmin ? api<Settings>(url) : null), [url, isAdmin]);

  if (!isAdmin) return <Alert tone="error">{tr("aiMarking.adminsOnly")}</Alert>;
  if (settings.error) return <Alert tone="error">{settings.error}</Alert>;
  if (!settings.data) return <LoadingState />;
  return (
    <>
      <PageHeader title={tr("mailServer.title")} subtitle={tr("mailServer.subtitle")} />
      <MailServer key={url} url={url} start={settings.data} />
    </>
  );
}

const formOf = (s: Settings) => ({
  sender_name: s.saved?.sender_name ?? s.college_name.slice(0, 100),
  sender_email: s.saved?.sender_email ?? "",
  host: s.saved?.host ?? "",
  port: s.saved?.port ?? 587,
  username: s.saved?.username ?? "",
  password: "",
});

function MailServer({ url, start }: { url: string; start: Settings }) {
  const toast = useToast();
  const [now, setNow] = useState(start);
  const [form, setForm] = useState(formOf(start));
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const text = (key: "sender_name" | "sender_email" | "host" | "username" | "password") => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [key]: e.target.value })),
  });

  async function saveAndTest(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setNow(await api<Settings>(url, { method: "PUT", body: form }));
      setForm((f) => ({ ...f, password: "" }));
      const tested = await api<Tested>(`${url}/test`, { method: "POST" });
      setNow(tested);
      if (tested.ok) toast.push(tr("mailServer.worked", { address: tested.sent_to ?? "" }), "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("aiMarking.failed"));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    try {
      await api(url, { method: "DELETE" });
      toast.push(tr("mailServer.removed"), "success");
      setRemoving(false);
      const left = await api<Settings>(url);
      setNow(left);
      setForm(formOf(left));
      setError(null);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("aiMarking.failed"), "error");
    }
  }

  const using = now.in_use
    ? tr("mailServer.usingOwn", { address: now.saved?.sender_email ?? "" })
    : tr(now.platform_sends ? "mailServer.usingPlatform" : "mailServer.usingNone");

  return (
    <Card pad={false} style={{ maxWidth: 720 }}>
      <CardHeader
        title={tr("mailServer.host")}
        action={<Badge tone={now.in_use ? "success" : "neutral"} dot>{tr(now.in_use ? "mailServer.on" : "mailServer.off")}</Badge>}
      />
      <form className="card-pad stack gap-4" onSubmit={(e) => void saveAndTest(e)}>
        <p style={{ margin: 0 }}>{using}</p>
        {now.in_use && <p className="muted text-sm" style={{ margin: 0 }}>{tr("mailServer.otherCollege")}</p>}
        {now.problem && (
          <Alert tone="error">
            {now.in_use
              ? tr("mailServer.problemAt", { time: now.problem_at ? new Date(now.problem_at).toLocaleString() : "" })
              : tr("mailServer.notWorked")}{" "}
            {now.problem}
          </Alert>
        )}
        {!now.can_save && <Alert tone="info">{tr("mailServer.cannotSave")}</Alert>}
        <Field label={tr("mailServer.senderName")} hint={tr("mailServer.senderNameHint")}>
          <Input {...text("sender_name")} required maxLength={100} aria-label={tr("mailServer.senderName")} />
        </Field>
        <Field label={tr("mailServer.address")}>
          <Input {...text("sender_email")} type="email" required autoComplete="off" aria-label={tr("mailServer.address")} />
        </Field>
        <Field label={tr("mailServer.host")} hint={tr("mailServer.hostHint")}>
          <Input {...text("host")} required autoComplete="off" spellCheck={false} aria-label={tr("mailServer.host")} />
        </Field>
        <Field label={tr("mailServer.port")}>
          <Select
            value={form.port}
            aria-label={tr("mailServer.port")}
            onChange={(e) => setForm((f) => ({ ...f, port: Number(e.target.value) }))}
          >
            {now.ports.map((port) => (
              <option key={port} value={port}>
                {tr(port === 465 ? "mailServer.portSsl" : "mailServer.portStarttls", { port: String(port) })}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={tr("mailServer.username")} hint={tr("mailServer.usernameHint")}>
          <Input {...text("username")} required autoComplete="off" spellCheck={false} aria-label={tr("mailServer.username")} />
        </Field>
        <Field label={tr("mailServer.password")} hint={tr(now.saved ? "mailServer.passwordKeep" : "mailServer.passwordHint")}>
          <Input
            {...text("password")} type="password" required={!now.saved} autoComplete="new-password"
            aria-label={tr("mailServer.password")}
          />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
        <p className="muted text-sm" style={{ margin: 0 }}>{tr("mailServer.testHint")}</p>
        <div className="row gap-3" style={{ flexWrap: "wrap" }}>
          <Button type="submit" loading={busy} disabled={!now.can_save}>{tr("mailServer.saveTest")}</Button>
          {now.saved && (
            <Button type="button" variant="secondary" disabled={busy} onClick={() => setRemoving(true)}>
              {tr("mailServer.remove")}
            </Button>
          )}
        </div>
      </form>
      <ConfirmDialog
        open={removing} title={tr("mailServer.removeTitle")} confirmLabel={tr("mailServer.remove")}
        tone="danger" message={tr("mailServer.removeText")} onConfirm={() => void remove()} onClose={() => setRemoving(false)}
      />
    </Card>
  );
}
