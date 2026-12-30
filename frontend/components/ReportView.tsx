"use client";

import { Badge, Button, Card, Stat, StatusBadge, Table } from "./ui";
import { Icon } from "./icons";
import { tr } from "@/lib/i18n";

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
  /** US-18: present (with per-row counts) only for College Admins. */
  integrity_visible?: boolean;
  /** Gap #8: true once the exam has closed (absentees are then "absent"). */
  held?: boolean;
  /** Students the exam is aimed at, including those who never started. */
  expected?: number;
  absentees?: Absentee[];
  /** US-11: short-answer and essay answers still to mark, and whether the paper has any. */
  needs_marking?: number;
  has_descriptive?: boolean;
};

export type Absentee = { student_user_id: number; student_name?: string | null; register_number?: string | null };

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
    /** US-18: tab-leaving events on this attempt (College Admins only). */
    integrity_events?: number;
    /** US-11: written answers of this attempt still to mark (its score is provisional). */
    needs_marking?: number;
};

const BANDS = ["0–19%", "20–39%", "40–59%", "60–79%", "80–100%"];

/** Renders an exam report: summary stats, score bands and per-student rows. */
export function ReportView({
  report,
  onCorrect,
  onHistory,
  onIntegrity,
}: {
  report: ExamReport;
  /** Shown only to Institution Admins: opens the score correction dialog for a scored row. */
  onCorrect?: (row: ReportRow) => void;
  /** Opens the score history for a scored row. */
  onHistory?: (row: ReportRow) => void;
  /** Opens the integrity timeline for an attempt (College Admins). */
  onIntegrity?: (row: ReportRow) => void;
}) {
  const showIntegrity = Boolean(report.integrity_visible && onIntegrity);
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
        <Stat label={tr("reportView.participants")} value={report.participants} icon={<Icon.Users size={18} />} />
        <Stat label={tr("reportView.completed")} value={report.completed} icon={<Icon.ClipboardCheck size={18} />} foot={tr("reportView.completion", { completionRate })} />
        {report.absentees && (
          <Stat
            label={report.held ? tr("reportView.absent") : tr("reportView.notStarted")}
            value={report.absentees.length}
            icon={<Icon.Users size={18} />}
            foot={tr("reportView.ofExpected", { n: report.expected ?? report.participants })}
          />
        )}
        {report.has_descriptive && (
          <Stat
            label={tr("descriptive.needsMarking")}
            value={report.needs_marking ?? 0}
            icon={<Icon.ClipboardCheck size={18} />}
            foot={tr("descriptive.answersToMark")}
          />
        )}
        <Stat label={tr("reportView.averageScore")} value={average != null ? `${average}%` : "—"} icon={<Icon.Chart size={18} />} foot={tr("reportView.scored", { length: scored.length })} />
      </div>

      <Card>
        <div className="row between" style={{ marginBottom: "var(--s-4)" }}>
          <span className="card-title">{tr("reportView.scoreDistribution")}</span>
          <Badge tone="accent">{tr("reportView.studentsPerBand")}</Badge>
        </div>
        {scored.length === 0 ? (
          <p className="muted text-sm">{tr("reportView.noScoredAttemptsToChart")}</p>
        ) : (
          <div
            role="img"
            aria-label={tr("reportView.scoreDistribution2", { v: BANDS.map((b, i) => `${b}: ${bands[i]}`).join(", ") })}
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
          <span className="card-title">{tr("reportView.perStudentResults")}</span>
        </div>
        {report.rows.length === 0 ? (
          <p className="muted text-sm card-pad">{tr("reportView.noParticipantsYet")}</p>
        ) : (
          <Table
            columns={[
              tr("reportView.student"),
              tr("reportView.registerNo"),
              tr("reportView.attempt"),
              tr("reportView.status"),
              tr("reportView.awarded"),
              tr("reportView.total"),
              "%",
              ...(showIntegrity ? [tr("reportView.integrity")] : []),
              ...(hasActions ? [tr("reportView.actions")] : []),
            ]}
          >
            {report.rows.map((r, i) => {
              const pct =
                r.awarded_marks != null && r.total_marks
                  ? Math.round((r.awarded_marks / r.total_marks) * 100)
                  : null;
              return (
                <tr key={`${r.student_user_id}-${r.attempt_no ?? i}`}>
                  <td className="strong">{r.student_name ?? tr("reportView.student2", { student_user_id: r.student_user_id })}</td>
                  <td className="mono">{r.register_number ?? "—"}</td>
                  <td className="tabular">{r.attempt_no ?? "—"}</td>
                  <td>
                    <StatusBadge status={r.status} />
                  </td>
                  <td className="tabular" style={{ whiteSpace: "nowrap" }}>
                    {r.awarded_marks ?? "—"}
                    {r.corrected && (
                      <span style={{ marginLeft: "var(--s-2)" }}>
                        <Badge tone="warning">{tr("reportView.corrected")}</Badge>
                      </span>
                    )}
                    {(r.needs_marking ?? 0) > 0 && (
                      <span style={{ marginLeft: "var(--s-2)" }}>
                        <Badge tone="warning">{tr("descriptive.needsMarkingCount", { n: r.needs_marking ?? 0 })}</Badge>
                      </span>
                    )}
                  </td>
                  <td className="tabular">{r.total_marks ?? "—"}</td>
                  <td className="tabular">{pct != null ? `${pct}%` : "—"}</td>
                  {showIntegrity && (
                    <td>
                      {r.attempt_id != null && (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => onIntegrity!(r)}
                        >
                          {(r.integrity_events ?? 0) > 0
                            ? <Badge tone="warning">{tr("reportView.integrityCount", { n: r.integrity_events ?? 0 })}</Badge>
                            : tr("reportView.integrityNone")}
                          <span className="sr-only">{`, ${tr("reportView.integrityFor", { v: r.student_name ?? `student ${r.student_user_id}` })}`}</span>
                        </Button>
                      )}
                    </td>
                  )}
                  {hasActions && (
                    <td style={{ whiteSpace: "nowrap" }}>
                      {r.attempt_id != null && r.awarded_marks != null && (
                        <div className="row gap-2">
                          {onCorrect && (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => onCorrect(r)}
                              aria-label={tr("reportView.correctScoreFor", { v: r.student_name ?? `student ${r.student_user_id}` })}
                            >
                              {tr("reportView.correctScore")}
                            </Button>
                          )}
                          {onHistory && (
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => onHistory(r)}
                              aria-label={tr("reportView.scoreHistoryFor", { v: r.student_name ?? `student ${r.student_user_id}` })}
                            >
                              {tr("reportView.history")}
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

      {report.absentees && report.absentees.length > 0 && (
        <Card pad={false}>
          <div className="card-header">
            <span className="card-title">
              {report.held ? tr("reportView.absentStudents") : tr("reportView.notStartedStudents")}
            </span>
            <Badge tone={report.held ? "danger" : "neutral"}>{report.absentees.length}</Badge>
          </div>
          <Table columns={[tr("reportView.student"), tr("reportView.registerNo")]}>
            {report.absentees.map((a) => (
              <tr key={a.student_user_id}>
                <td className="strong">{a.student_name ?? tr("reportView.student2", { student_user_id: a.student_user_id })}</td>
                <td className="mono">{a.register_number ?? "—"}</td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
    </div>
  );
}
