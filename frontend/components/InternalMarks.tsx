"use client";

/* US-35: internal assessment marks for one course offering, computed from
   each held exam's marks and weightage. Faculty of the offering, the HoD of
   its department and College Admins can view and export it. */
import { useState } from "react";
import { API_BASE_URL, api, getToken } from "@/lib/api";
import { Icon } from "@/components/icons";
import { Alert, AsyncView, Badge, Button, Card, CardHeader, Table, useAsync, useToast } from "@/components/ui";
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
  course_code: string | null;
  internal_max: string;
  exams: Column[];
  not_counted: { exam_id: number; title: string; exam_type: string | null; status: string; reason: string }[];
  rows: Row[];
};

export function InternalMarks({ institutionId, offeringId }: { institutionId: number; offeringId: number }) {
  const path = `/institutions/${institutionId}/offerings/${offeringId}/internal-marks`;
  const toast = useToast();
  const sheet = useAsync<Sheet>(() => api(path), [path]);
  const [exporting, setExporting] = useState(false);

  async function exportCsv() {
    setExporting(true);
    try {
      const resp = await fetch(`${API_BASE_URL}${path}.csv`, { headers: { Authorization: `Bearer ${getToken() ?? ""}` } });
      if (!resp.ok) throw new Error(tr("internalMarks.exportFailed", { status: resp.status }));
      const url = URL.createObjectURL(await resp.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = `internal-marks-${sheet.data?.course_code ?? "course"}-${offeringId}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("internalMarks.exportFailed2"), "error");
    } finally {
      setExporting(false);
    }
  }

  return (
    <Card pad={false}>
      <CardHeader
        title={tr("internalMarks.internalMarks")}
        action={
          <div className="row gap-2">
            {/* US-107: printable sheet with the same numbers. */}
            <a className="btn btn-secondary btn-sm" href={`/admin/courses/marksheet?offering=${offeringId}`}>
              {tr("marksheet.open")}
            </a>
            <Button size="sm" variant="secondary" icon={<Icon.Upload size={14} />} onClick={() => void exportCsv()} loading={exporting} disabled={!sheet.data}>
              {tr("internalMarks.exportCsv")}
            </Button>
          </div>
        }
      />
      <div className="card-pad stack gap-3">
        <AsyncView state={sheet}>
          {(s) => (
            <>
              <p className="muted text-sm" style={{ margin: 0 }}>
                {tr("internalMarks.eachExamCountsAsMarks", { internal_max: s.internal_max })}
              </p>
              {s.not_counted.length > 0 && (
                <Alert tone="info">
                  {tr("internalMarks.notCountedYet", { v: s.not_counted.map((n) => `${n.exam_type ? `${n.exam_type} ` : ""}${n.title} (${n.reason.toLowerCase()})`).join("; ") })}
                </Alert>
              )}
              {s.rows.some((r) => r.exams.some((c) => c.supplementary)) && (
                <p className="muted text-sm" style={{ margin: 0 }}>{tr("internalMarks.supplementaryCounts")}</p>
              )}
              {s.rows.length === 0 ? (
                <p className="muted text-sm">{tr("internalMarks.noStudentsAreRegisteredIn")}</p>
              ) : (
                <div style={{ overflowX: "auto" }}>
                  <Table
                    columns={[
                      tr("internalMarks.rollNo"),
                      tr("internalMarks.name"),
                      ...s.exams.map((e) => `${e.exam_type} (/${e.out_of}, weight ${e.weightage})`),
                      tr("internalMarks.internal", { internal_max: s.internal_max }),
                    ]}
                  >
                    {s.rows.map((r) => (
                      <tr key={r.student_user_id}>
                        <td className="mono">{r.roll_number ?? "—"}</td>
                        <td>{r.full_name}</td>
                        {r.exams.map((c) => (
                          <td key={c.exam_id}>
                            {c.state === "scored" ? (
                              <span>
                                {c.marks} <span className="muted text-sm">→ {c.weighted}</span>
                                {c.supplementary && (
                                  <>
                                    {" "}
                                    <span title={tr("internalMarks.supplementaryResult", { title: c.supplementary.title, out_of: c.supplementary.out_of })}>
                                      <Badge tone="info">{tr("internalMarks.supplementary")}</Badge>
                                    </span>
                                  </>
                                )}
                              </span>
                            ) : (
                              <Badge tone={c.state === "absent" ? "danger" : "warning"}>{c.state === "absent" ? tr("internalMarks.absent") : tr("internalMarks.notScored")}</Badge>
                            )}
                          </td>
                        ))}
                        <td>
                          <span className="strong">{r.internal_total}</span>
                          {!r.complete && (
                            <>
                              {" "}
                              <Badge tone="warning">{tr("internalMarks.incomplete")}</Badge>
                            </>
                          )}
                        </td>
                      </tr>
                    ))}
                  </Table>
                </div>
              )}
            </>
          )}
        </AsyncView>
      </div>
    </Card>
  );
}
