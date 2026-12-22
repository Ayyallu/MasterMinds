"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input } from "@/components/ui";
import { tr } from "@/lib/i18n";

export default function StudentRegistrationPage() {
  const [institutionCode, setInstitutionCode] = useState("");
  const [registerNumber, setRegisterNumber] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/students/self-register", {
        method: "POST",
        auth: false,
        body: {
          institution_code: institutionCode.trim(),
          register_number: registerNumber.trim(),
          full_name: fullName.trim(),
          password,
          ...(email.trim() ? { email: email.trim() } : {}),
        },
      });
      setSubmitted(true);
      setPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("studentRegister.registrationFailed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      eyebrow={tr("studentRegister.studentRegistration")}
      title={tr("studentRegister.createYourStudentAccount")}
      subtitle={tr("studentRegister.useTheInstitutionCodeAnd")}
      footer={
        <>
          {tr("studentRegister.alreadyRegistered")}{" "}<Link href="/login">{tr("studentRegister.signIn")}</Link>
        </>
      }
    >
      {submitted ? (
        <div className="stack gap-4">
          <Alert tone="success">
            <strong>{tr("studentRegister.registrationReceived")}</strong>{" "}{tr("studentRegister.yourAccountIsPendingApproval")}
          </Alert>
          <Link href="/login" className="btn btn-primary btn-block">
            {tr("studentRegister.goToStudentSignIn")}
          </Link>
        </div>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          <Field label={tr("studentRegister.institutionCode")}>
            <Input required value={institutionCode} onChange={(e) => setInstitutionCode(e.target.value)} autoComplete="organization" aria-label={tr("studentRegister.institutionCode")} />
          </Field>
          <Field label={tr("studentRegister.registerNumber")}>
            <Input required value={registerNumber} onChange={(e) => setRegisterNumber(e.target.value)} autoComplete="username" aria-label={tr("studentRegister.registerNumber")} />
          </Field>
          <Field label={tr("studentRegister.fullName")}>
            <Input required maxLength={255} value={fullName} onChange={(e) => setFullName(e.target.value)} autoComplete="name" aria-label={tr("studentRegister.fullName")} />
          </Field>
          <Field label={tr("studentRegister.emailOptional")}>
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" aria-label={tr("studentRegister.email")} />
          </Field>
          <Field label={tr("studentRegister.password")} hint={tr("studentRegister.useAtLeast8Characters")}>
            <Input type="password" minLength={8} required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" aria-label={tr("studentRegister.password")} />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy}>
            {tr("studentRegister.submitForApproval")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
