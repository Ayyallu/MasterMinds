"use client";

import { useEffect, useState } from "react";
import { API_BASE_URL, api, getToken } from "@/lib/api";
import { getAll } from "@/lib/paging";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { ReportView, type ExamReport, type ReportRow } from "@/components/ReportView";
import { ExamCertificates } from "@/components/ExamCertificates";
import { ANALYSABLE, ItemAnalysis } from "@/components/ItemAnalysis";
import { CorrectScoreDialog, ScoreHistoryDialog } from "@/components/ScoreCorrection";
import { IntegrityTimeline } from "@/components/IntegrityTimeline";
import {
  Alert,
  AsyncView,
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Stat,
  StatusBadge,
  useAsync,
  useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";


type ExamRow = { id: number; title: string; status: string; class_group_name: string | null; results_published: boolean; exam_type?: string | null };

const SKILL_TEST = "Skill test";
const CLOSABLE = ["scheduled", "live"];
const PUBLISHABLE = ["closed", "results_pending"];

export default function ResultsPage() {
  const me = useMe();
  const toast = useToast();
  const institutionId = me.active_institution_id;
  const isAdmin = me.roles.includes("institution_admin") || me.is_super_admin;

  const exams = useAsync<ExamRow[]>(
    () => (institutionId ? getAll(`/institutions/${institutionId}/exams`) : Promise.resolve([])),
    [institutionId],
  );
  const [examId, setExamId] = useState("");
  const [report, setReport] = useState<ExamReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [acting, setActing] = useState(false);
  const [confirm, setConfirm] = useState<"publish" | "close" | null>(null);
  const [correcting, setCorrecting] = useState<ReportRow | null>(null);
  const [historyFor, setHistoryFor] = useState<ReportRow | null>(null);
  const [integrityFor, setIntegrityFor] = useState<ReportRow | null>(null);

  // Deep link from an exam page: /admin/results?exam=12
  useEffect(() => {
    const fromUrl = new URLSearchParams(window.location.search).get("exam");
    if (fromUrl && /^\d+$/.test(fromUrl)) setExamId(fromUrl);
  }, []);

  const base = `/institutions/${institutionId}/exams/${Number(examId)}`;
  const selected = (exams.data ?? []).find((e) => String(e.id) === examId) ?? null;

  async function loadReport() {
    if (!examId) return;
    setLoading(true);
    setError(null);
    try {
      setReport(await api<ExamReport>(`${base}/report`));
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminResults.couldNotLoadReport"));
      setReport(null);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setReport(null);
    if (examId && institutionId) void loadReport();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [examId, institutionId]);

  async function act(path: string, label: string) {
    setActing(true);
    try {
      const res = await api<{ kept_corrections?: number } | null>(`${base}${path}`, { method: "POST" });
      const kept = res?.kept_corrections ?? 0;
      toast.push(
        kept > 0 ? tr("adminResults.manuallyCorrectedScoreKept", { label, kept }) : label,
        "success",
      );
      await Promise.all([loadReport(), exams.reload()]);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminResults.actionFailed"), "error");
    } finally {
      setActing(false);
      setConfirm(null);
    }
  }

  async function downloadCsv() {
    try {
      const resp = await fetch(`${API_BASE_URL}${base}/report.csv`, {
        headers: { Authorization: `Bearer ${getToken() ?? ""}` },
      });
      if (!resp.ok) throw new Error(tr("adminResults.exportFailed", { status: resp.status }));
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const slug = (selected?.title ?? `exam-${examId}`).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      a.download = `${slug || "exam"}-results.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminResults.exportFailed2"), "error");
    }
  }

  if (!institutionId) {
    return (
      <>
        <PageHeader title={tr("adminResults.resultsReports")} />
        <Card>
          <p className="muted">{tr("adminResults.noInstitutionIsLinkedTo")}</p>
        </Card>
      </>
    );
  }

  const status = report?.exam_status ?? selected?.status ?? "";
  const published = report?.results_published ?? selected?.results_published ?? false;

  // What is below the exam picker waits for the report: the picker grows and the
  // report arrives, which would push cards that were already on the screen.
  const settled = !examId || report !== null || error !== null;

  return (
    <>
      <PageHeader title={tr("adminResults.resultsReports")} subtitle={tr("adminResults.scoreAttemptsReleaseResultsExport")} />

      <Card style={{ maxWidth: 640, marginBottom: "var(--s-6)" }}>
        <div className="card-pad row gap-3 items-start wrap">
          <Field label={tr("adminResults.exam")}>
            <AsyncView state={exams}>
              {(rows) => (
                <Select value={examId} onChange={(e) => setExamId(e.target.value)} aria-label={tr("adminResults.exam")} style={{ minWidth: "min(320px, 70vw)" }}>
                  <option value="">{rows.length ? tr("adminResults.selectAnExam") : tr("adminResults.noExamsYet")}</option>
                  {rows.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.title}{e.class_group_name ? ` — ${e.class_group_name}` : ""}
                    </option>
                  ))}
                </Select>
              )}
            </AsyncView>
          </Field>
          {report && (
            <div style={{ alignSelf: "flex-end" }}>
              <Button type="button" variant="secondary" icon={<Icon.Upload size={16} />} onClick={downloadCsv}>
                {tr("adminResults.exportCsv")}
              </Button>
            </div>
          )}
          {report?.has_descriptive && (
            <div style={{ alignSelf: "flex-end" }}>
              <a className="btn btn-secondary" href={`/admin/results/marking?exam=${Number(examId)}`}>
                {tr("descriptive.markAnswers")}
              </a>
            </div>
          )}
          {report && (
            <div style={{ alignSelf: "flex-end" }}>
              <a className="btn btn-secondary" href={`/admin/results/marksheet?exam=${Number(examId)}`}>
                {tr("marksheet.open")}
              </a>
            </div>
          )}
          {error && (
            <div style={{ flexBasis: "100%" }}>
              <Alert tone="error">{error}</Alert>
            </div>
          )}
        </div>
      </Card>

      {isAdmin && examId && settled && (
        <Card pad={false} style={{ marginBottom: "var(--s-6)" }}>
          <CardHeader
            title={
              <span className="row gap-2">
                {tr("adminResults.adminActions")}{" "}{status && <StatusBadge status={status} />}
              </span>
            }
            action={acting ? <Spinner /> : undefined}
          />
          <div className="card-pad stack gap-3">
            <div className="row gap-3 wrap">
              <Button variant="secondary" disabled={acting || published} onClick={() => act(tr("adminResults.score"), tr("adminResults.attemptsScored"))}>
                {tr("adminResults.scoreAttempts")}
              </Button>
              {CLOSABLE.includes(status) && (
                <Button variant="danger" disabled={acting} onClick={() => setConfirm("close")}>
                  {tr("adminResults.closeExamNow")}
                </Button>
              )}
              <Button
                disabled={acting || published || !PUBLISHABLE.includes(status)}
                icon={<Icon.CheckCircle size={16} />}
                onClick={() => setConfirm("publish")}
              >
                {published ? tr("adminResults.resultsPublished") : tr("adminResults.publishResults")}
              </Button>
            </div>
            {!published && (report?.needs_marking ?? 0) > 0 && (
              <Alert tone="warning">{tr("descriptive.publishWaits", { n: report?.needs_marking ?? 0 })}</Alert>
            )}
            {!published && CLOSABLE.includes(status) && (
              <p className="muted text-sm" style={{ margin: 0 }}>
                {tr("adminResults.resultsCanBePublishedAfter")}
              </p>
            )}
          </div>
        </Card>
      )}

      {loading && report === null ? (
        <div className="row gap-3 muted">
          <Spinner />{" "}{tr("adminResults.loadingReport")}
        </div>
      ) : report ? (
        <ReportView
          report={report}
          onCorrect={isAdmin ? setCorrecting : undefined}
          onHistory={setHistoryFor}
          onIntegrity={isAdmin ? setIntegrityFor : undefined}
        />
      ) : null}

      {report && published && selected?.exam_type === SKILL_TEST && (
        <ExamCertificates institutionId={institutionId} examId={Number(examId)} canWithdraw={isAdmin} version={report} />
      )}

      {report && ANALYSABLE.includes(status) && (
        <ItemAnalysis base={base} title={selected?.title ?? report.exam_title ?? ""} />
      )}

      {isAdmin && (
        // Hidden, not removed, so that what was typed in it stays.
        <div hidden={!settled}>
          <CensusCard institutionId={institutionId} />
        </div>
      )}

      {correcting?.attempt_id != null && (
        <CorrectScoreDialog
          institutionId={institutionId}
          row={{ ...correcting, attempt_id: correcting.attempt_id }}
          onClose={() => setCorrecting(null)}
          onSaved={() => {
            setCorrecting(null);
            void loadReport();
          }}
        />
      )}
      {integrityFor?.attempt_id != null && institutionId && (
        <IntegrityTimeline institutionId={institutionId} attemptId={integrityFor.attempt_id} onClose={() => setIntegrityFor(null)} />
      )}
      {historyFor?.attempt_id != null && (
        <ScoreHistoryDialog
          institutionId={institutionId}
          row={{ ...historyFor, attempt_id: historyFor.attempt_id }}
          onClose={() => setHistoryFor(null)}
        />
      )}

      <ConfirmDialog
        open={confirm === "publish"}
        onClose={() => setConfirm(null)}
        onConfirm={() => act(tr("adminResults.publishResults2"), tr("adminResults.resultsPublished2"))}
        title={tr("adminResults.publishResults3")}
        message={tr("adminResults.studentsInWillSeeTheir", { v: selected?.title ?? "this exam" })}
        confirmLabel={tr("adminResults.publishResults")}
        loading={acting}
      />
      <ConfirmDialog
        open={confirm === "close"}
        onClose={() => setConfirm(null)}
        onConfirm={() => act(tr("adminResults.close"), tr("adminResults.examClosed"))}
        title={tr("adminResults.closeThisExamNow")}
        message={tr("adminResults.studentsCanNoLongerStart")}
        confirmLabel={tr("adminResults.closeExam")}
        tone="danger"
        loading={acting}
      />
    </>
  );
}

function CensusCard({ institutionId }: { institutionId: number }) {
  const [date, setDate] = useState("");
  const [result, setResult] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ active_enrollments: number }>(
        `/institutions/${institutionId}/reports/enrollment?census_date=${date}`,
      );
      setResult(res.active_enrollments);
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminResults.couldNotLoadEnrollmentReport"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card style={{ maxWidth: 560, marginTop: "var(--s-6)" }}>
      <CardHeader title={tr("adminResults.enrollmentCensus")} />
      <form className="card-pad stack gap-4" onSubmit={run}>
        <p className="muted text-sm">
          {tr("adminResults.activeEnrollmentsAsOfA")}
        </p>
        <div className="row gap-3 items-start wrap">
          <Field label={tr("adminResults.censusDate")}>
            <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-label={tr("adminResults.censusDate")} required />
          </Field>
          <div style={{ alignSelf: "flex-end" }}>
            <Button type="submit" variant="secondary" loading={busy} disabled={!date}>
              {tr("adminResults.run")}
            </Button>
          </div>
        </div>
        {error && <Alert tone="error">{error}</Alert>}
        {result != null && (
          <Stat label={tr("adminResults.activeEnrollmentsOn", { date })} value={result} icon={<Icon.Users size={18} />} />
        )}
      </form>
    </Card>
  );
}
