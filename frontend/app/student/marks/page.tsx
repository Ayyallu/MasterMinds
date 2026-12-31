"use client";

/* US-122: a student's own internal marks, course by course. Only published
   exams carry marks; the server leaves out everything else. */
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, getToken, isAuthFailure } from "@/lib/api";
import { redirectToLogin } from "@/lib/loginRedirect";
import { type Me, rolesIn, scopeMe } from "@/lib/session";
import { useT } from "@/lib/i18n";
import { CollegeSwitcher } from "@/components/CollegeSwitcher";
import { Icon } from "@/components/icons";
import { LanguagePicker } from "@/components/LanguagePicker";
import { StudentShell } from "@/components/StudentShell";
import { Alert, Badge, Button, Card, CardHeader, EmptyState, LoadingState } from "@/components/ui";

type ExamMarks = {
  exam_id: number;
  title: string;
  exam_type: string;
  weightage: string;
  out_of: number;
  state: "scored" | "absent" | "not_scored" | "not_published";
  marks: number | null;
  weighted: string | null;
  supplementary?: { exam_id: number; title: string; out_of: number };
};
type CourseMarks = {
  offering_id: number;
  offering_name: string;
  course_code: string;
  course_name: string;
  term_name: string | null;
  exams: ExamMarks[];
  total: string | null;
  maximum: string | null;
};
type Marks = { enabled: boolean; courses: CourseMarks[] };

/** "20.00" is shown as 20, "13.50" as 13.5. */
const short = (n: string) => String(Number(n));

export default function StudentMarksPage() {
  const { t } = useT();
  const [me, setMe] = useState<Me | null>(null);
  const [marks, setMarks] = useState<Marks | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tries, setTries] = useState(0);

  useEffect(() => {
    if (!getToken()) return redirectToLogin();
    setError(null);
    (async () => {
      const raw = await api<Me>("/auth/me");
      const user = scopeMe(raw, (m, id) => rolesIn(m, id).includes("student"));
      // The dashboard explains itself to staff and asks for a new password.
      if (!user.roles.includes("student") || raw.must_change_password) return window.location.replace("/student");
      setMe(user);
      setMarks(await api<Marks>(`/student/internal-marks?institution_id=${user.active_institution_id}`));
    })().catch((err) => (isAuthFailure(err) ? redirectToLogin() : setError(err instanceof Error ? err.message : "")));
  }, [tries]);

  return (
    <StudentShell
      institutionId={me?.active_institution_id}
      maxWidth={820}
      switcher={me && <CollegeSwitcher me={me} />}
      language={me && <LanguagePicker userLanguage={me.language} institutionId={me.active_institution_id} />}
      right={
        <Link href="/student" className="btn btn-secondary btn-sm" aria-label={t("common.dashboard")}>
          <Icon.ChevronLeft size={16} /> <span className="btn-label">{t("common.dashboard")}</span>
        </Link>
      }
    >
      <div className="page-header">
        <div>
          <h1 className="page-title">{t("myMarks.title")}</h1>
          <p className="page-subtitle">{t("myMarks.subtitle")}</p>
        </div>
      </div>

      {error !== null ? (
        <div className="stack gap-3">
          <Alert tone="error">{error || t("myMarks.loadFailed")}</Alert>
          <div>
            <Button variant="secondary" onClick={() => setTries((n) => n + 1)}>{t("ui.tryAgain")}</Button>
          </div>
        </div>
      ) : !marks ? (
        <LoadingState label={t("common.loading")} />
      ) : !marks.enabled ? (
        <Alert tone="info">{t("myMarks.hidden")}</Alert>
      ) : marks.courses.length === 0 ? (
        <Card>
          <EmptyState icon={<Icon.Chart size={24} />} title={t("myMarks.none")}>{t("myMarks.noneBody")}</EmptyState>
        </Card>
      ) : (
        <div className="stack gap-6">
          {marks.courses.map((course) => <CourseCard key={course.offering_id} course={course} />)}
          <p className="muted text-sm" style={{ margin: 0 }}>{t("myMarks.how")}</p>
        </div>
      )}
    </StudentShell>
  );
}

function CourseCard({ course }: { course: CourseMarks }) {
  const { t } = useT();
  const heading = `marks-${course.offering_id}`;
  return (
    <section aria-labelledby={heading}>
      <Card pad={false}>
        <CardHeader
          title={<span id={heading}>{course.course_code} {course.course_name}</span>}
          action={course.term_name && <span className="muted text-sm">{course.term_name}</span>}
        />
        <ul className="dash-list">
          {course.exams.map((exam) => (
            <li key={exam.exam_id} className="dash-row">
              <div className="stack" style={{ minWidth: 0 }}>
                <span className="strong">{exam.title}</span>
                <span className="muted text-sm">
                  {exam.exam_type}
                  {" · "}
                  {exam.state === "scored"
                    ? t("myMarks.marks", { marks: exam.marks ?? 0, out_of: exam.supplementary?.out_of ?? exam.out_of })
                    : t("myMarks.weight", { weightage: short(exam.weightage) })}
                </span>
                {exam.supplementary && (
                  <span className="muted text-sm">{t("myMarks.supplementary", { title: exam.supplementary.title })}</span>
                )}
              </div>
              {exam.state === "scored" ? (
                <span className="strong tabular" style={{ whiteSpace: "nowrap" }}>
                  {t("myMarks.counts", { weighted: short(exam.weighted ?? "0"), weightage: short(exam.weightage) })}
                </span>
              ) : (
                <Badge tone={exam.state === "absent" ? "danger" : "neutral"}>
                  {t(exam.state === "absent"
                    ? "internalMarks.absent"
                    : exam.state === "not_scored" ? "internalMarks.notScored" : "myMarks.notPublished")}
                </Badge>
              )}
            </li>
          ))}
          {course.total !== null && course.maximum !== null && (
            <li className="dash-row" data-testid="marks-total">
              <span className="strong">{t("myMarks.total")}</span>
              <span className="strong tabular" style={{ fontSize: "var(--text-lg)", whiteSpace: "nowrap" }}>
                {t("myMarks.counts", { weighted: short(course.total), weightage: short(course.maximum) })}
              </span>
            </li>
          )}
        </ul>
      </Card>
    </section>
  );
}
