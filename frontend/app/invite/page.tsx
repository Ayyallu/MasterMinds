"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useUrlToken } from "@/lib/urlToken";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input } from "@/components/ui";
import { tr } from "@/lib/i18n";

export default function AcceptInvitationPage() {
  const urlToken = useUrlToken();
  const [token, setToken] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (urlToken) setToken(urlToken);
  }, [urlToken]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (password !== confirm) {
      setError(tr("invite.theTwoPasswordsDontMatch"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api("/invitations/accept", {
        method: "POST",
        auth: false,
        body: { token: token.trim(), full_name: fullName.trim(), password },
      });
      setDone(true);
      setPassword("");
      setConfirm("");
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("invite.couldNotAcceptTheInvitation"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      eyebrow={tr("invite.invitation")}
      title={tr("invite.joinYourInstitution")}
      subtitle={tr("invite.setYourNameAndA")}
    >
      {done ? (
        <div className="stack gap-4">
          <Alert tone="success">{tr("invite.yourAccountIsReadySign")}</Alert>
          <div className="row gap-3 wrap">
            <Link className="btn btn-primary" href="/login">{tr("invite.signIn")}</Link>
          </div>
        </div>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          {!urlToken && (
            <Field label={tr("invite.invitationCode")} hint={tr("invite.pasteTheCodeFromYour")}>
              <Input required value={token} onChange={(e) => setToken(e.target.value)} className="mono" aria-label={tr("invite.invitationCode")} />
            </Field>
          )}
          <Field label={tr("invite.fullName")}>
            <Input required maxLength={255} autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} aria-label={tr("invite.fullName")} />
          </Field>
          <Field label={tr("invite.password")} hint={tr("invite.useAtLeast8Characters")}>
            <Input type="password" minLength={8} required autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label={tr("invite.password")} />
          </Field>
          <Field label={tr("invite.confirmPassword")}>
            <Input type="password" minLength={8} required autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-label={tr("invite.confirmPassword")} />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy} disabled={!token.trim()}>
            {tr("invite.activateAccount")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
