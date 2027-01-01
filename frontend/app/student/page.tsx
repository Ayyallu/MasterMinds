"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, clearTokens, getToken, isAuthFailure, signOutSession } from "@/lib/api";
import { redirectToLogin, signOutToLogin } from "@/lib/loginRedirect";
import { AuthLayout } from "@/components/AuthLayout";
import { PasswordForm } from "@/components/ChangePassword";
import { MustChangePassword } from "@/components/MustChangePassword";
import { CollegeSwitcher } from "@/components/CollegeSwitcher";
import { StudentShell } from "@/components/StudentShell";
import { type Me, rolesIn, scopeMe } from "@/lib/session";
import { InstitutionProfileCard, useInstitutionProfile } from "@/components/Institution";
import { Icon } from "@/components/icons";
import { demoDone } from "@/lib/demo";
import { type CalendarExam, wasMoved } from "@/lib/examCalendar";
import { LanguagePicker } from "@/components/LanguagePicker";
import { tr, useT } from "@/lib/i18n";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  LoadingState,
  StatusBadge,
  useAsync,
  useToast,
} from "@/components/ui";

type Attempt = {
  id: number;
  attempt_no: number;
  status: string;
  started_at: string;
  submitted_at: string | null;
  awarded_marks?: number | null;
  total_marks?: number | null;
};
type StudentExam = {
  id: number;
  institution_id: number;
  institution_name: string;
  title: string;
  course_code?: string | null;
  course_name?: string | null;
  offering_name?: string | null;
  exam_type?: string | null;
  /** US-130: only for a skill test. */
  skill_name?: string | null;
  pass_percent?: number | null;
  status: string;
  start_at: string | null;
  end_at: string | null;
  duration_minutes: number;
  attempt_limit: number;
  results_published: boolean;
  /** US-106: a practice test (unmarked, take it again, answers shown after submit). */
  practice?: boolean;
  /** US-113: AI may suggest marks for the written answers of this exam. */
  ai_marking?: boolean;
  can_start: boolean;
  /** The exam is open, but new attempts are no longer let in (US-03). */
  entry_closed?: boolean;
  attempts: Attempt[];
};

export default function StudentHome() {
  const { t, lang } = useT();
  const toast = useToast();
  const [me, setMe] = useState<Me | null>(null);
  const [exams, setExams] = useState<StudentExam[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState<number | null>(null);
  const [staffSession, setStaffSession] = useState(false);
  const [mustChange, setMustChange] = useState(false);

  const loadDashboard = useCallback(async () => {
    if (!getToken()) {
      setMe(null);
      setExams([]);
      setLoading(false);
      return;
    }
    try {
      const raw = await api<Me>("/auth/me");
      // US-49: work in a college where this person is a student (the last one
      // used when it is one of those).
      const user = scopeMe(raw, (m, id) => rolesIn(m, id).includes("student"));
      if (!user.roles.includes("student")) {
        // Staff who open the student portal keep their session; they just can't use this page.
        setMe(null);
        setExams([]);
        setStaffSession(true);
        setError(null);
        return;
      }
      setMustChange(!!raw.must_change_password);
      if (raw.must_change_password) return;
      const data = await api<StudentExam[]>("/student/exams");
      setStaffSession(false);
      setMe(user);
      setExams(data.filter((e) => e.institution_id === user.active_institution_id));
      setError(null);
    } catch (err) {
      const message = err instanceof Error ? err.message : tr("student.loadFailed");
      if (isAuthFailure(err)) {
        clearTokens();
        setMe(null);
        setExams([]);
      }
      setError(message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  function signOut() {
    void signOutToLogin(signOutSession);
  }

  async function startExam(exam: StudentExam) {
    setStarting(exam.id);
    setError(null);
    try {
      const attempt = await api<{ id: number }>(`/exams/${exam.id}/attempts/start`, { method: "POST" });
      window.location.href = `/student/attempts/${attempt.id}`;
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("student.startFailed"), "error");
      setStarting(null);
    }
  }

  if (loading) {
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
        <LoadingState label={t("student.loadingPortal")} />
      </div>
    );
  }

  if (mustChange) {
    return <MustChangePassword onChanged={() => void loadDashboard()} onSignOut={signOut} />;
  }

  if (!me && staffSession) {
    return (
      <AuthLayout
        eyebrow={t("student.staffEyebrow")}
        title={t("student.staffTitle")}
        subtitle={t("student.staffSubtitle")}
      >
        <div className="stack gap-4">
          <Link className="btn btn-primary btn-lg btn-block" href="/admin">
            {t("student.goAdmin")}
          </Link>
          <Button
            variant="ghost"
            block
            onClick={() => {
              void signOutSession();
              setStaffSession(false);
            }}
          >
            {t("student.signOutAsStudent")}
          </Button>
        </div>
      </AuthLayout>
    );
  }

  if (!me) {
    // One sign-in page for everyone (US-47); come back here afterwards.
    redirectToLogin();
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
        <LoadingState label={t("student.redirecting")} />
      </div>
    );
  }

  // US-106: practice tests have their own section; everything else is a marked exam.
  const practiceTests = exams.filter((e) => e.practice);
  const marked = exams.filter((e) => !e.practice);
  const upcoming = marked.filter((e) => e.can_start || e.attempts.some((a) => a.status === "in_progress"));
  // US-52: live/upcoming grouped by course; released results with the score.
  const open = marked.filter(
    (e) => e.status === "live" || e.status === "scheduled" || e.attempts.some((a) => a.status === "in_progress"),
  );
  const groups = new Map<string, StudentExam[]>();
  for (const e of open) groups.set(courseLabel(e), [...(groups.get(courseLabel(e)) ?? []), e]);
  const byCourse = Array.from(groups.entries()).sort(([a], [b]) => a.localeCompare(b));
  const results = marked
    .filter((e) => e.results_published)
    .flatMap((exam) => exam.attempts.filter((a) => a.status !== "in_progress").map((attempt) => ({ exam, attempt })));
  const waiting = marked.filter(
    (e) => !e.results_published && !open.includes(e) && e.attempts.some((a) => a.status !== "in_progress"),
  );

  // US-127: offered at the top until the first real exam or a finished demo.
  const examRunning = exams.some((e) => e.attempts.some((a) => a.status === "in_progress"));
  const firstDone = demoDone(me.id) || marked.some((e) => e.attempts.some((a) => a.status !== "in_progress"));
  const movedExams = exams.filter((e) => wasMoved(e as CalendarExam, me.id));

  return (
    <StudentShell
      userName={me.full_name}
      institutionId={me.active_institution_id}
      onSignOut={signOut}
      switcher={<CollegeSwitcher me={me} />}
      language={<LanguagePicker userLanguage={me.language} institutionId={me.active_institution_id} />}
    >
      <div className="page-header">
        <div>
          <h1 className="page-title">{t("student.homeTitle")}</h1>
          <p className="page-subtitle">{t("student.subtitle")}</p>
        </div>
        {upcoming.length > 0 && <Badge tone="success" dot>{t("student.availableNow", { n: upcoming.length })}</Badge>}
      </div>

      {error && <Alert tone="error">{error}</Alert>}

      <div className="dash-grid">
        <div className="stack gap-6">
          {!examRunning && !firstDone && <DemoOffer />}
          {movedExams.length > 0 && (
            <Alert tone="warning">
              {t("calendar.movedList", { n: movedExams.length })} <Link href="/student/calendar">{t("calendar.title")}</Link>
            </Alert>
          )}
          <section className="stack gap-3" aria-labelledby="upcoming-h">
            <div className="row between wrap gap-2">
              <h2 id="upcoming-h" className="dash-h">{t("student.upcomingTitle")}</h2>
              <Link href="/student/calendar" className="btn btn-secondary btn-sm">
                <Icon.Calendar size={16} /> {t("calendar.title")}
              </Link>
            </div>
            {byCourse.length > 0 && (
              <p className="muted text-sm row gap-2" style={{ margin: 0 }} data-testid="integrity-notice">
                <Icon.Info size={14} /> {t("student.integrityNotice")}
              </p>
            )}
            {byCourse.length === 0 ? (
              <Card>
                <EmptyState icon={<Icon.Calendar size={24} />} title={t("student.noUpcoming")}>
                  {t("student.noUpcomingBody")}
                </EmptyState>
              </Card>
            ) : (
              byCourse.map(([course, list]) => (
                <Card key={course} pad={false} className="dash-course">
                  <CardHeader title={course || t("student.otherExams")} />
                  <ul className="dash-list">
                    {list.map((exam) => {
                      const active = exam.attempts.find((a) => a.status === "in_progress");
                      const submitted = !active && exam.attempts.length > 0;
                      return (
                        <li key={exam.id} className="dash-row">
                          <div className="stack" style={{ minWidth: 0 }}>
                            <span className="strong">{exam.title}</span>
                            <span className="muted text-sm row gap-2 wrap">
                              <StatusBadge status={exam.status} />
                              {exam.exam_type && <span>{exam.exam_type}</span>}
                              {exam.pass_percent != null && <span>{t("certificate.needed", { percent: exam.pass_percent })}</span>}
                              <span className="row gap-1"><Icon.Clock size={14} /> {t("common.minutes", { n: exam.duration_minutes })}</span>
                              <ExamTime exam={exam} lang={lang} />
                            </span>
                            {exam.ai_marking && (
                              <span className="muted text-sm row gap-2">
                                <Icon.Info size={14} /> {t("student.aiMarkingNotice")}
                              </span>
                            )}
                          </div>
                          {active ? (
                            <Link href={`/student/attempts/${active.id}`} className="btn btn-primary btn-sm">
                              {t("student.resume")} <Icon.ArrowRight size={14} />
                            </Link>
                          ) : exam.can_start ? (
                            <Button size="sm" loading={starting === exam.id} onClick={() => startExam(exam)} aria-label={t("student.startExam", { title: exam.title })}>
                              {t("student.start")}
                            </Button>
                          ) : submitted ? (
                            <Badge tone="success">{t("student.submitted")}</Badge>
                          ) : (
                            <span className="muted text-sm">{t(exam.entry_closed ? "student.entryClosed" : "student.notOpen")}</span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </Card>
              ))
            )}
          </section>

          {practiceTests.length > 0 && (
            <section className="stack gap-3" aria-labelledby="practice-h" data-testid="practice-section">
              <h2 id="practice-h" className="dash-h">{t("student.practiceTitle")}</h2>
              <p className="muted text-sm" style={{ margin: 0 }}>{t("student.practiceNote")}</p>
              <Card pad={false}>
                <ul className="dash-list">
                  {practiceTests.map((exam) => {
                    const active = exam.attempts.find((a) => a.status === "in_progress");
                    const done = exam.attempts.filter((a) => a.status !== "in_progress");
                    const last = done[done.length - 1];
                    const practiceLabel = done.length > 0 ? t("student.practiceAgain") : t("student.startPractice");
                    return (
                      <li key={exam.id} className="dash-row">
                        <div className="stack" style={{ minWidth: 0 }}>
                          <span className="strong">{exam.title}</span>
                          <span className="muted text-sm row gap-2 wrap">
                            <span>{courseLabel(exam) || t("student.otherExams")}</span>
                            {done.length > 0 && <span>{t("student.practiceTries", { n: done.length })}</span>}
                          </span>
                        </div>
                        <div className="row gap-3">
                          {last?.awarded_marks != null && (
                            <Badge tone="accent">
                              {last.awarded_marks}/{last.total_marks}
                            </Badge>
                          )}
                          {last && (
                            <Link href={`/student/results/${last.id}`} aria-label={t("student.viewResultOf", { title: exam.title })}>{t("common.view")}</Link>
                          )}
                          {active ? (
                            <Link href={`/student/attempts/${active.id}`} className="btn btn-primary btn-sm">
                              {t("student.resume")} <Icon.ArrowRight size={14} />
                            </Link>
                          ) : exam.can_start ? (
                            <Button size="sm" loading={starting === exam.id} onClick={() => startExam(exam)} aria-label={`${practiceLabel}, ${exam.title}`}>
                              {practiceLabel}
                            </Button>
                          ) : (
                            !last && <span className="muted text-sm">{t(exam.entry_closed ? "student.entryClosed" : "student.notOpen")}</span>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </Card>
            </section>
          )}

          <section className="stack gap-3" aria-labelledby="results-h">
            <h2 id="results-h" className="dash-h">{t("student.resultsTitle")}</h2>
            {results.length === 0 && waiting.length === 0 ? (
              <Card>
                <p className="muted" style={{ margin: 0 }}>{t("student.noResults")}</p>
              </Card>
            ) : results.length > 0 && (
              <Card pad={false}>
                <ul className="dash-list">
                  {results.map(({ exam, attempt }) => (
                    <li key={attempt.id} className="dash-row">
                      <div className="stack" style={{ minWidth: 0 }}>
                        <span className="strong">{exam.title}</span>
                        <span className="muted text-sm">
                          {courseLabel(exam) || t("student.otherExams")}
                          {exam.attempt_limit > 1 ? ` · ${t("student.attemptN", { n: attempt.attempt_no })}` : ""}
                        </span>
                      </div>
                      <div className="row gap-3">
                        {attempt.awarded_marks != null && (
                          <Badge tone="accent">
                            {attempt.awarded_marks}/{attempt.total_marks}
                          </Badge>
                        )}
                        <Link href={`/student/results/${attempt.id}`} aria-label={t("student.viewResultOf", { title: exam.title })}>{t("common.view")}</Link>
                      </div>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
            {waiting.length > 0 && (
              <Card pad={false}>
                <ul className="dash-list">
                  {waiting.map((e) => (
                    <li key={e.id} className="dash-row">
                      <div className="stack" style={{ minWidth: 0 }}>
                        <span className="strong">{e.title}</span>
                        <span className="muted text-sm">{t("student.waitingResults")}</span>
                      </div>
                      <Badge tone="success">{t("student.submitted")}</Badge>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </section>
        </div>

        <aside className="stack gap-6">
          <StudyCard />
          {me.internal_marks && <MarksCard />}
          {me.chat_available && <ChatCard institutionId={me.active_institution_id} />}
          <StudentProfileCard institutionId={me.active_institution_id} offerDemo={!examRunning} />
          <AccountCard />
          <StudentInstitutionCard institutionId={me.active_institution_id} />
        </aside>
      </div>
    </StudentShell>
  );
}

/** A live exam says until when it is open, a coming one when it opens. */
function ExamTime({ exam, lang }: { exam: StudentExam; lang: string }) {
  const { t } = useT();
  const live = exam.status === "live" && exam.end_at;
  const at = live ? exam.end_at : exam.start_at;
  if (!at) return null;
  const when = new Date(at).toLocaleString(lang, { dateStyle: "medium", timeStyle: "short" });
  return <span>{t(live ? "student.openUntil" : "student.opens", { when })}</span>;
}

/** Rarely needed, so the password form stays closed until it is wanted. */
function AccountCard() {
  const { t } = useT();
  return (
    <Card pad={false}>
      <CardHeader title={t("student.account")} />
      <details>
        <summary className="link-row">
          <Icon.Shield size={16} /> {t("password.title")} <Icon.ArrowRight size={14} />
        </summary>
        <PasswordForm />
      </details>
      <Link href="/delete-account" className="link-row">
        <Icon.Trash size={16} /> {t("deletion.title")} <Icon.ArrowRight size={14} />
      </Link>
    </Card>
  );
}

function courseLabel(e: StudentExam): string {
  if (e.course_code) return `${e.course_code} ${e.course_name ?? ""}`.trim();
  return e.offering_name ?? "";
}

type StudentProfile = {
  full_name: string;
  email: string | null;
  roll_number: string | null;
  college_name: string | null;
  programme_code: string | null;
  programme_name: string | null;
  batch: string | null;
  section: string | null;
  current_semester: number | null;
};

function StudentProfileCard({ institutionId, offerDemo }: { institutionId: number | undefined; offerDemo: boolean }) {
  const { t } = useT();
  const state = useAsync<StudentProfile | null>(
    () => (institutionId ? api<StudentProfile>(`/student/profile?institution_id=${institutionId}`) : Promise.resolve(null)),
    [institutionId],
  );
  const p = state.data;
  const rows: [string, string | number | null | undefined][] = p
    ? [
        [t("student.rollNumber"), p.roll_number],
        [t("student.programme"), p.programme_code ? `${p.programme_code} ${p.programme_name ?? ""}`.trim() : null],
        [t("student.batch"), p.batch],
        [t("student.section"), p.section],
        [t("student.semester"), p.current_semester],
        [t("student.email"), p.email],
      ]
    : [];
  return (
    <Card pad={false}>
      <CardHeader title={t("student.profile")} />
      <div className="card-pad stack gap-2">
        {state.loading && <span className="muted text-sm">{t("common.loading")}</span>}
        {state.error && <Alert tone="error">{state.error}</Alert>}
        {p && (
          <>
            <span className="strong">{p.full_name}</span>
            <dl className="profile-dl">
              {rows
                .filter(([, v]) => v !== null && v !== undefined && v !== "")
                .map(([k, v]) => (
                  <div key={k} className="profile-row">
                    <dt className="muted text-sm">{k}</dt>
                    <dd className="text-sm">{v}</dd>
                  </div>
                ))}
            </dl>
          </>
        )}
        {offerDemo && <Link href="/student/try" className="text-sm">{t("demo.title")}</Link>}
      </div>
    </Card>
  );
}

/** US-127: the real exam screen with easy questions. */
function DemoOffer() {
  const { t } = useT();
  return (
    <Card className="stack gap-3" data-testid="demo-offer">
      <h2 className="card-title" style={{ margin: 0 }}>{t("demo.title")}</h2>
      <span className="muted text-sm">{t("demo.card")}</span>
      <div>
        <Link href="/student/try" className="btn btn-primary btn-sm">
          {t("demo.title")} <Icon.ArrowRight size={14} />
        </Link>
      </div>
    </Card>
  );
}

/** US-123 to US-126. */
function StudyCard() {
  const { t } = useT();
  return (
    <Card pad={false}>
      <CardHeader title={t("study.title")} />
      {([
        ["/student/progress", "Chart", "study.progress"],
        ["/student/practice", "Pencil", "study.practice"],
        ["/student/material", "Book", "material.title"],
        ["/student/certificates", "GraduationCap", "certificate.title"],
      ] as const).map(([href, icon, label]) => {
        const Glyph = Icon[icon];
        return (
          <Link key={href} href={href} className="link-row">
            <Glyph size={16} /> {t(label)} <Icon.ArrowRight size={14} />
          </Link>
        );
      })}
    </Card>
  );
}

/** US-122. Only a link: the marks are loaded when the page is opened. */
function MarksCard() {
  const { t } = useT();
  return (
    <Card pad={false}>
      <CardHeader title={t("myMarks.title")} />
      <div className="card-pad stack gap-3">
        <span className="muted text-sm">{t("myMarks.card")}</span>
        <Link href="/student/marks" className="btn btn-secondary btn-sm">
          <Icon.Chart size={16} /> {t("myMarks.open")}
        </Link>
      </div>
    </Card>
  );
}

/** US-60: shown only when the student's college has the chatbot on. */
function ChatCard({ institutionId }: { institutionId: number | undefined }) {
  const { t } = useT();
  const { data } = useAsync<{ enabled: boolean } | null>(
    () => (institutionId ? api<{ enabled: boolean }>(`/student/chat?institution_id=${institutionId}`) : Promise.resolve(null)),
    [institutionId],
  );
  if (!data?.enabled) return null;
  return (
    <Card pad={false}>
      <CardHeader title={t("chat.title")} />
      <div className="card-pad stack gap-3">
        <span className="muted text-sm">{t("chat.card")}</span>
        <Link href="/student/chat" className="btn btn-secondary btn-sm">
          <Icon.Sparkles size={16} /> {t("chat.openLink")}
        </Link>
      </div>
    </Card>
  );
}

function StudentInstitutionCard({ institutionId }: { institutionId: number | undefined }) {
  const { data } = useInstitutionProfile(institutionId);
  if (!data) return null;
  return <InstitutionProfileCard profile={data} />;
}
