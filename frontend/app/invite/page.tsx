"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useUrlToken } from "@/lib/urlToken";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input } from "@/components/ui";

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
      setError("The two passwords don't match.");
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
      setError(err instanceof Error ? err.message : "Could not accept the invitation.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      eyebrow="Invitation"
      title="Join your institution"
      subtitle="Set your name and a password to activate the account you were invited to."
    >
      {done ? (
        <div className="stack gap-4">
          <Alert tone="success">Your account is ready. Sign in to continue.</Alert>
          <div className="row gap-3 wrap">
            <Link className="btn btn-primary" href="/admin">Staff sign in</Link>
            <Link className="btn btn-secondary" href="/student">Student sign in</Link>
          </div>
        </div>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          {!urlToken && (
            <Field label="Invitation code" hint="Paste the code from your invitation link.">
              <Input required value={token} onChange={(e) => setToken(e.target.value)} className="mono" aria-label="Invitation code" />
            </Field>
          )}
          <Field label="Full name">
            <Input required maxLength={255} autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} aria-label="Full name" />
          </Field>
          <Field label="Password" hint="Use at least 8 characters.">
            <Input type="password" minLength={8} required autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="Password" />
          </Field>
          <Field label="Confirm password">
            <Input type="password" minLength={8} required autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-label="Confirm password" />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy} disabled={!token.trim()}>
            Activate account
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
