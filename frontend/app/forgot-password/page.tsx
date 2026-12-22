"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input } from "@/components/ui";
import { tr } from "@/lib/i18n";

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
      setError(err instanceof Error ? err.message : tr("forgotPassword.couldNotSendTheRequest"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      eyebrow={tr("forgotPassword.accountHelp")}
      title={tr("forgotPassword.forgotYourPassword")}
      subtitle={tr("forgotPassword.enterTheEmailAddressYou")}
      footer={
        <>
          {tr("forgotPassword.rememberedIt")}{" "}<Link href="/login">{tr("forgotPassword.backToSignIn")}</Link>
        </>
      }
    >
      {sent ? (
        <div className="stack gap-4">
          <Alert tone="success">
            {tr("forgotPassword.ifAnAccountExistsFor")}
          </Alert>
          {devToken && (
            <Link className="btn btn-secondary btn-block" href={`/reset-password?token=${encodeURIComponent(devToken)}`}>
              {tr("forgotPassword.openResetLinkLocalDevelopment")}
            </Link>
          )}
        </div>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          <Field label={tr("forgotPassword.email")}>
            <Input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} aria-label={tr("forgotPassword.email")} />
          </Field>
          <Alert tone="info">
            {tr("forgotPassword.studentsWhoSignInWith")}
          </Alert>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy}>
            {tr("forgotPassword.sendResetLink")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
