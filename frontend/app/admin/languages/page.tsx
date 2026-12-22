"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { LANGUAGES, effectiveLanguage, setLanguage, tr, useT } from "@/lib/i18n";
import { useMe } from "@/components/SessionProvider";
import { type InstitutionProfile, useInstitutionProfile } from "@/components/Institution";
import { Alert, Button, Card, CardHeader, Field, LoadingState, PageHeader, Select, useToast } from "@/components/ui";

/** Owner decision 2026-12-22: the College Admin turns languages on and picks the default. */
export default function LanguagesPage() {
  const me = useMe();
  const { t } = useT();
  const toast = useToast();
  const institutionId = me.active_institution_id;
  const profile = useInstitutionProfile(institutionId);
  const [enabled, setEnabled] = useState<string[]>(["en"]);
  const [def, setDef] = useState("en");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!profile.data) return;
    setEnabled(profile.data.enabled_languages ?? ["en"]);
    setDef(profile.data.default_language ?? "en");
  }, [profile.data]);

  if (!me.roles.includes("institution_admin")) {
    return <Alert tone="error">Only College Admins can change the college&apos;s languages.</Alert>;
  }
  if (profile.loading) return <LoadingState label={t("common.loading")} />;

  function toggle(code: string) {
    setEnabled((cur) => {
      const next = cur.includes(code) ? cur.filter((c) => c !== code) : [...cur, code];
      // Keep the list in catalogue order.
      return LANGUAGES.map((l) => l.code).filter((c) => next.includes(c));
    });
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const saved = await api<InstitutionProfile>(`/institutions/${institutionId}/languages`, {
        method: "PUT",
        body: { enabled_languages: enabled, default_language: def },
      });
      setLanguage(effectiveLanguage(me.language, saved.enabled_languages, saved.default_language));
      toast.push(tr("langSettings.saved"), "success");
      profile.reload?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("langSettings.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={t("langSettings.title")} subtitle={t("langSettings.subtitle")} />
      <Card pad={false} style={{ maxWidth: 560 }}>
        <CardHeader title={t("langSettings.on")} />
        <form className="card-pad stack gap-4" onSubmit={save}>
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }} aria-label={t("langSettings.on")}>
            {LANGUAGES.map((l) => (
              <label key={l.code} className="row gap-2" style={{ alignItems: "center" }}>
                <input
                  type="checkbox"
                  checked={enabled.includes(l.code)}
                  onChange={() => toggle(l.code)}
                  disabled={l.code === def}
                />
                <span lang={l.code}>{l.label}</span>
              </label>
            ))}
          </fieldset>
          <Field label={t("langSettings.default")}>
            <Select value={def} onChange={(e) => setDef(e.target.value)} aria-label={t("langSettings.default")}>
              {LANGUAGES.filter((l) => enabled.includes(l.code)).map((l) => (
                <option key={l.code} value={l.code} lang={l.code}>
                  {l.label}
                </option>
              ))}
            </Select>
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <div>
            <Button type="submit" loading={busy}>
              {t("langSettings.save")}
            </Button>
          </div>
        </form>
      </Card>
    </>
  );
}
