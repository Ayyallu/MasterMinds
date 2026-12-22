"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { LANGUAGES, effectiveLanguage, setLanguage, useT } from "@/lib/i18n";
import { useInstitutionProfile } from "./Institution";

/**
 * Applies the user's language for the active college and, when the college
 * has two or more languages on, lets them switch (saved to their account).
 */
export function LanguagePicker({
  userLanguage,
  institutionId,
}: {
  userLanguage: string | null | undefined;
  institutionId: number | undefined;
}) {
  const { t, lang } = useT();
  const { data: profile } = useInstitutionProfile(institutionId);
  const enabled = profile?.enabled_languages ?? ["en"];
  const collegeDefault = profile?.default_language ?? "en";
  const [choice, setChoice] = useState<string | null | undefined>(userLanguage);

  useEffect(() => setChoice(userLanguage), [userLanguage]);

  useEffect(() => {
    // Without a college (e.g. the Super Admin) the user's own choice applies.
    if (institutionId === undefined) {
      setLanguage(choice ?? "en");
      return;
    }
    if (!profile) return;
    setLanguage(effectiveLanguage(choice, enabled, collegeDefault));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [choice, profile, institutionId]);

  const options = LANGUAGES.filter((l) => enabled.includes(l.code));
  if (institutionId === undefined || options.length < 2) return null;

  return (
    <select
      className="select theme-select"
      aria-label={t("language.label")}
      value={lang}
      onChange={(e) => {
        const next = e.target.value;
        setChoice(next);
        setLanguage(next);
        void api("/auth/me/language", { method: "PUT", body: { language: next } }).catch(() => undefined);
      }}
    >
      {options.map((l) => (
        <option key={l.code} value={l.code} lang={l.code}>
          {l.label}
        </option>
      ))}
    </select>
  );
}
