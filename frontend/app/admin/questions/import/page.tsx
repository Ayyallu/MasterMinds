"use client";

import Link from "next/link";
import { useState } from "react";
import { apiBlob, apiUpload } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { Alert, Button, Card, CardHeader, Field, PageHeader, Select, Stat, Table, useToast } from "@/components/ui";
import { useCourseOptions } from "@/lib/outcomes";
import { questionTypeLabel } from "@/lib/questionTypes";
import { tr } from "@/lib/i18n";

type Refused = { row: number; reason: string; values: Record<string, string> };
type Report = {
  committed: boolean;
  ready: number;
  rejected: Refused[];
  ignored_columns: string[];
  questions: { row: number; type: string; text: string; answer: string; marks: number }[];
};

const MAX_FILE_BYTES = 10 * 1024 * 1024;

/** The headings of the template (backend question_import_service.COLUMNS). They stay English in every language. */
const HEADINGS: [string, string][] = [
  ["type", "Type"],
  ["question", "Question"],
  ...["A", "B", "C", "D", "E", "F"].map((x): [string, string] => [`option_${x.toLowerCase()}`, `Option ${x}`]),
  ["correct_answer", "Correct answer"],
  ["tolerance", "Tolerance"],
  ["marks", "Marks"],
  ["difficulty", "Difficulty"],
  ["course_outcome", "Course outcome"],
  ["bloom_level", "Bloom's level"],
  ["topics", "Topics"],
  ["explanation", "Explanation"],
  ["model_answer", "Model answer"],
];

/** A cell that a spreadsheet would run as a formula gets a ' in front; the import removes it again. */
function csvCell(value: string): string {
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return `"${safe.replaceAll('"', '""')}"`;
}

function refusedCsv(rows: Refused[]): string {
  const lines = [
    ["Row", "Problem", ...HEADINGS.map(([, heading]) => heading)],
    ...rows.map((r) => [String(r.row), r.reason, ...HEADINGS.map(([key]) => r.values[key] ?? "")]),
  ];
  // The mark at the start tells Excel that the file is UTF-8.
  return "\uFEFF" + lines.map((cells) => cells.map(csvCell).join(",")).join("\r\n");
}

function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/* US-109: import questions from a spreadsheet. Checked first; nothing is saved until "Import". */
export default function ImportQuestionsPage() {
  const me = useMe();
  const toast = useToast();
  const institutionId = me.active_institution_id;
  const courses = useCourseOptions(institutionId ?? undefined);
  const [courseId, setCourseId] = useState("");
  const [forPractice, setForPractice] = useState(false); // US-132
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState<"check" | "import" | "template" | null>(null);
  const [error, setError] = useState<string | null>(null);

  function choose(next: File | null) {
    setReport(null);
    const tooLarge = !!next && next.size > MAX_FILE_BYTES;
    setError(tooLarge ? tr("questionImport.tooLarge") : null);
    setFile(tooLarge ? null : next);
  }

  async function downloadTemplate() {
    setBusy("template");
    try {
      save(await apiBlob(`/institutions/${institutionId}/questions/import/template`), "masterminds-questions.xlsx");
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("questionImport.failed"), "error");
    } finally {
      setBusy(null);
    }
  }

  async function run(commit: boolean) {
    if (!file) return;
    setBusy(commit ? "import" : "check");
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("course_id", courseId);
    form.append("commit", String(commit));
    if (forPractice) form.append("for_practice", "true");
    try {
      const res = await apiUpload<Report>(`/institutions/${institutionId}/questions/import`, form, "POST");
      setReport(res);
      if (commit) toast.push(tr("questionImport.saved", { n: res.ready }), "success");
    } catch (err) {
      setReport(null);
      // The browser refuses to send a file that was changed after it was chosen.
      setError(err instanceof TypeError ? tr("questionImport.sendFailed") : err instanceof Error ? err.message : tr("questionImport.failed"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader
        title={tr("questionImport.title")}
        subtitle={tr("questionImport.subtitle")}
        actions={
          <Link href="/admin/questions" className="btn btn-secondary">
            {tr("questionImport.back")}
          </Link>
        }
      />
      <Card pad={false} style={{ marginBottom: "var(--s-6)" }}>
        <CardHeader title={tr("questionImport.file")} />
        <div className="card-pad stack gap-4">
          <div className="row gap-3 wrap">
            <Button variant="secondary" icon={<Icon.FileText size={16} />} loading={busy === "template"} disabled={busy !== null || !institutionId} onClick={() => void downloadTemplate()}>
              {tr("questionImport.downloadTemplate")}
            </Button>
            <span className="muted text-sm">{tr("questionImport.templateHint")}</span>
          </div>
          <Field label={tr("questionImport.course")} htmlFor="import-course" hint={tr("questionImport.courseHint")}>
            <Select
              id="import-course"
              value={courseId}
              disabled={busy !== null}
              onChange={(e) => {
                setCourseId(e.target.value);
                setReport(null);
              }}
            >
              <option value="">{tr("questionImport.chooseCourse")}</option>
              {courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("questionImport.chooseFile")} htmlFor="import-file" hint={tr("questionImport.fileHint")}>
            <input
              id="import-file"
              type="file"
              accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              disabled={busy !== null}
              // Choosing the same file again after correcting it must count as a change.
              onClick={(e) => {
                e.currentTarget.value = "";
              }}
              onChange={(e) => choose(e.target.files?.[0] ?? null)}
            />
          </Field>
          <div>
            <label className="row gap-2">
              <input
                type="checkbox"
                checked={forPractice}
                disabled={busy !== null}
                onChange={(e) => {
                  setForPractice(e.target.checked);
                  setReport(null);
                }}
              />
              <span>{tr("practice.keep")}</span>
            </label>
            <p className="muted text-sm" style={{ margin: 0 }}>{tr("practice.keepHint")}</p>
          </div>
          {error && <Alert tone="error">{error}</Alert>}
          <div className="row gap-3 wrap">
            <Button variant="secondary" icon={<Icon.Search size={16} />} loading={busy === "check"} disabled={!file || !courseId || busy !== null} onClick={() => void run(false)}>
              {tr("questionImport.check")}
            </Button>
            <Button icon={<Icon.Upload size={16} />} loading={busy === "import"} disabled={!report || report.committed || report.ready === 0 || busy !== null} onClick={() => void run(true)}>
              {report && !report.committed && report.ready > 0 ? tr("questionImport.importN", { n: report.ready }) : tr("questionImport.import")}
            </Button>
          </div>
        </div>
      </Card>

      {report && (
        <Card pad={false}>
          <CardHeader title={report.committed ? tr("questionImport.doneTitle") : tr("questionImport.previewTitle")} />
          <div className="card-pad stack gap-4">
            <div className="grid grid-stats">
              <Stat label={report.committed ? tr("questionImport.savedAsDrafts") : tr("questionImport.ready")} value={report.ready} icon={<Icon.CheckCircle size={18} />} />
              <Stat label={tr("questionImport.refused")} value={report.rejected.length} icon={<Icon.AlertCircle size={18} />} />
            </div>
            {report.committed && report.ready > 0 && (
              <Alert tone="info">
                {tr("questionImport.nextStep")}{" "}
                <Link href="/admin/questions?status=draft">{tr("questionImport.openDrafts")}</Link>
              </Alert>
            )}
            {report.ignored_columns.length > 0 && (
              <Alert tone="warning">{tr("questionImport.ignoredColumns", { names: report.ignored_columns.join(", ") })}</Alert>
            )}
            {report.rejected.length > 0 && (
              <section className="stack gap-3" aria-labelledby="refused-title">
                <div className="row gap-3 wrap" style={{ justifyContent: "space-between" }}>
                  <h2 id="refused-title" className="text-sm" style={{ margin: 0 }}>
                    {tr("questionImport.refusedRows")}
                  </h2>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => save(new Blob([refusedCsv(report.rejected)], { type: "text/csv;charset=utf-8" }), "refused-questions.csv")}
                  >
                    {tr("questionImport.downloadRefused")}
                  </Button>
                </div>
                <Table columns={[tr("questionImport.row"), tr("questionImport.question"), tr("questionImport.reason")]}>
                  {report.rejected.map((r) => (
                    <tr key={r.row}>
                      <td className="mono">{r.row}</td>
                      <td>{r.values.question?.slice(0, 120) || "-"}</td>
                      <td style={{ color: "var(--danger-700)" }}>{r.reason}</td>
                    </tr>
                  ))}
                </Table>
              </section>
            )}
            {report.questions.length > 0 && (
              <section className="stack gap-3" aria-labelledby="ready-title">
                <h2 id="ready-title" className="text-sm" style={{ margin: 0 }}>
                  {report.committed ? tr("questionImport.savedQuestions") : tr("questionImport.checkAnswers")}
                </h2>
                <Table columns={[tr("questionImport.row"), tr("questionImport.type"), tr("questionImport.question"), tr("questionImport.answer"), tr("questionImport.marks")]}>
                  {report.questions.map((q) => (
                    <tr key={q.row}>
                      <td className="mono">{q.row}</td>
                      <td>{questionTypeLabel(q.type)}</td>
                      <td>{q.text.length > 160 ? `${q.text.slice(0, 160)}...` : q.text}</td>
                      <td>{q.answer || "-"}</td>
                      <td>{q.marks}</td>
                    </tr>
                  ))}
                </Table>
              </section>
            )}
          </div>
        </Card>
      )}
    </>
  );
}
