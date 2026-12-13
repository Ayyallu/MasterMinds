"use client";

import { Badge, Button, Card, Stat, StatusBadge, Table } from "./ui";
import { Icon } from "./icons";

export type ExamReport = {
  exam_id: number;
  exam_title?: string;
  exam_status?: string;
  results_published?: boolean;
  participants: number;
  completed: number;
  /** Awarded marks of each scored attempt. */
  score_distribution: number[];
  rows: ReportRow[];
};

export type ReportRow = {
    attempt_id?: number;
    /** True once an Institution Admin has manually corrected this attempt's score. */
    corrected?: boolean;
    student_user_id: number;
    student_name?: string;
    register_number?: string | null;
    attempt_no?: number;
    status: string;
    awarded_marks: number | null;
    total_marks: number | null;
};

const BANDS = ["0–19%", "20–39%", "40–59%", "60–79%", "80–100%"];

/** Renders an exam report: summary stats, score bands and per-student rows. */
export function ReportView({
  report,
  onCorrect,
  onHistory,
}: {
  report: ExamReport;
  /** Shown only to Institution Admins: opens the score correction dialog for a scored row. */
  onCorrect?: (row: ReportRow) => void;
  /** Opens the score history for a scored row. */
  onHistory?: (row: ReportRow) => void;
}) {
  const hasActions = Boolean(onCorrect || onHistory);
  const scored = report.rows.filter((r) => r.awarded_marks != null && r.total_marks);
  const bands = BANDS.map(() => 0);
  for (const r of scored) {
    const pct = (r.awarded_marks! / r.total_marks!) * 100;
    bands[Math.min(4, Math.floor(pct / 20))] += 1;
  }
  const maxBar = Math.max(1, ...bands);
  const completionRate =
    report.participants > 0 ? Math.round((report.completed / report.participants) * 100) : 0;
  const average =
    scored.length > 0
      ? Math.round((scored.reduce((n, r) => n + r.awarded_marks! / r.total_marks!, 0) / scored.length) * 100)
      : null;

  return (
    <div className="stack gap-6">
      {report.exam_title && <h2 style={{ margin: 0 }}>{report.exam_title}</h2>}
      <div className="grid grid-stats">
        <Stat label="Participants" value={report.participants} icon={<Icon.Users size={18} />} />
        <Stat label="Completed" value={report.completed} icon={<Icon.ClipboardCheck size={18} />} foot={`${completionRate}% completion`} />
        <Stat label="Average score" value={average != null ? `${average}%` : "—"} icon={<Icon.Chart size={18} />} foot={`${scored.length} scored`} />
      </div>

      <Card>
        <div className="row between" style={{ marginBottom: "var(--s-4)" }}>
          <span className="card-title">Score distribution</span>
          <Badge tone="accent">students per band</Badge>
        </div>
        {scored.length === 0 ? (
          <p className="muted text-sm">No scored attempts to chart yet. Use “Score attempts” first.</p>
        ) : (
          <div
            role="img"
            aria-label={`Score distribution: ${BANDS.map((b, i) => `${b}: ${bands[i]}`).join(", ")}`}
            style={{ display: "grid", gridTemplateColumns: `repeat(${BANDS.length}, 1fr)`, alignItems: "end", gap: "var(--s-2)", height: 200 }}
          >
            {bands.map((count, i) => (
              <div key={i} className="stack gap-2" style={{ justifyContent: "flex-end", height: "100%" }}>
                <span className="text-xs tabular" style={{ textAlign: "center" }}>{count}</span>
                <div style={{ display: "grid", alignItems: "end", height: "100%" }}>
                  <div
                    title={`${BANDS[i]}: ${count}`}
                    style={{
                      height: `${(count / maxBar) * 100}%`,
                      minHeight: count > 0 ? 4 : 0,
                      background: "linear-gradient(180deg, var(--indigo-500), var(--navy-600))",
                      borderRadius: "var(--r-xs) var(--r-xs) 0 0",
                      transition: "height var(--dur) var(--ease)",
                    }}
                  />
                </div>
                <span className="text-xs muted" style={{ textAlign: "center" }}>{BANDS[i]}</span>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card pad={false}>
        <div className="card-header">
          <span className="card-title">Per-student results</span>
        </div>
        {report.rows.length === 0 ? (
          <p className="muted text-sm card-pad">No participants yet.</p>
        ) : (
          <Table
            columns={[
              "Student",
              "Register no.",
              "Attempt",
              "Status",
              "Awarded",
              "Total",
              "%",
              ...(hasActions ? ["Actions"] : []),
            ]}
          >
            {report.rows.map((r, i) => {
              const pct =
                r.awarded_marks != null && r.total_marks
                  ? Math.round((r.awarded_marks / r.total_marks) * 100)
                  : null;
              return (
                <tr key={`${r.student_user_id}-${r.attempt_no ?? i}`}>
                  <td className="strong">{r.student_name ?? `Student ${r.student_user_id}`}</td>
                  <td className="mono">{r.register_number ?? "—"}</td>
                  <td className="tabular">{r.attempt_no ?? "—"}</td>
                  <td>
                    <StatusBadge status={r.status} />
                  </td>
                  <td className="tabular" style={{ whiteSpace: "nowrap" }}>
                    {r.awarded_marks ?? "—"}
                    {r.corrected && (
                      <span style={{ marginLeft: "var(--s-2)" }}>
                        <Badge tone="warning">Corrected</Badge>
                      </span>
                    )}
                  </td>
                  <td className="tabular">{r.total_marks ?? "—"}</td>
                  <td className="tabular">{pct != null ? `${pct}%` : "—"}</td>
                  {hasActions && (
                    <td style={{ whiteSpace: "nowrap" }}>
                      {r.attempt_id != null && r.awarded_marks != null && (
                        <div className="row gap-2">
                          {onCorrect && (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => onCorrect(r)}
                              aria-label={`Correct score for ${r.student_name ?? `student ${r.student_user_id}`}`}
                            >
                              Correct score
                            </Button>
                          )}
                          {onHistory && (
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => onHistory(r)}
                              aria-label={`Score history for ${r.student_name ?? `student ${r.student_user_id}`}`}
                            >
                              History
                            </Button>
                          )}
                        </div>
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
          </Table>
        )}
      </Card>
    </div>
  );
}
