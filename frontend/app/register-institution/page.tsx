"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input } from "@/components/ui";
import { tr } from "@/lib/i18n";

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
      setError(err instanceof Error ? err.message : tr("registerInstitution.couldNotSubmitTheRegistration"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      eyebrow={tr("registerInstitution.institutionRegistration")}
      title={tr("registerInstitution.registerYourCollegeOrUniversity")}
      subtitle={tr("registerInstitution.yourRequestIsReviewedBy")}
      footer={
        <>
          {tr("registerInstitution.alreadyRegistered")}{" "}<Link href="/admin">{tr("registerInstitution.staffSignIn")}</Link>
        </>
      }
    >
      {submitted ? (
        <Alert tone="success">
          <strong>{tr("registerInstitution.requestReceived")}</strong>{" "}{tr("registerInstitution.weWillReviewItAnd", { contactEmail: contactEmail.trim() })}
        </Alert>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          <Field label={tr("registerInstitution.institutionName")}>
            <Input required maxLength={255} value={institutionName} onChange={(e) => setInstitutionName(e.target.value)} autoComplete="organization" aria-label={tr("registerInstitution.institutionName")} />
          </Field>
          <Field label={tr("registerInstitution.preferredInstitutionCode")} hint={tr("registerInstitution.shortCodeStudentsTypeWhen")}>
            <Input required minLength={2} maxLength={64} value={code} onChange={(e) => setCode(e.target.value)} className="mono" aria-label={tr("registerInstitution.institutionCode")} />
          </Field>
          <Field label={tr("registerInstitution.contactPerson")}>
            <Input required maxLength={255} value={contactName} onChange={(e) => setContactName(e.target.value)} autoComplete="name" aria-label={tr("registerInstitution.contactPerson")} />
          </Field>
          <Field label={tr("registerInstitution.contactEmail")}>
            <Input type="email" required value={contactEmail} onChange={(e) => setContactEmail(e.target.value)} autoComplete="email" aria-label={tr("registerInstitution.contactEmail")} />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy}>
            {tr("registerInstitution.submitForReview")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
