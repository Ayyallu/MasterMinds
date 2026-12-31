"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, api } from "@/lib/api";
import { AuthLayout } from "@/components/AuthLayout";
import { certificateDate } from "@/lib/certificateDate";
import { tr, useT } from "@/lib/i18n";
import { Alert, Button, Field, Input } from "@/components/ui";

type Found = { valid: false } | { valid: true; name: string; skill: string; college: string; issued_on: string };

/** US-131: public. An employer scans the code of a certificate or types its number. */
export default function CheckCertificatePage() {
  const { lang } = useT();
  const [number, setNumber] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const check = useCallback(async (value: string) => {
    setBusy(true);
    setFound(null);
    setError(null);
    try {
      setFound(await api<Found>(`/public/certificates/${encodeURIComponent(value)}`));
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) setError(tr("certificateCheck.unknown"));
      else setError(err instanceof Error ? err.message : tr("certificateCheck.failed"));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    const given = new URLSearchParams(window.location.search).get("number")?.trim().slice(0, 40);
    if (!given) return;
    setNumber(given);
    void check(given);
  }, [check]);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (number.trim()) void check(number.trim());
  }

  return (
    <AuthLayout eyebrow={tr("certificateCheck.eyebrow")} title={tr("certificateCheck.title")} subtitle={tr("certificateCheck.subtitle")}>
      <div className="stack gap-6">
        <form className="stack gap-4" onSubmit={submit}>
          <Field label={tr("certificate.number")} htmlFor="certificate-number">
            <Input
              id="certificate-number"
              className="mono"
              dir="ltr"
              required
              maxLength={40}
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              placeholder="XXXX-XXXX-XXXX-XXXX"
              value={number}
              onChange={(e) => {
                setNumber(e.target.value);
                // An old answer must never stand under another number.
                setFound(null);
                setError(null);
              }}
            />
          </Field>
          <Button type="submit" block loading={busy}>{tr("certificateCheck.check")}</Button>
        </form>
        <div aria-live="polite">
          {error && <Alert tone="error">{error}</Alert>}
          {found && !found.valid && (
            <Alert tone="error">
              <strong>{tr("certificate.notValid")}</strong>
              <br />
              {tr("certificateCheck.notValidBody")}
            </Alert>
          )}
          {found?.valid && (
            <div className="stack gap-4">
              <Alert tone="success"><strong>{tr("certificateCheck.valid")}</strong></Alert>
              <dl className="stack gap-3" style={{ margin: 0 }}>
                {[
                  [tr("certificateCheck.name"), found.name],
                  [tr("certificateCheck.skill"), found.skill],
                  [tr("certificateCheck.college"), found.college],
                  [tr("certificateCheck.date"), certificateDate(found.issued_on, lang)],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt className="muted text-sm">{label}</dt>
                    <dd className="strong break-any" style={{ margin: 0 }}><bdi>{value}</bdi></dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </div>
      </div>
    </AuthLayout>
  );
}
