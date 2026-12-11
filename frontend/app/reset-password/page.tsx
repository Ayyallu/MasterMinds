"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useUrlToken } from "@/lib/urlToken";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input } from "@/components/ui";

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
      setError("The two passwords don't match.");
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
      setError(err instanceof Error ? err.message : "Could not set the password.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout eyebrow="Account help" title="Set your password" subtitle="Choose a new password for your account.">
      {done ? (
        <div className="stack gap-4">
          <Alert tone="success">Your password is set. You can sign in now.</Alert>
          <div className="row gap-3 wrap">
            <Link className="btn btn-primary" href="/student">Student sign in</Link>
            <Link className="btn btn-secondary" href="/admin">Staff sign in</Link>
          </div>
        </div>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          {!urlToken && (
            <Field label="Reset code" hint="Paste the code from your reset or activation link.">
              <Input required value={token} onChange={(e) => setToken(e.target.value)} className="mono" aria-label="Reset code" />
            </Field>
          )}
          <Field label="New password" hint="Use at least 8 characters.">
            <Input type="password" minLength={8} required autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="New password" />
          </Field>
          <Field label="Confirm new password">
            <Input type="password" minLength={8} required autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-label="Confirm new password" />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy} disabled={!token.trim()}>
            Set password
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
