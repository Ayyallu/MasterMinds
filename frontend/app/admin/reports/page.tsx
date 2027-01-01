"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { getAll } from "@/lib/paging";
import { Icon } from "@/components/icons";
import { ReportView, type ExamReport } from "@/components/ReportView";
import { Alert, AsyncView, Button, Card, Field, PageHeader, Select, Spinner, useAsync } from "@/components/ui";
import { tr } from "@/lib/i18n";

type InstitutionRow = { id: number; name: string; code: string };
type ExamRow = { id: number; title: string; status: string; class_group_name: string | null };

export default function PlatformReportsPage() {
  const institutions = useAsync<InstitutionRow[]>(() => api("/admin/institutions"), []);
  const [institutionId, setInstitutionId] = useState("");
  const exams = useAsync<ExamRow[]>(
    () => (institutionId ? getAll(`/institutions/${Number(institutionId)}/exams`) : Promise.resolve([])),
    [institutionId],
  );
  const [examId, setExamId] = useState("");
  const [report, setReport] = useState<ExamReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setReport(null);
    try {
      const res = await api<ExamReport>(
        `/admin/institutions/${Number(institutionId)}/exams/${Number(examId)}/report`,
      );
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminReports.couldNotLoadReport"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title={tr("adminReports.platformReports")}
        subtitle={tr("adminReports.auditedCrossTenantExamReporting")}
      />

      <Card style={{ maxWidth: 720, marginBottom: "var(--s-6)" }}>
        <form className="stack gap-4" onSubmit={run}>
          <div className="row gap-3 wrap">
            <Field label={tr("adminReports.institution")}>
              <AsyncView state={institutions}>
                {(rows) => (
                  <Select
                    value={institutionId}
                    onChange={(e) => {
                      setInstitutionId(e.target.value);
                      setExamId("");
                      setReport(null);
                    }}
                    aria-label={tr("adminReports.institution")}
                    style={{ minWidth: 240 }}
                  >
                    <option value="">{tr("adminReports.selectAnInstitution")}</option>
                    {rows.map((i) => (
                      <option key={i.id} value={i.id}>{i.name} ({i.code})</option>
                    ))}
                  </Select>
                )}
              </AsyncView>
            </Field>
            <Field label={tr("adminReports.exam")}>
              <Select
                value={examId}
                onChange={(e) => setExamId(e.target.value)}
                aria-label={tr("adminReports.exam")}
                style={{ minWidth: 260 }}
                disabled={!institutionId || exams.loading}
              >
                <option value="">{institutionId ? (exams.data?.length ? tr("adminReports.selectAnExam") : tr("adminReports.noExams")) : tr("adminReports.chooseAnInstitutionFirst")}</option>
                {(exams.data ?? []).map((ex) => (
                  <option key={ex.id} value={ex.id}>
                    {ex.title}{ex.class_group_name ? ` · ${ex.class_group_name}` : ""}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Alert tone="warning">
            {tr("adminReports.crossTenantAccessIsAudited")}
          </Alert>
          {error && <Alert tone="error">{error}</Alert>}
          <div>
            <Button type="submit" icon={<Icon.Search size={16} />} loading={busy} disabled={!institutionId || !examId}>
              {tr("adminReports.loadReport")}
            </Button>
          </div>
        </form>
      </Card>

      {busy && (
        <div className="row gap-3 muted">
          <Spinner />{" "}{tr("adminReports.loadingReport")}
        </div>
      )}
      {report && <ReportView report={report} />}
    </>
  );
}
