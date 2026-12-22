"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "@/components/icons";
import type { InstitutionProfile } from "@/components/Institution";
import { Alert, Button, Card, CardHeader, Field, PageHeader, Stat, Table, Textarea, useAsync, useToast } from "@/components/ui";
import { tr } from "@/lib/i18n";

type Kind = "students" | "staff";
type Report = {
  kind: Kind;
  committed: boolean;
  total_rows: number;
  valid_rows: number;
  error_rows: number;
  created: number;
  updated: number;
  errors: { row: number; message: string }[];
  emails_sent: number;
  emails_not_sent: number;
};

const COLUMNS: Record<Kind, { hint: string; sample: string }> = {
  students: {
    get hint() {
    return tr("adminInstitutionsInstitutionIdImport.columnsRollNumberFullName");
  },
    sample: "roll_number,full_name,email,programme_code,batch,section,current_semester\n23CS001,Asha Rao,,BTCSE,2023-27,A,3",
  },
  staff: {
    get hint() {
    return tr("adminInstitutionsInstitutionIdImport.columnsFullNameEmailRole");
  },
    sample: "full_name,email,role,department\nDr. Rao,rao@abc.example.com,Faculty,CSE",
  },
};

const MAX_FILE_BYTES = 2_000_000;

/* US-45: the Super Admin bulk-imports students or staff into one college. */
export default function CollegeImportPage() {
  const params = useParams<{ institutionId: string }>();
  const id = Number(params.institutionId);
  const toast = useToast();
  const college = useAsync<InstitutionProfile>(() => api<InstitutionProfile>(`/institutions/${id}/profile`), [id]);
  const [kind, setKind] = useState<Kind>("students");
  const [csv, setCsv] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function reset(next: string) {
    setCsv(next);
    setReport(null);
    setError(null);
  }

  async function readFile(file: File | undefined) {
    if (!file) return;
    if (file.size > MAX_FILE_BYTES) {
      setError(tr("adminInstitutionsInstitutionIdImport.theFileIsLargerThan"));
      return;
    }
    reset(await file.text());
  }

  async function run(commit: boolean) {
    setBusy(true);
    setError(null);
    try {
      const res = await api<Report>(`/admin/institutions/${id}/import`, { method: "POST", body: { kind, csv_text: csv, commit } });
      setReport(res);
      if (commit) {
        toast.push(tr("adminInstitutionsInstitutionIdImport.importedNewUpdatedWithErrors", { created: res.created, updated: res.updated, error_rows: res.error_rows }), res.error_rows ? "info" : "success");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminInstitutionsInstitutionIdImport.importFailed"));
    } finally {
      setBusy(false);
    }
  }

  const noun = kind === "students" ? "students" : "staff";
  return (
    <>
      <PageHeader
        title={college.data ? tr("adminInstitutionsInstitutionIdImport.importUsersInto", { name: college.data.name }) : tr("adminInstitutionsInstitutionIdImport.importUsers")}
        subtitle={tr("adminInstitutionsInstitutionIdImport.checkTheFileFirstNothing")}
        actions={
          <Link href="/admin/institutions" className="btn btn-secondary">
            {tr("adminInstitutionsInstitutionIdImport.backToInstitutions")}
          </Link>
        }
      />
      {college.error && <Alert tone="error">{college.error}</Alert>}
      <Card pad={false}>
        <CardHeader title={tr("adminInstitutionsInstitutionIdImport.csvFile")} />
        <div className="card-pad stack gap-4">
          <div className="row gap-4 wrap" role="radiogroup" aria-label={tr("adminInstitutionsInstitutionIdImport.whoIsInTheFile")}>
            {(["students", "staff"] as Kind[]).map((k) => (
              <label key={k} className="row gap-2 text-sm">
                <input
                  type="radio"
                  name="kind"
                  checked={kind === k}
                  onChange={() => {
                    setKind(k);
                    setReport(null);
                  }}
                />{" "}
                {k === "students" ? tr("adminInstitutionsInstitutionIdImport.students") : tr("adminInstitutionsInstitutionIdImport.staffFacultyAndCollegeAdmins")}
              </label>
            ))}
          </div>
          <Field label={tr("adminInstitutionsInstitutionIdImport.uploadACsvFile")} htmlFor="import-file">
            <input id="import-file" type="file" accept=".csv,text/csv" onChange={(e) => void readFile(e.target.files?.[0])} />
          </Field>
          <Field label={tr("adminInstitutionsInstitutionIdImport.csvContent")} htmlFor="import-csv" hint={COLUMNS[kind].hint}>
            <Textarea
              id="import-csv"
              value={csv}
              onChange={(e) => reset(e.target.value)}
              style={{ minHeight: 160, fontFamily: "var(--font-mono)", fontSize: "var(--text-sm)" }}
              placeholder={COLUMNS[kind].sample}
            />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <div className="row gap-3 wrap">
            <Button variant="secondary" onClick={() => void run(false)} loading={busy} disabled={!csv.trim()} icon={<Icon.Search size={16} />}>
              {tr("adminInstitutionsInstitutionIdImport.checkFile")}
            </Button>
            <Button
              onClick={() => void run(true)}
              loading={busy}
              disabled={!report || report.committed || report.valid_rows === 0}
              icon={<Icon.Upload size={16} />}
            >
              {report && report.error_rows > 0 ? tr("adminInstitutionsInstitutionIdImport.importValidRowS", { valid_rows: report.valid_rows }) : tr("adminInstitutionsInstitutionIdImport.import")}
            </Button>
          </div>
        </div>
      </Card>

      {report && (
        <Card pad={false}>
          <CardHeader title={report.committed ? tr("adminInstitutionsInstitutionIdImport.importSaved") : tr("adminInstitutionsInstitutionIdImport.previewNothingSavedYet")} />
          <div className="card-pad stack gap-4">
            <div className="grid grid-stats">
              <Stat label={tr("adminInstitutionsInstitutionIdImport.new", { noun })} value={report.created} icon={<Icon.User size={18} />} />
              <Stat label={tr("adminInstitutionsInstitutionIdImport.updated")} value={report.updated} icon={<Icon.CheckCircle size={18} />} />
              <Stat label={tr("adminInstitutionsInstitutionIdImport.rejectedRows")} value={report.error_rows} icon={<Icon.AlertCircle size={18} />} />
            </div>
            {report.committed && report.kind === "staff" && report.emails_not_sent > 0 && (
              <Alert tone="warning">
                {tr("adminInstitutionsInstitutionIdImport.newStaffMemberSDid", { emails_not_sent: report.emails_not_sent })}
              </Alert>
            )}
            {report.committed && report.kind === "students" && report.created > 0 && (
              <Alert tone="info">{tr("adminInstitutionsInstitutionIdImport.newStudentsSetTheirPassword")}</Alert>
            )}
            {!report.committed && report.error_rows > 0 && (
              <Alert tone="warning">{tr("adminInstitutionsInstitutionIdImport.rejectedRowsAreSkippedFix")}</Alert>
            )}
            {report.errors.length > 0 && (
              <Table columns={[tr("adminInstitutionsInstitutionIdImport.row"), tr("adminInstitutionsInstitutionIdImport.reason")]}>
                {report.errors.map((er, i) => (
                  <tr key={i}>
                    <td className="mono">#{er.row}</td>
                    <td style={{ color: "var(--danger-700)" }}>{er.message}</td>
                  </tr>
                ))}
              </Table>
            )}
          </div>
        </Card>
      )}
    </>
  );
}
