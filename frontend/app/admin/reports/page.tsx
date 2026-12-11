"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "@/components/icons";
import { ReportView, type ExamReport } from "@/components/ReportView";
import { Alert, AsyncView, Button, Card, Field, PageHeader, Select, Spinner, useAsync } from "@/components/ui";

type InstitutionRow = { id: number; name: string; code: string };
type ExamRow = { id: number; title: string; status: string; class_group_name: string | null };

export default function PlatformReportsPage() {
  const institutions = useAsync<InstitutionRow[]>(() => api("/admin/institutions"), []);
  const [institutionId, setInstitutionId] = useState("");
  const exams = useAsync<ExamRow[]>(
    () => (institutionId ? api(`/institutions/${Number(institutionId)}/exams`) : Promise.resolve([])),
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
      setError(err instanceof Error ? err.message : "Could not load report.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Platform reports"
        subtitle="Audited cross-tenant exam reporting. Every access is recorded in the audit log."
      />

      <Card style={{ maxWidth: 720, marginBottom: "var(--s-6)" }}>
        <form className="stack gap-4" onSubmit={run}>
          <div className="row gap-3 wrap">
            <Field label="Institution">
              <AsyncView state={institutions}>
                {(rows) => (
                  <Select
                    value={institutionId}
                    onChange={(e) => {
                      setInstitutionId(e.target.value);
                      setExamId("");
                      setReport(null);
                    }}
                    aria-label="Institution"
                    style={{ minWidth: 240 }}
                  >
                    <option value="">Select an institution…</option>
                    {rows.map((i) => (
                      <option key={i.id} value={i.id}>{i.name} ({i.code})</option>
                    ))}
                  </Select>
                )}
              </AsyncView>
            </Field>
            <Field label="Exam">
              <Select
                value={examId}
                onChange={(e) => setExamId(e.target.value)}
                aria-label="Exam"
                style={{ minWidth: 260 }}
                disabled={!institutionId || exams.loading}
              >
                <option value="">{institutionId ? (exams.data?.length ? "Select an exam…" : "No exams") : "Choose an institution first"}</option>
                {(exams.data ?? []).map((ex) => (
                  <option key={ex.id} value={ex.id}>
                    {ex.title}{ex.class_group_name ? ` — ${ex.class_group_name}` : ""}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Alert tone="warning">
            Cross-tenant access is audited. Only query data you are authorized to review.
          </Alert>
          {error && <Alert tone="error">{error}</Alert>}
          <div>
            <Button type="submit" icon={<Icon.Search size={16} />} loading={busy} disabled={!institutionId || !examId}>
              Load report
            </Button>
          </div>
        </form>
      </Card>

      {busy && (
        <div className="row gap-3 muted">
          <Spinner /> Loading report…
        </div>
      )}
      {report && <ReportView report={report} />}
    </>
  );
}
