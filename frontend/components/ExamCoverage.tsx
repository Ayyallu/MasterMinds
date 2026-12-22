"use client";

/* US-42: marks per Course Outcome and per Bloom's level of an approved exam's
   pinned questions, for accreditation (NBA/NAAC) reports. */
import { Table } from "./ui";
import { tr } from "@/lib/i18n";

type CoRow = { co_id: number | null; code: string | null; description: string; questions: number; marks: number; percent: number };
type BloomRow = { level: string | null; label: string; questions: number; marks: number; percent: number };
export type Coverage = { exam_id: number; total_marks: number; questions: number; by_co: CoRow[]; by_bloom: BloomRow[] };

function Bar({ percent }: { percent: number }) {
  return (
    <div
      aria-hidden="true"
      style={{ height: 8, borderRadius: 4, background: "var(--grey-100)", minWidth: 80, overflow: "hidden" }}
    >
      <div style={{ width: `${Math.min(100, percent)}%`, height: "100%", background: "var(--indigo-500)" }} />
    </div>
  );
}

export function ExamCoverage({ coverage }: { coverage: Coverage }) {
  if (coverage.questions === 0) return null;
  return (
    <div className="stack gap-4" data-testid="exam-coverage">
      <h3 className="strong" style={{ margin: 0, fontSize: "1rem" }}>
        {tr("examCoverage.coverageMarks", { total_marks: coverage.total_marks })}
      </h3>
      <div className="grid gap-4" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))" }}>
        <div className="stack gap-2">
          <h4 style={{ margin: 0, fontSize: "0.95rem" }}>{tr("examCoverage.byCourseOutcome")}</h4>
          <Table columns={[tr("examCoverage.outcome"), tr("examCoverage.questions"), tr("examCoverage.marks"), tr("examCoverage.share")]}>
            {coverage.by_co.map((r) => (
              <tr key={r.co_id ?? "none"}>
                <td title={r.description}>{r.code ?? <span className="muted">{tr("examCoverage.notTagged")}</span>}</td>
                <td>{r.questions}</td>
                <td>{r.marks}</td>
                <td>
                  <div className="row gap-2">
                    <Bar percent={r.percent} />
                    <span className="text-sm">{r.percent}%</span>
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        </div>
        <div className="stack gap-2">
          <h4 style={{ margin: 0, fontSize: "0.95rem" }}>{tr("examCoverage.byBloomsLevel")}</h4>
          <Table columns={[tr("examCoverage.level"), tr("examCoverage.questions"), tr("examCoverage.marks"), tr("examCoverage.share")]}>
            {coverage.by_bloom.map((r) => (
              <tr key={r.level ?? "none"}>
                <td>{r.level ? r.label : <span className="muted">{r.label}</span>}</td>
                <td>{r.questions}</td>
                <td>{r.marks}</td>
                <td>
                  <div className="row gap-2">
                    <Bar percent={r.percent} />
                    <span className="text-sm">{r.percent}%</span>
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        </div>
      </div>
    </div>
  );
}
