"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, clearTokens, getToken, isAuthFailure, signOutSession } from "@/lib/api";
import { redirectToLogin, signOutToLogin } from "@/lib/loginRedirect";
import { AuthLayout } from "@/components/AuthLayout";
import { PasswordCard } from "@/components/ChangePassword";
import { CollegeSwitcher } from "@/components/CollegeSwitcher";
import { StudentShell } from "@/components/StudentShell";
import { type Me, rolesIn, scopeMe } from "@/lib/session";
import { InstitutionProfileCard, useInstitutionProfile } from "@/components/Institution";
import { Icon } from "@/components/icons";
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
  status: string;
  start_at: string | null;
  end_at: string | null;
  duration_minutes: number;
  attempt_limit: number;
  results_published: boolean;
  can_start: boolean;
  attempts: Attempt[];
};

export default function StudentHome() {
  const toast = useToast();
  const [me, setMe] = useState<Me | null>(null);
  const [exams, setExams] = useState<StudentExam[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState<number | null>(null);
  const [staffSession, setStaffSession] = useState(false);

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
      const data = await api<StudentExam[]>("/student/exams");
      setStaffSession(false);
      setMe(user);
      setExams(data.filter((e) => e.institution_id === user.active_institution_id));
      setError(null);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Could not load your dashboard.";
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
      toast.push(err instanceof Error ? err.message : "Could not start exam.", "error");
      setStarting(null);
    }
  }

  if (loading) {
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
        <LoadingState label="Loading your student portal…" />
      </div>
    );
  }

  if (!me && staffSession) {
    return (
      <AuthLayout
        eyebrow="Student portal"
        title="You are signed in as staff"
        subtitle="The student portal is only for student accounts. Your staff session is still active."
      >
        <div className="stack gap-4">
          <Link className="btn btn-primary btn-lg btn-block" href="/admin">
            Go to the admin console
          </Link>
          <Button
            variant="ghost"
            block
            onClick={() => {
              void signOutSession();
              setStaffSession(false);
            }}
          >
            Sign out and sign in as a student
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
        <LoadingState label="Redirecting to sign in…" />
      </div>
    );
  }

  const upcoming = exams.filter((e) => e.can_start || e.attempts.some((a) => a.status === "in_progress"));
  // US-52: live/upcoming grouped by course; released results with the score.
  const open = exams.filter(
    (e) => e.status === "live" || e.status === "scheduled" || e.attempts.some((a) => a.status === "in_progress"),
  );
  const groups = new Map<string, StudentExam[]>();
  for (const e of open) groups.set(courseLabel(e), [...(groups.get(courseLabel(e)) ?? []), e]);
  const byCourse = Array.from(groups.entries()).sort(([a], [b]) => a.localeCompare(b));
  const results = exams
    .filter((e) => e.results_published)
    .flatMap((exam) => exam.attempts.filter((a) => a.status !== "in_progress").map((attempt) => ({ exam, attempt })));
  const waiting = exams.filter(
    (e) => !e.results_published && !open.includes(e) && e.attempts.some((a) => a.status !== "in_progress"),
  );

  return (
    <StudentShell
      userName={me.full_name}
      institutionId={me.active_institution_id}
      onSignOut={signOut}
      switcher={<CollegeSwitcher me={me} />}
    >
      <div className="page-header">
        <div>
          <span className="badge badge-accent">Student dashboard</span>
          <h1 className="page-title" style={{ marginTop: "var(--s-3)" }}>
            Welcome, {me.full_name.split(" ")[0]}
          </h1>
          <p className="page-subtitle">Your live and upcoming exams by course, released results and your profile.</p>
        </div>
        {upcoming.length > 0 && <Badge tone="success" dot>{upcoming.length} available now</Badge>}
      </div>

      {error && <Alert tone="error">{error}</Alert>}

      <div className="dash-grid">
        <div className="stack gap-6">
          <section className="stack gap-3" aria-labelledby="upcoming-h">
            <h2 id="upcoming-h" className="dash-h">Live and upcoming exams</h2>
            {byCourse.length === 0 ? (
              <Card>
                <EmptyState icon={<Icon.Calendar size={24} />} title="No live or upcoming exams">
                  Exams for your courses appear here once your college schedules them.
                </EmptyState>
              </Card>
            ) : (
              byCourse.map(([course, list]) => (
                <Card key={course} pad={false} className="dash-course">
                  <CardHeader title={course} />
                  <ul className="dash-list">
                    {list.map((exam) => {
                      const active = exam.attempts.find((a) => a.status === "in_progress");
                      return (
                        <li key={exam.id} className="dash-row">
                          <div className="stack" style={{ minWidth: 0 }}>
                            <span className="strong">{exam.title}</span>
                            <span className="muted text-sm row gap-2 wrap">
                              <StatusBadge status={exam.status} />
                              {exam.exam_type && <span>{exam.exam_type}</span>}
                              <span className="row gap-1"><Icon.Clock size={14} /> {exam.duration_minutes} min</span>
                              {exam.start_at && <span>Opens {new Date(exam.start_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</span>}
                            </span>
                          </div>
                          {active ? (
                            <Link href={`/student/attempts/${active.id}`} className="btn btn-primary btn-sm">
                              Resume <Icon.ArrowRight size={14} />
                            </Link>
                          ) : exam.can_start ? (
                            <Button size="sm" loading={starting === exam.id} onClick={() => startExam(exam)} aria-label={`Start ${exam.title}`}>
                              Start
                            </Button>
                          ) : (
                            <span className="muted text-sm">Not open yet</span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </Card>
              ))
            )}
          </section>

          <section className="stack gap-3" aria-labelledby="results-h">
            <h2 id="results-h" className="dash-h">Released results</h2>
            {results.length === 0 ? (
              <Card>
                <p className="muted" style={{ margin: 0 }}>No results have been released yet.</p>
              </Card>
            ) : (
              <Card pad={false}>
                <ul className="dash-list">
                  {results.map(({ exam, attempt }) => (
                    <li key={attempt.id} className="dash-row">
                      <div className="stack" style={{ minWidth: 0 }}>
                        <span className="strong">{exam.title}</span>
                        <span className="muted text-sm">
                          {courseLabel(exam)}
                          {exam.attempt_limit > 1 ? ` · attempt ${attempt.attempt_no}` : ""}
                        </span>
                      </div>
                      <div className="row gap-3">
                        {attempt.awarded_marks != null && (
                          <Badge tone="accent">
                            {attempt.awarded_marks}/{attempt.total_marks}
                          </Badge>
                        )}
                        <Link href={`/student/results/${attempt.id}`} aria-label={`View result of ${exam.title}`}>View</Link>
                      </div>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
            {waiting.length > 0 && (
              <p className="muted text-sm" style={{ margin: 0 }}>
                Waiting for results: {waiting.map((e) => e.title).join(", ")}.
              </p>
            )}
          </section>
        </div>

        <aside className="stack gap-6">
          <StudentProfileCard institutionId={me.active_institution_id} />
          <PasswordCard />
          <StudentInstitutionCard institutionId={me.active_institution_id} />
        </aside>
      </div>
    </StudentShell>
  );
}

function courseLabel(e: StudentExam): string {
  if (e.course_code) return `${e.course_code} ${e.course_name ?? ""}`.trim();
  return e.offering_name ?? "Other exams";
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

function StudentProfileCard({ institutionId }: { institutionId: number | undefined }) {
  const state = useAsync<StudentProfile | null>(
    () => (institutionId ? api<StudentProfile>(`/student/profile?institution_id=${institutionId}`) : Promise.resolve(null)),
    [institutionId],
  );
  const p = state.data;
  const rows: [string, string | number | null | undefined][] = p
    ? [
        ["Roll number", p.roll_number],
        ["Programme", p.programme_code ? `${p.programme_code} ${p.programme_name ?? ""}`.trim() : null],
        ["Batch", p.batch],
        ["Section", p.section],
        ["Semester", p.current_semester],
        ["Email", p.email],
      ]
    : [];
  return (
    <Card pad={false}>
      <CardHeader title="My profile" />
      <div className="card-pad stack gap-2">
        {state.loading && <span className="muted text-sm">Loading…</span>}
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
      </div>
    </Card>
  );
}

function StudentInstitutionCard({ institutionId }: { institutionId: number | undefined }) {
  const { data } = useInstitutionProfile(institutionId);
  if (!data) return null;
  return <InstitutionProfileCard profile={data} />;
}
