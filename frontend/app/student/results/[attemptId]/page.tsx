"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Certificate } from "@/lib/certificate";
import { CertificateDetails } from "@/components/CertificateDetails";
import { StudentShell } from "@/components/StudentShell";
import { Icon } from "@/components/icons";
import { AnsweredQuestion, type AnsweredQuestionData } from "@/components/AnsweredQuestion";
import { tr, useT } from "@/lib/i18n";
import { Alert, Badge, Card, LoadingState } from "@/components/ui";

type Result = {
  attempt_id: number;
  exam_id: number;
  exam_title?: string;
  attempt_no?: number;
  /** US-106: a practice attempt, whose result includes the correct answers. */
  practice?: boolean;
  total_marks: number;
  awarded_marks: number;
  /** US-130: only for a skill test. */
  skill_test?: { skill: string; pass_percent: number; passed: boolean; certificate: Certificate | null } | null;
  questions: AnsweredQuestionData[];
};

export default function StudentResultPage() {
  const { t } = useT();
  const params = useParams<{ attemptId: string }>();
  const [result, setResult] = useState<Result | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Result>(`/attempts/${params.attemptId}/result`)
      .then(setResult)
      .catch((err) => setError(err instanceof Error ? err.message : tr("result.loadFailed")))
      .finally(() => setLoading(false));
  }, [params.attemptId]);

  const right = (
    <Link href="/student" className="btn btn-secondary btn-sm" aria-label={t("common.dashboard")}>
      <Icon.ChevronLeft size={16} /> <span className="btn-label">{t("common.dashboard")}</span>
    </Link>
  );

  const pct = result && result.total_marks > 0 ? Math.round((result.awarded_marks / result.total_marks) * 100) : null;

  return (
    <StudentShell right={right} maxWidth={820}>
      <div style={{ marginBottom: "var(--s-6)" }}>
        <span className="badge badge-accent">{result?.practice ? t("result.practiceBadge") : t("result.badge")}</span>
        <h1 className="page-title" style={{ marginTop: "var(--s-3)" }}>
          {t("result.title")}
        </h1>
      </div>

      {loading && <LoadingState label={t("result.loading")} />}
      {error && <Alert tone="error">{error}</Alert>}

      {result && (
        <div className="stack gap-6">
          <Card className="row between wrap gap-4" style={{ alignItems: "center" }}>
            <div>
              <p className="muted text-sm">
                {result.exam_title ?? t("result.exam")}
                {result.attempt_no ? t("result.attemptN", { n: result.attempt_no }) : ""}
              </p>
              <div style={{ fontSize: "var(--text-3xl)", fontWeight: 750, marginTop: "var(--s-2)" }}>
                {result.awarded_marks}
                <span className="muted" style={{ fontSize: "var(--text-lg)", fontWeight: 500 }}>
                  {" "}
                  {t("result.marksOf", { total: result.total_marks })}
                </span>
              </div>
            </div>
            {pct != null && (
              <div
                style={{
                  display: "grid",
                  placeItems: "center",
                  width: 92,
                  height: 92,
                  borderRadius: "50%",
                  background: `conic-gradient(var(--indigo-500) ${pct * 3.6}deg, var(--grey-150) 0deg)`,
                }}
              >
                <div style={{ width: 70, height: 70, borderRadius: "50%", background: "var(--bg-surface)", display: "grid", placeItems: "center", fontWeight: 750 }}>
                  {pct}%
                </div>
              </div>
            )}
          </Card>

          {result.skill_test && (
            <Card className="stack gap-3">
              <h2 className="card-title break-any" style={{ margin: 0 }}>{t("certificate.skillTest", { skill: result.skill_test.skill })}</h2>
              <div className="row gap-2 wrap">
                <Badge tone={result.skill_test.passed ? "success" : "neutral"}>{t(result.skill_test.passed ? "certificate.passed" : "certificate.notPassed")}</Badge>
                <span className="muted text-sm">{t("certificate.needed", { percent: result.skill_test.pass_percent })}</span>
              </div>
              {result.skill_test.certificate && !result.skill_test.passed && result.skill_test.certificate.status === "valid" && (
                <span className="text-sm">{t("certificate.otherAttempt")}</span>
              )}
              {result.skill_test.certificate && <CertificateDetails certificate={result.skill_test.certificate} />}
            </Card>
          )}

          <section className="stack gap-4" aria-label={t("result.yourAnswers")}>
            <h2 className="card-title" style={{ margin: 0 }}>{t("result.yourAnswers")}</h2>
            {result.questions.map((question, index) => (
              <AnsweredQuestion key={question.version_id} question={question} number={index + 1} withKey={result.practice} source={{ attempt_id: result.attempt_id }} />
            ))}
          </section>

          <Alert tone="info">
            {result.practice ? t("result.practiceNote") : t("result.noKeyNote")}
          </Alert>

          <div>
            <Link href="/student" className="btn btn-primary">
              {t("common.backToDashboard")}
            </Link>
          </div>
        </div>
      )}
    </StudentShell>
  );
}
