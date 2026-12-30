"use client";

/* US-107: a printable internal marks sheet for one course offering, with the
   college's name and logo. The numbers are the same as the internal marks
   CSV. The browser's print dialog prints it or saves it as PDF; the app shell
   is hidden when printing (globals.css @media print). */
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { useLogoUrl } from "@/components/Institution";
import { Alert, Button, Card, Spinner, ScrollBox } from "@/components/ui";
import { tr } from "@/lib/i18n";

type Column = { exam_id: number; title: string; exam_type: string; weightage: string; out_of: number; status: string };
type Cell = {
  exam_id: number;
  state: "scored" | "absent" | "not_scored";
  marks: number | null;
  weighted: string;
  // US-108: set when the better supplementary result counts in this exam's place.
  supplementary?: { exam_id: number; title: string; out_of: number };
};
type Row = { student_user_id: number; roll_number: string | null; full_name: string; exams: Cell[]; internal_total: string; complete: boolean };
type Sheet = {
  offering_id: number;
  offering_name: string;
  course_code: string | null;
  course_name: string | null;
  internal_max: string;
  exams: Column[];
  not_counted: { exam_id: number; title: string; exam_type: string | null; status: string; reason: string }[];
  rows: Row[];
  college_name: string | null;
  has_logo: boolean;
  logo_updated_at: string | null;
  department_name: string | null;
  term_name: string | null;
  sections: string[];
  faculty: string[];
  printed_at: string;
  time_zone: string;
  provisional: boolean;
};

function printedOn(iso: string, zone: string): string {
  try {
    return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: zone || "UTC" }).format(new Date(iso));
  } catch {
    return iso.slice(0, 10);
  }
}

export default function InternalMarksSheetPage() {
  const me = useMe();
  const institutionId = me.active_institution_id;
  const [offeringId, setOfferingId] = useState<number | null>(null);
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [error, setError] = useState<string | null>(null);
  const logo = useLogoUrl(institutionId ?? undefined, sheet?.has_logo ?? false, sheet?.logo_updated_at);

  useEffect(() => {
    const raw = new URLSearchParams(window.location.search).get("offering");
    setOfferingId(raw && /^\d+$/.test(raw) ? Number(raw) : null);
  }, []);

  useEffect(() => {
    if (!institutionId || offeringId == null) return;
    api<Sheet>(`/institutions/${institutionId}/offerings/${offeringId}/internal-marks/sheet`)
      .then(setSheet)
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, [institutionId, offeringId]);

  if (offeringId == null) {
    return <Card><p className="muted">{tr("internalSheet.noOffering")}</p></Card>;
  }
  if (error) return <Alert tone="error">{error}</Alert>;
  if (!sheet) return <div className="row gap-3 muted"><Spinner /></div>;

  const course = [sheet.course_code, sheet.course_name].filter(Boolean).join(" ");
  const cell = (c: Cell) =>
    c.state === "scored" ? (
      <>
        {c.weighted}
        {c.supplementary && (
          <>
            {" "}
            <span title={tr("internalMarks.supplementaryResult", { title: c.supplementary.title, out_of: c.supplementary.out_of })}>
              {tr("internalSheet.supplementaryShort")}
            </span>
          </>
        )}
      </>
    ) : c.state === "absent" ? tr("marksheet.absentShort") : tr("marksheet.notScored");
  // US-108: the supplementary exams whose result counts in some cell, for the footnote.
  const supplementaryTitles = [...new Set(sheet.rows.flatMap((r) => r.exams.flatMap((c) => (c.supplementary ? [c.supplementary.title] : []))))];

  return (
    <div className="marksheet">
      <div className="row gap-3 no-print" style={{ marginBottom: "var(--s-5)" }}>
        <a className="btn btn-ghost" href={`/admin/courses?offering=${offeringId}`}>{tr("internalSheet.back")}</a>
        <Button onClick={() => window.print()}>{tr("marksheet.print")}</Button>
      </div>
      <div className="marksheet-sheet">
        {logo && (
          // eslint-disable-next-line @next/next/no-img-element
          <img className="marksheet-logo" src={logo} alt={tr("institution.logo", { name: sheet.college_name ?? "" })} />
        )}
        {sheet.college_name && <h1 className="marksheet-college">{sheet.college_name}</h1>}
        <h2 className="marksheet-title">{tr("internalSheet.title")}</h2>
        {sheet.provisional && (
          <>
            <p className="marksheet-provisional">{tr("internalSheet.provisional")}</p>
            <p className="marksheet-note">{tr("internalSheet.provisionalWhy")}</p>
          </>
        )}
        <dl className="marksheet-meta">
          {course && <div><dt>{tr("marksheet.course")}</dt><dd>{course}</dd></div>}
          <div><dt>{tr("marksheet.section")}</dt><dd>{sheet.offering_name}</dd></div>
          {sheet.term_name && <div><dt>{tr("internalSheet.term")}</dt><dd>{sheet.term_name}</dd></div>}
          {sheet.sections.length > 0 && <div><dt>{tr("internalSheet.sections")}</dt><dd>{sheet.sections.join(", ")}</dd></div>}
          {sheet.department_name && <div><dt>{tr("internalSheet.department")}</dt><dd>{sheet.department_name}</dd></div>}
          {sheet.faculty.length > 0 && <div><dt>{tr("internalSheet.faculty")}</dt><dd>{sheet.faculty.join(", ")}</dd></div>}
          <div><dt>{tr("internalSheet.maxMarks")}</dt><dd>{sheet.internal_max}</dd></div>
          <div><dt>{tr("internalSheet.printedOn")}</dt><dd>{printedOn(sheet.printed_at, sheet.time_zone)}</dd></div>
        </dl>
        {sheet.rows.length === 0 ? (
          <p>{tr("internalMarks.noStudentsAreRegisteredIn")}</p>
        ) : (
          <ScrollBox className="marksheet-scroll">
          <table className="marksheet-table">
            <thead>
              <tr>
                <th>{tr("marksheet.sno")}</th>
                <th>{tr("marksheet.rollNo")}</th>
                <th>{tr("marksheet.name")}</th>
                {sheet.exams.map((e) => (
                  <th key={e.exam_id}>{tr("internalSheet.examColumn", { exam: `${e.exam_type} ${e.title}`, weightage: e.weightage })}</th>
                ))}
                <th>{tr("internalSheet.total", { internal_max: sheet.internal_max })}</th>
              </tr>
            </thead>
            <tbody>
              {sheet.rows.map((r, i) => (
                <tr key={r.student_user_id}>
                  <td className="tabular">{i + 1}</td>
                  <td className="mono">{r.roll_number ?? "-"}</td>
                  <td>{r.full_name}</td>
                  {r.exams.map((c) => <td key={c.exam_id} className="tabular">{cell(c)}</td>)}
                  <td className="tabular strong">{r.internal_total}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </ScrollBox>
        )}
        <p className="marksheet-summary">{tr("internalSheet.legend")}</p>
        {supplementaryTitles.length > 0 && (
          <p className="marksheet-summary">{tr("internalSheet.supplementaryNote", { v: supplementaryTitles.join("; ") })}</p>
        )}
        {sheet.not_counted.length > 0 && (
          <p className="marksheet-summary">
            {tr("internalMarks.notCountedYet", { v: sheet.not_counted.map((n) => `${n.exam_type ? `${n.exam_type} ` : ""}${n.title} (${n.reason.toLowerCase()})`).join("; ") })}
          </p>
        )}
        <div className="marksheet-signs">
          <span>{tr("internalSheet.facultySign")}</span>
          <span>{tr("marksheet.hod")}</span>
        </div>
      </div>
    </div>
  );
}
