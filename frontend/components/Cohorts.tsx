"use client";

/* US-30: batches and sections (Academic structure) and student records with
   CSV import (People). */

import { useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "@/components/icons";
import {
  Alert,
  AsyncView,
  Badge,
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  EmptyState,
  Field,
  Input,
  Select,
  Stat,
  Table,
  Textarea,
  useAsync,
  useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";

type Programme = { id: number; name: string; code: string; semesters: number; is_legacy: boolean };
type SectionRow = { id: number; name: string; student_count: number };
export type BatchRow = {
  id: number;
  programme_id: number;
  programme_name: string;
  programme_code: string | null;
  programme_semesters: number;
  is_legacy: boolean;
  name: string;
  start_year: number | null;
  end_year: number | null;
  current_semester: number | null;
  student_count: number;
  sections: SectionRow[];
};

const msg = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);
const none = <span className="faint">—</span>;

export function BatchesPanel({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const toast = useToast();
  const programmes = useAsync<Programme[]>(() => api(`${base}/programmes`), [base]);
  const [programmeFilter, setProgrammeFilter] = useState("");
  const batches = useAsync<BatchRow[]>(
    () => api(`${base}/batches${programmeFilter ? `?programme_id=${programmeFilter}` : ""}`),
    [base, programmeFilter],
  );
  const choices = (programmes.data ?? []).filter((p) => !p.is_legacy);

  const [form, setForm] = useState({ programme_id: "", name: "", start_year: "", end_year: "", current_semester: "1", sections: "A, B" });
  const [creating, setCreating] = useState(false);
  const [promoting, setPromoting] = useState<BatchRow | null>(null);
  const [deleting, setDeleting] = useState<BatchRow | null>(null);
  const [busy, setBusy] = useState(false);
  const [newSection, setNewSection] = useState<Record<number, string>>({});

  const chosen = choices.find((p) => String(p.id) === form.programme_id);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setCreating(true);
    try {
      await api(`${base}/batches`, {
        method: "POST",
        body: {
          programme_id: Number(form.programme_id),
          name: form.name.trim(),
          start_year: form.start_year ? Number(form.start_year) : null,
          end_year: form.end_year ? Number(form.end_year) : null,
          current_semester: Number(form.current_semester),
          sections: form.sections.split(",").map((s) => s.trim()).filter(Boolean),
        },
      });
      toast.push(tr("cohorts.batchCreated", { name: form.name.trim() }), "success");
      setForm((f) => ({ ...f, name: "", start_year: "", end_year: "" }));
      await batches.reload();
    } catch (err) {
      toast.push(msg(err, tr("cohorts.couldNotCreateTheBatch")), "error");
    } finally {
      setCreating(false);
    }
  }

  async function addSection(b: BatchRow) {
    const name = (newSection[b.id] ?? "").trim();
    if (!name) return;
    try {
      await api(`${base}/batches/${b.id}/sections`, { method: "POST", body: { name } });
      toast.push(tr("cohorts.sectionAddedTo", { name, name2: b.name }), "success");
      setNewSection((s) => ({ ...s, [b.id]: "" }));
      await batches.reload();
    } catch (err) {
      toast.push(msg(err, tr("cohorts.couldNotAddTheSection")), "error");
    }
  }

  async function removeSection(b: BatchRow, s: SectionRow) {
    try {
      await api(`${base}/batches/${b.id}/sections/${s.id}`, { method: "DELETE" });
      toast.push(tr("cohorts.sectionRemoved", { name: s.name }), "success");
      await batches.reload();
    } catch (err) {
      toast.push(msg(err, tr("cohorts.couldNotRemoveTheSection")), "error");
    }
  }

  async function promote() {
    if (!promoting) return;
    setBusy(true);
    try {
      const res = await api<{ to_semester: number; promoted: number; not_moved: number }>(
        `${base}/batches/${promoting.id}/promote`,
        { method: "POST", body: { from_semester: promoting.current_semester ?? 1 } },
      );
      toast.push(
        `${promoting.name} is now in semester ${res.to_semester}. ${res.promoted} student(s) moved` +
          (res.not_moved ? `, ${res.not_moved} kept their semester.` : "."),
        "success",
      );
      await batches.reload();
    } catch (err) {
      toast.push(msg(err, tr("cohorts.couldNotPromoteTheBatch")), "error");
    } finally {
      setBusy(false);
      setPromoting(null);
    }
  }

  async function removeBatch() {
    if (!deleting) return;
    setBusy(true);
    try {
      await api(`${base}/batches/${deleting.id}`, { method: "DELETE" });
      toast.push(tr("cohorts.batchDeleted", { name: deleting.name }), "success");
      await batches.reload();
    } catch (err) {
      toast.push(msg(err, tr("cohorts.couldNotDeleteTheBatch")), "error");
    } finally {
      setBusy(false);
      setDeleting(null);
    }
  }

  return (
    <div className="stack gap-4">
      <Card pad={false}>
        <CardHeader title={tr("cohorts.newBatch")} />
        {choices.length === 0 ? (
          <p className="muted card-pad">{tr("cohorts.createAProgrammeFirstProgrammes")}</p>
        ) : (
          <form onSubmit={create} className="card-pad row gap-3" style={{ flexWrap: "wrap", alignItems: "flex-end" }}>
            <Field label={tr("cohorts.programme")}>
              <Select required value={form.programme_id} onChange={set("programme_id")} aria-label={tr("cohorts.batchProgramme")}>
                <option value="">{tr("cohorts.select")}</option>
                {choices.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.code})
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={tr("cohorts.batchName")}>
              <Input required maxLength={64} value={form.name} onChange={set("name")} placeholder="e.g. 2023-27" aria-label={tr("cohorts.batchName")} style={{ maxWidth: 140 }} />
            </Field>
            <Field label={tr("cohorts.startYear")}>
              <Input type="number" min={1950} max={2200} value={form.start_year} onChange={set("start_year")} aria-label={tr("cohorts.startYear")} style={{ maxWidth: 110 }} />
            </Field>
            <Field label={tr("cohorts.endYear")}>
              <Input type="number" min={1950} max={2200} value={form.end_year} onChange={set("end_year")} aria-label={tr("cohorts.endYear")} style={{ maxWidth: 110 }} />
            </Field>
            <Field label={tr("cohorts.currentSemester")}>
              <Select value={form.current_semester} onChange={set("current_semester")} aria-label={tr("cohorts.currentSemester")}>
                {Array.from({ length: chosen?.semesters ?? 8 }, (_, i) => i + 1).map((n) => (
                  <option key={n} value={n}>
                    {tr("cohorts.semester", { n })}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={tr("cohorts.sections")} hint={tr("cohorts.commaSeparated")}>
              <Input value={form.sections} onChange={set("sections")} placeholder="A, B, C" aria-label={tr("cohorts.sections")} style={{ maxWidth: 160 }} />
            </Field>
            <Button type="submit" loading={creating} icon={<Icon.Plus size={14} />}>
              {tr("cohorts.createBatch")}
            </Button>
          </form>
        )}
      </Card>

      <Card pad={false}>
        <CardHeader
          title={tr("cohorts.batches")}
          action={
            <Select value={programmeFilter} onChange={(e) => setProgrammeFilter(e.target.value)} aria-label={tr("cohorts.filterByProgramme")}>
              <option value="">{tr("cohorts.allProgrammes")}</option>
              {(programmes.data ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          }
        />
        <AsyncView
          state={batches}
          isEmpty={(d) => d.length === 0}
          empty={
            <EmptyState icon={<Icon.Users size={24} />} title={tr("cohorts.noBatchesYet")}>
              {tr("cohorts.createABatchSuchAs")}
            </EmptyState>
          }
        >
          {(rows) => (
            <Table columns={[tr("cohorts.batch"), tr("cohorts.programme"), tr("cohorts.semester2"), tr("cohorts.students"), tr("cohorts.sections"), tr("cohorts.actions")]}>
              {rows.map((b) => (
                <tr key={b.id}>
                  <td className="strong">
                    {b.name}
                    {b.start_year && b.end_year ? <div className="faint text-sm">{b.start_year}–{b.end_year}</div> : null}
                  </td>
                  <td>
                    {b.is_legacy ? <Badge tone="neutral">{tr("cohorts.migrated")}</Badge> : `${b.programme_name}`}
                  </td>
                  <td>{b.current_semester ? tr("cohorts.of", { current_semester: b.current_semester, programme_semesters: b.programme_semesters }) : none}</td>
                  <td>{b.student_count}</td>
                  <td>
                    <div className="row gap-2" style={{ flexWrap: "wrap" }}>
                      {b.sections.map((s) => (
                        <span key={s.id} className="row gap-1">
                          <Badge tone="neutral">
                            {s.name} · {s.student_count}
                          </Badge>
                          {!b.is_legacy && s.student_count === 0 && (
                            <button
                              type="button"
                              className="faint text-sm"
                              onClick={() => void removeSection(b, s)}
                              aria-label={tr("cohorts.removeSectionFrom", { name: s.name, name2: b.name })}
                              style={{ background: "none", border: 0, cursor: "pointer" }}
                            >
                              ×
                            </button>
                          )}
                        </span>
                      ))}
                      {!b.is_legacy && (
                        <span className="row gap-1">
                          <Input
                            value={newSection[b.id] ?? ""}
                            onChange={(e) => setNewSection((s) => ({ ...s, [b.id]: e.target.value }))}
                            placeholder={tr("cohorts.new")}
                            aria-label={tr("cohorts.newSectionFor", { name: b.name })}
                            style={{ width: 70 }}
                          />
                          <Button size="sm" variant="secondary" onClick={() => void addSection(b)} aria-label={tr("cohorts.addSectionTo", { name: b.name })}>
                            {tr("cohorts.add")}
                          </Button>
                        </span>
                      )}
                    </div>
                  </td>
                  <td>
                    {b.is_legacy ? (
                      <span className="faint text-sm">{tr("cohorts.holdsMigratedData")}</span>
                    ) : (
                      <div className="row gap-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={(b.current_semester ?? 1) >= b.programme_semesters}
                          onClick={() => setPromoting(b)}
                          aria-label={tr("cohorts.promote2", { name: b.name })}
                        >
                          {tr("cohorts.promote")}
                        </Button>
                        <Button size="sm" variant="danger" icon={<Icon.Trash size={14} />} onClick={() => setDeleting(b)} aria-label={tr("cohorts.deleteBatch", { name: b.name })}>
                          {tr("cohorts.delete")}
                        </Button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </AsyncView>
      </Card>

      <ConfirmDialog
        open={promoting !== null}
        onClose={() => setPromoting(null)}
        onConfirm={() => void promote()}
        loading={busy}
        title={tr("cohorts.promoteBatch")}
        message={
          promoting
            ? tr("cohorts.moveFromSemesterToSemester", { name: promoting.name, v: promoting.current_semester ?? 1, v2: (promoting.current_semester ?? 1) + 1 }) +
              tr("cohorts.studentsInThatSemesterMove")
            : ""
        }
        confirmLabel={tr("cohorts.promote")}
      />
      <ConfirmDialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        onConfirm={() => void removeBatch()}
        loading={busy}
        title={tr("cohorts.deleteBatch2")}
        message={deleting ? tr("cohorts.deleteBatchAndItsEmpty", { name: deleting.name }) : ""}
        confirmLabel={tr("cohorts.delete")}
        tone="danger"
      />
    </div>
  );
}

type Student = {
  user_id: number;
  roll_number: string | null;
  full_name: string;
  email: string | null;
  status: string;
  programme_code: string | null;
  programme_name: string | null;
  batch_id: number | null;
  batch: string | null;
  section_id: number | null;
  section: string | null;
  current_semester: number | null;
};
type StudentPage = { items: Student[]; total: number; page: number; page_size: number };
type ImportResult = {
  import_id: number;
  status: string;
  committed: boolean;
  total_rows: number;
  valid_rows: number;
  error_rows: number;
  created: number;
  updated: number;
  errors: { row: number; message: string }[];
};

const SAMPLE =
  "roll_number,full_name,email,programme_code,batch,section,current_semester\n" +
  "23CS001,Asha Rao,asha@student.example.com,BTCSE,2023-27,A,4";

export function StudentRecords({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const toast = useToast();
  const batches = useAsync<BatchRow[]>(() => api(`${base}/batches`), [base]);
  const [filters, setFilters] = useState({ batch_id: "", section_id: "", semester: "", q: "" });
  const [query, setQuery] = useState(filters);
  const [page, setPage] = useState(1);
  const params = new URLSearchParams();
  Object.entries(query).forEach(([k, v]) => v && params.set(k, v));
  params.set("page", String(page));
  const students = useAsync<StudentPage>(() => api(`${base}/students?${params.toString()}`), [base, params.toString()]);
  const batch = (batches.data ?? []).find((b) => String(b.id) === filters.batch_id);

  const [csv, setCsv] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(commit: boolean) {
    setBusy(true);
    setError(null);
    try {
      const res = await api<ImportResult>(`${base}/students/import`, { method: "POST", body: { csv_text: csv, commit } });
      setResult(res);
      if (commit) {
        toast.push(tr("cohorts.importedNewUpdatedWithErrors", { created: res.created, updated: res.updated, error_rows: res.error_rows }), res.error_rows ? "info" : "success");
        await students.reload();
      }
    } catch (err) {
      setError(msg(err, tr("cohorts.importFailed")));
    } finally {
      setBusy(false);
    }
  }

  const setF = (k: keyof typeof filters) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setFilters((f) => ({ ...f, [k]: e.target.value, ...(k === "batch_id" ? { section_id: "" } : {}) }));

  return (
    <div className="stack gap-6">
      <Card pad={false}>
        <CardHeader title={tr("cohorts.studentRecords")} />
        <form
          className="card-pad row gap-3"
          style={{ flexWrap: "wrap", alignItems: "flex-end" }}
          onSubmit={(e) => {
            e.preventDefault();
            setPage(1);
            setQuery(filters);
          }}
        >
          <Field label={tr("cohorts.batch")}>
            <Select value={filters.batch_id} onChange={setF("batch_id")} aria-label={tr("cohorts.studentBatchFilter")}>
              <option value="">{tr("cohorts.allBatches")}</option>
              {(batches.data ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.programme_code ? `${b.programme_code} ` : ""}
                  {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("cohorts.section")}>
            <Select value={filters.section_id} onChange={setF("section_id")} aria-label={tr("cohorts.studentSectionFilter")} disabled={!batch}>
              <option value="">{tr("cohorts.allSections")}</option>
              {(batch?.sections ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("cohorts.semester2")}>
            <Select value={filters.semester} onChange={setF("semester")} aria-label={tr("cohorts.studentSemesterFilter")}>
              <option value="">{tr("cohorts.any")}</option>
              {Array.from({ length: 12 }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("cohorts.search")}>
            <Input value={filters.q} onChange={setF("q")} placeholder={tr("cohorts.nameRollNumberOrEmail")} aria-label={tr("cohorts.searchStudents")} maxLength={100} />
          </Field>
          <Button type="submit" variant="secondary" icon={<Icon.Search size={14} />}>
            {tr("cohorts.find")}
          </Button>
        </form>
        <AsyncView
          state={students}
          isEmpty={(d) => d.items.length === 0}
          empty={
            <EmptyState icon={<Icon.GraduationCap size={24} />} title={tr("cohorts.noStudentsFound")}>
              {tr("cohorts.importStudentsBelowOrChange")}
            </EmptyState>
          }
        >
          {(d) => (
            <>
              <Table columns={[tr("cohorts.rollNo"), tr("cohorts.name"), tr("cohorts.programme"), tr("cohorts.batch"), tr("cohorts.section"), tr("cohorts.semester2")]}>
                {d.items.map((s) => (
                  <tr key={s.user_id}>
                    <td className="mono">{s.roll_number ?? none}</td>
                    <td className="strong">
                      {s.full_name}
                      {s.email && <div className="faint text-sm">{s.email}</div>}
                    </td>
                    <td>{s.programme_code ?? (s.programme_name ? <Badge tone="neutral">{tr("cohorts.migrated")}</Badge> : none)}</td>
                    <td>{s.batch ?? none}</td>
                    <td>{s.section ?? none}</td>
                    <td>{s.current_semester ?? none}</td>
                  </tr>
                ))}
              </Table>
              <div className="card-pad row gap-3" style={{ justifyContent: "space-between" }}>
                <span className="muted text-sm">{tr("cohorts.studentS", { total: d.total })}</span>
                <div className="row gap-2">
                  <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                    {tr("cohorts.previous")}
                  </Button>
                  <Button size="sm" variant="secondary" disabled={page * d.page_size >= d.total} onClick={() => setPage((p) => p + 1)}>
                    {tr("cohorts.next")}
                  </Button>
                </div>
              </div>
            </>
          )}
        </AsyncView>
      </Card>

      <Card pad={false}>
        <CardHeader title={tr("cohorts.importStudentsWithAcademicDetails")} />
        <div className="card-pad stack gap-4">
          <Field
            label={tr("cohorts.csvContent")}
            hint={tr("cohorts.columnsRollNumberFullName")}
          >
            <Textarea
              value={csv}
              onChange={(e) => {
                setCsv(e.target.value);
                setResult(null);
              }}
              style={{ minHeight: 140, fontFamily: "var(--font-mono)", fontSize: "var(--text-sm)" }}
              placeholder={SAMPLE}
              aria-label={tr("cohorts.studentCsv")}
            />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <div className="row gap-3 wrap">
            <Button variant="secondary" onClick={() => void run(false)} loading={busy} disabled={!csv.trim()} icon={<Icon.Search size={16} />}>
              {tr("cohorts.checkFile")}
            </Button>
            <Button
              onClick={() => void run(true)}
              loading={busy}
              disabled={!result || result.committed || result.valid_rows === 0}
              icon={<Icon.Upload size={16} />}
            >
              {result && result.error_rows > 0 ? tr("cohorts.importValidRowS", { valid_rows: result.valid_rows }) : tr("cohorts.import")}
            </Button>
          </div>
          {result && (
            <>
              <div className="grid grid-stats">
                <Stat label={tr("cohorts.newStudents")} value={result.created} icon={<Icon.User size={18} />} />
                <Stat label={tr("cohorts.updated")} value={result.updated} icon={<Icon.CheckCircle size={18} />} />
                <Stat label={tr("cohorts.rowsWithErrors")} value={result.error_rows} icon={<Icon.AlertCircle size={18} />} />
              </div>
              {result.committed && <Alert tone="success">{tr("cohorts.importSaved", { import_id: result.import_id })}</Alert>}
              {!result.committed && result.error_rows > 0 && (
                <Alert tone="warning">{tr("cohorts.rowsWithErrorsAreSkipped")}</Alert>
              )}
              {result.errors.length > 0 && (
                <Table columns={[tr("cohorts.row"), tr("cohorts.error")]}>
                  {result.errors.map((er, i) => (
                    <tr key={i}>
                      <td className="mono">#{er.row}</td>
                      <td style={{ color: "var(--danger-700)" }}>{er.message}</td>
                    </tr>
                  ))}
                </Table>
              )}
            </>
          )}
        </div>
      </Card>
    </div>
  );
}
