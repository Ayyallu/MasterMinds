"use client";

import Link from "next/link";
import { Fragment, type ReactNode } from "react";
import { Icon } from "./icons";
import { Button } from "./ui";
import { initials } from "@/lib/session";
import { InstitutionChip } from "./Institution";
import { ThemeToggle } from "./ThemeToggle";
import { useT } from "@/lib/i18n";

/** Top-bar shell for the student portal (no sidebar — fewer, focused screens). */
export function StudentShell({
  userName,
  institutionId,
  right,
  onSignOut,
  children,
  maxWidth = 1080,
  switcher,
  language,
}: {
  /** Language picker for the student's college (shown when 2+ languages are on). */
  language?: ReactNode;
  /** US-49: college switcher for students in more than one college. */
  switcher?: ReactNode;
  userName?: string;
  /** When set, the member's institution logo + name are shown in the header. */
  institutionId?: number;
  right?: ReactNode;
  onSignOut?: () => void;
  children: ReactNode;
  maxWidth?: number;
}) {
  const { t, lang } = useT();
  return (
    <div style={{ minHeight: "100vh" }}>
      <header className="topbar" style={{ position: "sticky", top: 0 }}>
        <Link href="/student" className="brand" style={{ fontSize: "var(--text-md)" }}>
          <span className="sidebar-logo">
            <Icon.GraduationCap size={18} />
          </span>
          <span className="brand-text">MasterMinds</span>
        </Link>
        {institutionId !== undefined && (
          <div className="student-inst">
            <InstitutionChip institutionId={institutionId} variant="light" />
          </div>
        )}
        <div className="row gap-3">
          {switcher}
          {language}
          <ThemeToggle />
          {right}
          {userName && (
            <span className="row gap-2 student-user">
              <span className="avatar" style={{ width: 32, height: 32, fontSize: "var(--text-xs)", background: "var(--grad-brand)", color: "#fff" }}>
                {initials(userName)}
              </span>
              <span className="text-sm strong" style={{ whiteSpace: "nowrap" }}>
                {userName}
              </span>
            </span>
          )}
          {onSignOut && (
            <Button variant="secondary" size="sm" icon={<Icon.Logout size={16} />} onClick={onSignOut} aria-label={t("common.signOut")}>
              <span className="btn-label">{t("common.signOut")}</span>
            </Button>
          )}
        </div>
      </header>
      <main className="content" style={{ maxWidth }}>
        <Fragment key={lang}>{children}</Fragment>
      </main>
    </div>
  );
}
