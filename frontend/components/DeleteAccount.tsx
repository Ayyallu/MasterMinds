"use client";

/* US-105: what deletion means, the person's own request and its status. */
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, getToken } from "@/lib/api";
import { tr, useT } from "@/lib/i18n";
import { Alert, AsyncView, Button, Card, CardHeader, Field, Input, useAsync } from "./ui";

export type Deletion = {
  institution_id: number;
  college: string;
  records_kept_years: number | null;
  status: "open" | "withdrawn" | "declined" | "done" | null;
  requested_at: string | null;
  decided_at: string | null;
  reason: string | null;
};

const PATH = "/auth/me/deletion";

function day(value: string | null, lang: string): string {
  return value ? new Date(value).toLocaleDateString(lang, { dateStyle: "medium" }) : "";
}

export function DeletionPanel() {
  useT(); // redraw in the saved language after hydration
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  useEffect(() => setSignedIn(Boolean(getToken())), []);
  return (
    <div className="stack gap-4">
      <div className="stack gap-1">
        <h2 className="strong" style={{ fontSize: "var(--text-md)", margin: 0 }}>{tr("deletion.goesTitle")}</h2>
        <p className="muted" style={{ margin: 0 }}>{tr("deletion.goes")}</p>
      </div>
      <div className="stack gap-1">
        <h2 className="strong" style={{ fontSize: "var(--text-md)", margin: 0 }}>{tr("deletion.staysTitle")}</h2>
        <p className="muted" style={{ margin: 0 }}>{tr("deletion.stays")}</p>
      </div>
      {signedIn === true && <MyRequest />}
      {signedIn === false && (
        <>
          <Alert tone="info">{tr("deletion.signInFirst")}</Alert>
          <Link className="btn btn-primary btn-block" href="/login?next=%2Fdelete-account">{tr("deletion.signIn")}</Link>
        </>
      )}
    </div>
  );
}

function MyRequest() {
  const { lang } = useT();
  const state = useAsync<Deletion[]>(() => api<Deletion[]>(PATH), []);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  async function send(method: "POST" | "DELETE") {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await api(PATH, method === "POST" ? { method, body: { password } } : { method });
      setPassword("");
      setNote(tr(method === "POST" ? "deletion.asked" : "deletion.withdrawn"));
      state.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("deletion.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AsyncView state={state}>
      {(colleges) => {
        const open = colleges.some((c) => c.status === "open");
        return (
          <div className="stack gap-4">
            <ul className="stack gap-2" style={{ margin: 0, paddingInlineStart: "var(--s-5)" }}>
              {colleges.map((c) => (
                <li key={c.institution_id}>
                  {c.records_kept_years
                    ? tr("deletion.keptYears", { college: c.college, n: c.records_kept_years })
                    : tr("deletion.keptUnknown", { college: c.college })}
                </li>
              ))}
            </ul>
            {note && <Alert tone="success">{note}</Alert>}
            {colleges.map((c) =>
              c.status === "open" ? (
                <Alert key={c.institution_id} tone="info">
                  {tr("deletion.open", { date: day(c.requested_at, lang), college: c.college })}
                </Alert>
              ) : c.status === "declined" ? (
                <Alert key={c.institution_id} tone="warning">
                  {tr("deletion.declined", { date: day(c.decided_at, lang), college: c.college, reason: c.reason ?? "" })}
                </Alert>
              ) : null,
            )}
            {error && <Alert tone="error">{error}</Alert>}
            {open ? (
              <Button variant="secondary" loading={busy} onClick={() => void send("DELETE")}>
                {tr("deletion.withdraw")}
              </Button>
            ) : (
              <form
                className="stack gap-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  void send("POST");
                }}
              >
                <p className="muted text-sm" style={{ margin: 0 }}>{tr("deletion.howItWorks")}</p>
                <Field label={tr("deletion.password")} htmlFor="deletion-password">
                  <Input
                    id="deletion-password" type="password" required autoComplete="current-password"
                    value={password} onChange={(e) => setPassword(e.target.value)}
                  />
                </Field>
                <Button type="submit" variant="danger" loading={busy} disabled={!password}>
                  {tr("deletion.ask")}
                </Button>
              </form>
            )}
          </div>
        );
      }}
    </AsyncView>
  );
}

/** A way to the page from the profile and the security settings. */
export function DeleteAccountCard() {
  return (
    <Card pad={false}>
      <CardHeader title={tr("deletion.title")} />
      <div className="card-pad stack gap-3">
        <p className="muted text-sm" style={{ margin: 0 }}>{tr("deletion.subtitle")}</p>
        <div>
          <Link className="btn btn-secondary btn-sm" href="/delete-account">{tr("deletion.title")}</Link>
        </div>
      </div>
    </Card>
  );
}
