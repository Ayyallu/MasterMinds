"use client";

import { Fragment, type ReactNode } from "react";
import { AppShell, type NavGroup } from "@/components/AppShell";
import { redirectToLogin } from "@/lib/loginRedirect";
import { SessionProvider } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { Alert, LoadingState, PageHeader } from "@/components/ui";
import { MustChangePassword } from "@/components/MustChangePassword";
import { MfaCard } from "@/components/MfaSetup";
import { hasRole, useSession, type Me } from "@/lib/session";
import { tr, useT } from "@/lib/i18n";

function buildNav(me: Me): NavGroup[] {
  if (me.is_super_admin) {
    return [
      { items: [{ href: "/admin", label: tr("adminLayout.overview"), icon: <Icon.Dashboard size={18} /> }] },
      {
        label: tr("adminLayout.platform"),
        items: [
          { href: "/admin/registrations", label: tr("adminLayout.registrations"), icon: <Icon.Inbox size={18} /> },
          { href: "/admin/institutions", label: tr("adminLayout.institutions"), icon: <Icon.Building size={18} /> },
          { href: "/admin/users", label: tr("adminLayout.users"), icon: <Icon.Users size={18} /> },
          { href: "/admin/ai-budgets", label: tr("adminLayout.aiBudgets"), icon: <Icon.Sparkles size={18} /> },
          { href: "/admin/ai-keys", label: tr("adminLayout.aiKeys"), icon: <Icon.Settings size={18} /> },
          { href: "/admin/ai-usage", label: tr("adminLayout.aiUsage"), icon: <Icon.Chart size={18} /> },
          { href: "/admin/chatbot", label: tr("adminLayout.chatbot"), icon: <Icon.Sparkles size={18} /> },
          { href: "/admin/reports", label: tr("adminLayout.reports"), icon: <Icon.Chart size={18} /> },
          { href: "/admin/suggestions", label: tr("ideas.nav"), icon: <Icon.Inbox size={18} /> },
          { href: "/admin/audit", label: tr("adminLayout.auditLog"), icon: <Icon.Shield size={18} /> },
        ],
      },
      {
        label: tr("adminLayout.globalLibrary"),
        items: [
          { href: "/admin/global", label: tr("adminLayout.reviewGenerate"), icon: <Icon.Globe size={18} /> },
        ],
      },
      { label: tr("adminLayout.account"), items: [{ href: "/admin/settings", label: tr("adminLayout.security"), icon: <Icon.Settings size={18} /> }] },
    ];
  }

  const groups: NavGroup[] = [
    { items: [{ href: "/admin", label: tr("adminLayout.overview"), icon: <Icon.Dashboard size={18} /> }] },
  ];

  const isAdmin = hasRole(me, "institution_admin");
  const isStaff = hasRole(me, "institution_admin", "teacher");

  if (isAdmin) {
    groups.push({
      label: tr("adminLayout.institution"),
      items: [
        { href: "/admin/academic", label: tr("adminLayout.academicStructure"), icon: <Icon.Layers size={18} /> },
        { href: "/admin/people", label: tr("adminLayout.people"), icon: <Icon.Users size={18} /> },
        { href: "/admin/deletion-requests", label: tr("deletionAdmin.title"), icon: <Icon.Inbox size={18} /> },
        { href: "/admin/ai-keys", label: tr("adminLayout.aiKeys"), icon: <Icon.Settings size={18} /> },
        { href: "/admin/ai-usage", label: tr("adminLayout.aiUsage"), icon: <Icon.Chart size={18} /> },
        { href: "/admin/ai-marking", label: tr("aiMarking.title"), icon: <Icon.Sparkles size={18} /> },
        ...(me.chat_available
          ? [{ href: "/admin/chatbot", label: tr("adminLayout.chatbot"), icon: <Icon.Sparkles size={18} /> }]
          : []),
        { href: "/admin/student-marks", label: tr("studentMarks.title"), icon: <Icon.GraduationCap size={18} /> },
        { href: "/admin/sign-in", label: tr("ssoAdmin.title"), icon: <Icon.Shield size={18} /> },
        { href: "/admin/languages", label: tr("adminLayout.languages"), icon: <Icon.Globe size={18} /> },
        { href: "/admin/audit", label: tr("adminLayout.auditLog"), icon: <Icon.Shield size={18} /> },
      ],
    });
  }

  if (isStaff) {
    groups.push({
      label: tr("adminLayout.assessment"),
      items: [
        { href: "/admin/courses", label: tr("adminLayout.courses"), icon: <Icon.Book size={18} /> },
        { href: "/admin/questions", label: tr("adminLayout.questionBank"), icon: <Icon.FileText size={18} /> },
        // US-26. A reviewer has the same page in a group of its own.
        ...(hasRole(me, "central_academic_reviewer")
          ? []
          : [{ href: "/admin/global", label: tr("adminLayout.globalLibrary"), icon: <Icon.Globe size={18} /> }]),
        { href: "/admin/ai", label: tr("adminLayout.aiGeneration"), icon: <Icon.Sparkles size={18} /> },
        { href: "/admin/exams", label: tr("adminLayout.exams"), icon: <Icon.ClipboardCheck size={18} /> },
        { href: "/admin/results", label: tr("adminLayout.resultsReports"), icon: <Icon.Chart size={18} /> },
        { href: "/admin/question-reports", label: tr("questionReports.title"), icon: <Icon.AlertTriangle size={18} /> },
        ...(me.chat_available
          ? [{ href: "/admin/chat-reports", label: tr("adminLayout.chatReports"), icon: <Icon.Inbox size={18} /> }]
          : []),
      ],
    });
  }

  if (hasRole(me, "central_academic_reviewer")) {
    groups.push({
      label: tr("adminLayout.globalLibrary"),
      items: [{ href: "/admin/global", label: tr("adminLayout.reviewGenerate"), icon: <Icon.Globe size={18} /> }],
    });
  }

  groups.push({
    label: tr("adminLayout.account"),
    items: [
      ...(isStaff ? [{ href: "/admin/suggestions", label: tr("ideas.title"), icon: <Icon.Inbox size={18} /> }] : []),
      { href: "/admin/settings", label: tr("adminLayout.security"), icon: <Icon.Settings size={18} /> },
    ],
  });
  return groups;
}

export default function AdminLayout({ children }: { children: ReactNode }) {
  const session = useSession();
  const { me, loading, reload, signOut } = session;
  // Pages read text with tr(); remounting them on a language change redraws it.
  const { lang } = useT();

  if (loading) {
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
        <LoadingState label={tr("adminLayout.loadingYourWorkspace")} />
      </div>
    );
  }

  if (!me) {
    // One sign-in page for everyone (US-47); come back here afterwards.
    redirectToLogin();
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
        <LoadingState label={tr("adminLayout.redirectingToSignIn")} />
      </div>
    );
  }

  if (me.roles.includes("student") && !me.is_super_admin && me.roles.length === 1) {
    // A pure student landed on the staff portal — guide them without removing access.
    if (typeof window !== "undefined") window.location.replace("/student");
    return null;
  }

  if (me.must_change_password) {
    return <MustChangePassword onChanged={() => void reload()} onSignOut={signOut} />;
  }

  if (me.mfa_setup_required) {
    // Super Admins must enrol before anything else is reachable (the API
    // refuses every other request until MFA is on).
    return (
      <SessionProvider value={session}>
        <AppShell me={me} nav={[]} onSignOut={signOut}>
          <PageHeader title={tr("adminLayout.setUpMultiFactorAuthentication")} subtitle={tr("adminLayout.requiredForSuperAdminsBefore")} />
          <div className="stack gap-4" style={{ maxWidth: 640 }}>
            <Alert tone="info">
              {tr("adminLayout.yourAccountCanManageEvery")}
            </Alert>
            <MfaCard enabled={false} onEnabled={() => void reload()} />
          </div>
        </AppShell>
      </SessionProvider>
    );
  }

  return (
    <SessionProvider value={session}>
      <AppShell me={me} nav={buildNav(me)} onSignOut={signOut}>
        <Fragment key={lang}>{children}</Fragment>
      </AppShell>
    </SessionProvider>
  );
}
