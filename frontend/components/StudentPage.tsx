"use client";

/* The frame of a student's page: who is signed in, the college that is open,
   and the way back to the dashboard. */
import Link from "next/link";
import { type ReactNode, useEffect, useState } from "react";
import { api, getToken, isAuthFailure } from "@/lib/api";
import { redirectToLogin } from "@/lib/loginRedirect";
import { type Me, rolesIn, scopeMe } from "@/lib/session";
import { useT } from "@/lib/i18n";
import { CollegeSwitcher } from "@/components/CollegeSwitcher";
import { Icon } from "@/components/icons";
import { LanguagePicker } from "@/components/LanguagePicker";
import { StudentShell } from "@/components/StudentShell";
import { Alert, LoadingState } from "@/components/ui";

export function StudentPage({
  title,
  subtitle,
  back = "/student",
  backLabel,
  children,
}: {
  title: string;
  subtitle?: string;
  back?: string;
  backLabel?: string;
  children: (institutionId: number, userId: number) => ReactNode;
}) {
  const { t } = useT();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const label = backLabel ?? t("common.dashboard");

  useEffect(() => {
    if (!getToken()) return redirectToLogin();
    api<Me>("/auth/me")
      .then((raw) => {
        const user = scopeMe(raw, (m, id) => rolesIn(m, id).includes("student"));
        // The dashboard explains itself to staff and asks for a new password.
        if (!user.roles.includes("student") || raw.must_change_password) window.location.replace("/student");
        else setMe(user);
      })
      .catch((err) => (isAuthFailure(err) ? redirectToLogin() : setError(err instanceof Error ? err.message : String(err))));
  }, []);

  return (
    <StudentShell
      institutionId={me?.active_institution_id}
      maxWidth={820}
      switcher={me && <CollegeSwitcher me={me} />}
      language={me && <LanguagePicker userLanguage={me.language} institutionId={me.active_institution_id} />}
      right={
        <Link href={back} className="btn btn-secondary btn-sm" aria-label={label}>
          <Icon.ChevronLeft size={16} /> <span className="btn-label">{label}</span>
        </Link>
      }
    >
      <div className="page-header">
        <div>
          <h1 className="page-title">{title}</h1>
          {subtitle && <p className="page-subtitle">{subtitle}</p>}
        </div>
      </div>
      {error !== null ? (
        <Alert tone="error">{error}</Alert>
      ) : me?.active_institution_id === undefined ? (
        <LoadingState label={t("common.loading")} />
      ) : (
        children(me.active_institution_id, me.id)
      )}
    </StudentShell>
  );
}

/** Topics are stored in lower case. */
export const topicName = (topic: string) => topic.charAt(0).toLocaleUpperCase() + topic.slice(1);
