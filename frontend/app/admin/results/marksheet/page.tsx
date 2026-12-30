"use client";

/* Gap #8: a printable mark sheet for one exam, one line per student by roll
   number (best attempt; absent students shown as AB). Same access as the
   exam report. The app shell is hidden when printing (globals.css @media print). */
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Alert, Button, Card, Spinner, ScrollBox } from "@/components/ui";
import { tr } from "@/lib/i18n";

type Line = {
  student_user_id: number; student_name: string | null; register_number: string | null;
  awarded_marks: number | null; status: "present" | "absent" | "not_scored" | "writing";
};
type Sheet = {
  college_name: string | null; course_code: string | null; course_name: string | null;
  offering_name: string | null; exam_type: string | null; start_at: string | null;
  time_zone: string | null; total_marks: number | null; rows: Line[];
};
type Report = { exam_title?: string; held?: boolean; results_published?: boolean; marksheet?: Sheet };

function when(iso: string | null, zone: string | null): string {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: zone || "UTC" }).format(new Date(iso));
  } catch {
    return iso.slice(0, 10);
  }
}

export default function MarksheetPage() {
  const me = useMe();
  const institutionId = me.active_institution_id;
  const [examId, setExamId] = useState<number | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const raw = new URLSearchParams(window.location.search).get("exam");
    setExamId(raw && /^\d+$/.test(raw) ? Number(raw) : null);
  }, []);

  useEffect(() => {
    if (!institutionId || examId == null) return;
    api<Report>(`/institutions/${institutionId}/exams/${examId}/report`)
      .then(setReport)
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, [institutionId, examId]);

  if (examId == null) {
    return <Card><p className="muted">{tr("marksheet.noExam")}</p></Card>;
  }
  if (error) return <Alert tone="error">{error}</Alert>;
  if (!report?.marksheet) return <div className="row gap-3 muted"><Spinner /></div>;

  const ms = report.marksheet;
  const absentLabel = report.held ? tr("marksheet.absent") : tr("marksheet.notStarted");
  const present = ms.rows.filter((r) => r.status !== "absent").length;
  const remark = (r: Line) =>
    r.status === "absent" ? absentLabel
      : r.status === "not_scored" ? tr("marksheet.notScored")
      : r.status === "writing" ? tr("marksheet.writing") : "";
  const course = [ms.course_code, ms.course_name].filter(Boolean).join(" ");

  return (
    <div className="marksheet">
      <div className="row gap-3 no-print" style={{ marginBottom: "var(--s-5)" }}>
        <a className="btn btn-ghost" href={`/admin/results?exam=${examId}`}>{tr("marksheet.back")}</a>
        <Button onClick={() => window.print()}>{tr("marksheet.print")}</Button>
      </div>
      {!report.results_published && (
        <div className="no-print" style={{ marginBottom: "var(--s-4)" }}>
          <Alert tone="warning">{tr("marksheet.draft")}</Alert>
        </div>
      )}
      <div className="marksheet-sheet">
        {ms.college_name && <h1 className="marksheet-college">{ms.college_name}</h1>}
        <h2 className="marksheet-title">{tr("marksheet.title")}</h2>
        <dl className="marksheet-meta">
          <div><dt>{tr("marksheet.exam")}</dt><dd>{report.exam_title ?? "—"}</dd></div>
          {course && <div><dt>{tr("marksheet.course")}</dt><dd>{course}</dd></div>}
          {ms.offering_name && <div><dt>{tr("marksheet.section")}</dt><dd>{ms.offering_name}</dd></div>}
          {ms.exam_type && <div><dt>{tr("marksheet.examType")}</dt><dd>{ms.exam_type}</dd></div>}
          <div><dt>{tr("marksheet.date")}</dt><dd>{when(ms.start_at, ms.time_zone)}</dd></div>
          <div><dt>{tr("marksheet.maxMarks")}</dt><dd>{ms.total_marks ?? "—"}</dd></div>
        </dl>
        {ms.rows.length === 0 ? (
          <p>{tr("marksheet.empty")}</p>
        ) : (
          <ScrollBox className="marksheet-scroll">
          <table className="marksheet-table">
            <thead>
              <tr>
                <th>{tr("marksheet.sno")}</th>
                <th>{tr("marksheet.rollNo")}</th>
                <th>{tr("marksheet.name")}</th>
                <th>{tr("marksheet.marks")}</th>
                <th>{tr("marksheet.remarks")}</th>
              </tr>
            </thead>
            <tbody>
              {ms.rows.map((r, i) => (
                <tr key={r.student_user_id}>
                  <td className="tabular">{i + 1}</td>
                  <td className="mono">{r.register_number ?? "—"}</td>
                  <td>{r.student_name ?? "—"}</td>
                  <td className="tabular">{r.status === "absent" ? tr("marksheet.absentShort") : r.awarded_marks ?? "—"}</td>
                  <td>{remark(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </ScrollBox>
        )}
        <p className="marksheet-summary">
          {tr("marksheet.summary", { total: ms.rows.length, present, absent: ms.rows.length - present })}
        </p>
        <div className="marksheet-signs">
          <span>{tr("marksheet.examiner")}</span>
          <span>{tr("marksheet.hod")}</span>
        </div>
      </div>
    </div>
  );
}
