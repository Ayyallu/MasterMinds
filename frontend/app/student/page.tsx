"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, clearTokens, getToken, isAuthFailure, signOutSession } from "@/lib/api";
import { redirectToLogin, signOutToLogin } from "@/lib/loginRedirect";
import { AuthLayout } from "@/components/AuthLayout";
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
  EmptyState,
  LoadingState,
  StatusBadge,
  useToast,
} from "@/components/ui";

type Attempt = {
  id: number;
  attempt_no: number;
  status: string;
  started_at: string;
  submitted_at: string | null;
};
type StudentExam = {
  id: number;
  institution_id: number;
  institution_name: string;
  title: string;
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
            Your exams
          </h1>
          <p className="page-subtitle">Resume an active attempt, start an available exam, and review released results.</p>
        </div>
        {upcoming.length > 0 && <Badge tone="success" dot>{upcoming.length} available now</Badge>}
      </div>

      {error && <Alert tone="error">{error}</Alert>}

      <StudentInstitutionCard institutionId={me.active_institution_id} />

      {exams.length === 0 ? (
        <Card>
          <EmptyState icon={<Icon.Calendar size={24} />} title="No exams to show yet">
            Your eligible exams will appear here once your institution schedules them.
          </EmptyState>
        </Card>
      ) : (
        <div className="grid grid-cards">
          {exams.map((exam) => {
            const active = exam.attempts.find((a) => a.status === "in_progress");
            const completed = exam.attempts.filter((a) => a.status !== "in_progress");
            return (
              <Card key={exam.id} className="stack gap-3">
                <div className="row between">
                  <StatusBadge status={exam.status} />
                  {exam.results_published && <Badge tone="accent">Results out</Badge>}
                </div>
                <div>
                  <h3 style={{ marginBottom: 2 }}>{exam.title}</h3>
                  <p className="muted text-sm">{exam.institution_name}</p>
                </div>
                <div className="row gap-4 text-sm muted wrap">
                  <span className="row gap-1">
                    <Icon.Clock size={14} /> {exam.duration_minutes} min
                  </span>
                  <span className="row gap-1">
                    <Icon.ClipboardCheck size={14} /> {exam.attempt_limit} attempt{exam.attempt_limit === 1 ? "" : "s"}
                  </span>
                </div>
                {exam.start_at && (
                  <p className="text-sm">
                    <span className="muted">Opens</span> {new Date(exam.start_at).toLocaleString()}
                  </p>
                )}

                <div style={{ marginTop: "auto" }}>
                  {active ? (
                    <Link href={`/student/attempts/${active.id}`} className="btn btn-primary btn-block">
                      Resume exam <Icon.ArrowRight size={16} />
                    </Link>
                  ) : exam.can_start ? (
                    <Button block loading={starting === exam.id} onClick={() => startExam(exam)}>
                      Start exam
                    </Button>
                  ) : (
                    <p className="muted text-sm">Not currently available to start.</p>
                  )}
                </div>

                {completed.length > 0 && (
                  <div className="stack gap-2" style={{ borderTop: "1px solid var(--border)", paddingTop: "var(--s-3)" }}>
                    <span className="text-xs muted" style={{ fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.05em" }}>
                      Previous attempts
                    </span>
                    {completed.map((attempt) => (
                      <div key={attempt.id} className="row between text-sm">
                        <span>
                          Attempt {attempt.attempt_no} · {attempt.status.replaceAll("_", " ")}
                        </span>
                        {exam.results_published ? (
                          <Link href={`/student/results/${attempt.id}`}>View result</Link>
                        ) : (
                          <span className="faint">Not released</span>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </StudentShell>
  );
}

function StudentInstitutionCard({ institutionId }: { institutionId: number | undefined }) {
  const { data } = useInstitutionProfile(institutionId);
  if (!data) return null;
  return (
    <div style={{ marginBottom: "var(--s-6)" }}>
      <InstitutionProfileCard profile={data} />
    </div>
  );
}
