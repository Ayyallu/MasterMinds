"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input } from "@/components/ui";

export default function RegisterInstitutionPage() {
  const [institutionName, setInstitutionName] = useState("");
  const [code, setCode] = useState("");
  const [contactName, setContactName] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/registrations", {
        method: "POST",
        auth: false,
        body: {
          institution_name: institutionName.trim(),
          requested_code: code.trim().toUpperCase(),
          contact_name: contactName.trim(),
          contact_email: contactEmail.trim(),
        },
      });
      setSubmitted(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit the registration.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      eyebrow="Institution registration"
      title="Register your college or university"
      subtitle="Your request is reviewed by the platform team. Once approved, the contact receives an admin account."
      footer={
        <>
          Already registered? <Link href="/admin">Staff sign in</Link>
        </>
      }
    >
      {submitted ? (
        <Alert tone="success">
          <strong>Request received.</strong> We will review it and get in touch with {contactEmail.trim()}.
        </Alert>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          <Field label="Institution name">
            <Input required maxLength={255} value={institutionName} onChange={(e) => setInstitutionName(e.target.value)} autoComplete="organization" aria-label="Institution name" />
          </Field>
          <Field label="Preferred institution code" hint="Short code students type when signing in, e.g. SUNRISE.">
            <Input required minLength={2} maxLength={64} value={code} onChange={(e) => setCode(e.target.value)} className="mono" aria-label="Institution code" />
          </Field>
          <Field label="Contact person">
            <Input required maxLength={255} value={contactName} onChange={(e) => setContactName(e.target.value)} autoComplete="name" aria-label="Contact person" />
          </Field>
          <Field label="Contact email">
            <Input type="email" required value={contactEmail} onChange={(e) => setContactEmail(e.target.value)} autoComplete="email" aria-label="Contact email" />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy}>
            Submit for review
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
