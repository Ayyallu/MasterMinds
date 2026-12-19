"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input } from "@/components/ui";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const [devToken, setDevToken] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ status: string; debug_reset_token?: string }>("/auth/password/reset-request", {
        method: "POST",
        auth: false,
        body: { email: email.trim() },
      });
      setSent(true);
      // Only a local development server returns this.
      setDevToken(res.debug_reset_token ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the request.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      eyebrow="Account help"
      title="Forgot your password?"
      subtitle="Enter the email address you sign in with."
      footer={
        <>
          Remembered it? <Link href="/login">Back to sign in</Link>
        </>
      }
    >
      {sent ? (
        <div className="stack gap-4">
          <Alert tone="success">
            If an account exists for that email, a reset link is on its way. It works once and expires in
            30 minutes — check your spam folder too. If nothing arrives, ask your institution admin to send
            you a password reset link.
          </Alert>
          {devToken && (
            <Link className="btn btn-secondary btn-block" href={`/reset-password?token=${encodeURIComponent(devToken)}`}>
              Open reset link (local development)
            </Link>
          )}
        </div>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          <Field label="Email">
            <Input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email" />
          </Field>
          <Alert tone="info">
            Students who sign in with a register number: ask your institution admin for a password reset link.
          </Alert>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy}>
            Send reset link
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
