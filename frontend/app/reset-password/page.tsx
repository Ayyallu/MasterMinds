"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useUrlToken } from "@/lib/urlToken";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input } from "@/components/ui";
import { tr } from "@/lib/i18n";

/** Sets a password from a reset link or an admin-issued activation link. */
export default function ResetPasswordPage() {
  const urlToken = useUrlToken();
  const [token, setToken] = useState("");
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
      setError(tr("resetPassword.theTwoPasswordsDontMatch"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password/reset-confirm", {
        method: "POST",
        auth: false,
        body: { token: token.trim(), new_password: password },
      });
      setDone(true);
      setPassword("");
      setConfirm("");
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("resetPassword.couldNotSetThePassword"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout eyebrow={tr("resetPassword.accountHelp")} title={tr("resetPassword.setYourPassword")} subtitle={tr("resetPassword.chooseANewPasswordFor")}>
      {done ? (
        <div className="stack gap-4">
          <Alert tone="success">{tr("resetPassword.yourPasswordIsSetYou")}</Alert>
          <div className="row gap-3 wrap">
            <Link className="btn btn-primary" href="/login">{tr("resetPassword.signIn")}</Link>
          </div>
        </div>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          {!urlToken && (
            <Field label={tr("resetPassword.resetCode")} hint={tr("resetPassword.pasteTheCodeFromYour")}>
              <Input required value={token} onChange={(e) => setToken(e.target.value)} className="mono" aria-label={tr("resetPassword.resetCode")} />
            </Field>
          )}
          <Field label={tr("resetPassword.newPassword")} hint={tr("resetPassword.useAtLeast8Characters")}>
            <Input type="password" minLength={8} required autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label={tr("resetPassword.newPassword")} />
          </Field>
          <Field label={tr("resetPassword.confirmNewPassword")}>
            <Input type="password" minLength={8} required autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-label={tr("resetPassword.confirmNewPassword")} />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy} disabled={!token.trim()}>
            {tr("resetPassword.setPassword")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
