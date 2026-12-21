"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { CrudSection, type CrudRow } from "@/components/CrudSection";
import { BatchesPanel } from "@/components/Cohorts";
import {
  AsyncView,
  Badge,
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Select,
  Table,
  Tabs,
  useAsync,
  useToast,
} from "@/components/ui";

type Tab = "years" | "structure" | "programmes" | "batches" | "groups";

export default function AcademicPage() {
  const me = useMe();
  const institutionId = me.active_institution_id;
  const [tab, setTab] = useState<Tab>("years");

  if (!institutionId) {
    return (
      <>
        <PageHeader title="Academic structure" />
        <Card>
          <p className="muted">No institution is linked to your account.</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Academic structure"
        subtitle="Define the academic framework: academic years, terms, years of study, departments, programmes, courses and sections. Each list supports edit and delete."
      />
      <Tabs
        tabs={[
          { id: "years", label: "Years & terms" },
          { id: "structure", label: "Study years, departments & courses" },
          { id: "programmes", label: "Programmes" },
          { id: "batches", label: "Batches & sections" },
          { id: "groups", label: "Sections (old)" },
        ]}
        value={tab}
        onChange={setTab}
      />
      {tab === "years" && <YearsTab institutionId={institutionId} />}
      {tab === "structure" && <StructureTab institutionId={institutionId} />}
      {tab === "programmes" && <ProgrammesTab institutionId={institutionId} />}
      {tab === "batches" && <BatchesPanel institutionId={institutionId} />}
      {tab === "groups" && <GroupsTab institutionId={institutionId} />}
    </>
  );
}

/** Fetch a list to use as <select> options in another form. */
function useOptions(institutionId: number, path: string, label: (r: CrudRow) => string = (r) => String(r.name)) {
  const state = useAsync<CrudRow[]>(() => api(`/institutions/${institutionId}${path}`), [institutionId, path]);
  return {
    options: (state.data ?? []).map((r) => ({ value: r.id, label: label(r) })),
    reload: state.reload,
  };
}

const none = <span className="faint">—</span>;

function YearsTab({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const years = useOptions(institutionId, "/academic-years");
  const yearName = (id: unknown) => years.options.find((o) => o.value === id)?.label ?? "—";

  return (
    <div className="stack gap-4">
      <div className="grid crud-grid">
        <CrudSection
          title="Academic year"
          noun="academic year"
          basePath={`${base}/academic-years`}
          emptyIcon={<Icon.Calendar size={24} />}
          emptyHint="Create your first academic year to begin."
          fields={[
            { key: "name", label: "Name", required: true, placeholder: "e.g. 2025–2026" },
            { key: "is_current", label: "Mark as current year", type: "checkbox" },
          ]}
          columns={[
            { label: "Name", render: (r) => String(r.name) },
            { label: "Current", render: (r) => (r.is_current ? <Badge tone="success" dot>Current</Badge> : none) },
          ]}
          onChanged={years.reload}
        />
      </div>
      <div className="grid crud-grid">
        <CrudSection
          title="Term"
          noun="term"
          basePath={`${base}/terms`}
          emptyIcon={<Icon.Clock size={24} />}
          emptyHint="Add terms or semesters within an academic year."
          fields={[
            { key: "academic_year_id", label: "Academic year", type: "select", required: true, options: years.options },
            { key: "name", label: "Term name", required: true, placeholder: "e.g. Semester 1" },
            { key: "sequence", label: "Sequence", type: "number", default: 1 },
          ]}
          columns={[
            { label: "Name", render: (r) => String(r.name) },
            { label: "Academic year", render: (r) => yearName(r.academic_year_id) },
            { label: "Sequence", render: (r) => String(r.sequence) },
          ]}
        />
      </div>
    </div>
  );
}

function StructureTab({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const depts = useOptions(institutionId, "/departments");
  const deptName = (id: unknown) => depts.options.find((o) => o.value === id)?.label ?? "—";

  return (
    <div className="stack gap-4">
      <div className="grid crud-grid">
        <CrudSection
          title="Year of study"
          noun="year of study"
          nounPlural="years of study"
          basePath={`${base}/grade-levels`}
          emptyIcon={<Icon.GraduationCap size={24} />}
          emptyHint="Add years of study such as Year 1 or Year 2."
          fields={[{ key: "name", label: "Name", required: true, placeholder: "e.g. Year 1" }]}
          columns={[{ label: "Name", render: (r) => String(r.name) }]}
        />
      </div>
      <div className="grid crud-grid">
        <CrudSection
          title="Department"
          noun="department"
          basePath={`${base}/departments`}
          emptyIcon={<Icon.Building size={24} />}
          emptyHint="Add departments to group your courses."
          fields={[
            { key: "name", label: "Name", required: true, placeholder: "e.g. Computer Science" },
            { key: "code", label: "Code (optional)", placeholder: "e.g. CSE" },
          ]}
          columns={[
            { label: "Name", render: (r) => String(r.name) },
            { label: "Code", render: (r) => (r.code ? String(r.code) : none) },
          ]}
          onChanged={depts.reload}
        />
      </div>
      <HodPanel institutionId={institutionId} />
      <div className="grid crud-grid">
        <CrudSection
          title="Course"
          noun="course"
          basePath={`${base}/courses`}
          emptyIcon={<Icon.Book size={24} />}
          emptyHint="Add the courses your departments teach."
          fields={[
            { key: "name", label: "Name", required: true, placeholder: "e.g. Data Structures" },
            { key: "code", label: "Code", required: true, placeholder: "e.g. CS201" },
            { key: "department_id", label: "Department (optional)", type: "select", options: depts.options },
            { key: "credits", label: "Credits (optional)", type: "number", nullable: true, step: "0.5" },
            { key: "course_type", label: "Type (optional)", type: "select", numeric: false, options: COURSE_TYPES },
            { key: "regulation", label: "Regulation (optional)", placeholder: "e.g. R2023" },
          ]}
          columns={[
            { label: "Name", render: (r) => String(r.name) },
            { label: "Code", render: (r) => String(r.code) },
            { label: "Credits", render: (r) => (r.credits === null || r.credits === undefined ? none : String(r.credits)) },
            { label: "Type", render: (r) => (r.course_type ? courseTypeLabel(r.course_type) : none) },
            { label: "Regulation", render: (r) => (r.regulation ? String(r.regulation) : none) },
            { label: "Department", render: (r) => (r.department_id ? deptName(r.department_id) : none) },
          ]}
        />
      </div>
    </div>
  );
}

function GroupsTab({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const grades = useOptions(institutionId, "/grade-levels");
  const terms = useOptions(institutionId, "/terms");
  const courses = useOptions(institutionId, "/courses");
  const label = (opts: { value: number | string; label: string }[], id: unknown) =>
    id ? opts.find((o) => o.value === id)?.label ?? "—" : none;

  return (
    <div className="grid crud-grid">
      <CrudSection
        title="Section"
        noun="section"
        basePath={`${base}/class-groups`}
        emptyIcon={<Icon.Users size={24} />}
        emptyHint="Create classes, sections or batches here."
        fields={[
          { key: "name", label: "Name", required: true, placeholder: "e.g. B.Tech CSE Year 1 - Section A" },
          {
            key: "kind",
            label: "Kind",
            type: "select",
            required: true,
            numeric: false,
            default: "class",
            options: [
              { value: "class", label: "Class" },
              { value: "section", label: "Section" },
              { value: "batch", label: "Batch" },
            ],
          },
          { key: "grade_level_id", label: "Year of study (optional)", type: "select", options: grades.options },
          { key: "term_id", label: "Term (optional)", type: "select", options: terms.options },
          { key: "course_id", label: "Course (optional)", type: "select", options: courses.options },
        ]}
        columns={[
          { label: "Name", render: (r) => String(r.name) },
          { label: "Kind", render: (r) => <Badge tone="neutral">{String(r.kind)}</Badge> },
          { label: "Year of study", render: (r) => label(grades.options, r.grade_level_id) },
          { label: "Term", render: (r) => label(terms.options, r.term_id) },
          { label: "Course", render: (r) => label(courses.options, r.course_id) },
        ]}
      />
    </div>
  );
}

const LEVELS = [
  { value: "ug", label: "UG" },
  { value: "pg", label: "PG" },
  { value: "diploma", label: "Diploma" },
  { value: "phd", label: "PhD" },
];

function ProgrammesTab({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const depts = useOptions(institutionId, "/departments");
  const [version, setVersion] = useState(0);

  return (
    <div className="stack gap-4">
      {depts.options.length === 0 && (
        <Card>
          <p className="muted">Add a department first (Study years, departments &amp; courses); every programme belongs to one.</p>
        </Card>
      )}
      <div className="grid crud-grid">
        <CrudSection
          title="Programme"
          noun="programme"
          basePath={`${base}/programmes`}
          emptyIcon={<Icon.GraduationCap size={24} />}
          emptyHint="Add programmes such as B.Tech Computer Science (UG, 8 semesters)."
          fields={[
            { key: "department_id", label: "Department", type: "select", required: true, options: depts.options },
            { key: "name", label: "Name", required: true, placeholder: "e.g. B.Tech Computer Science" },
            { key: "code", label: "Code", required: true, placeholder: "e.g. BTCSE" },
            { key: "level", label: "Level", type: "select", required: true, numeric: false, default: "ug", options: LEVELS },
            { key: "semesters", label: "Semesters (1-12)", type: "number", required: true, default: 8 },
            { key: "regulation", label: "Regulation (optional)", placeholder: "e.g. R2023" },
          ]}
          columns={[
            { label: "Name", render: (r) => String(r.name) },
            { label: "Code", render: (r) => (r.is_legacy ? none : String(r.code)) },
            { label: "Department", render: (r) => (r.department_name ? String(r.department_name) : none) },
            {
              label: "Level",
              render: (r) =>
                r.is_legacy ? (
                  <Badge tone="neutral">Migrated</Badge>
                ) : (
                  <Badge tone="neutral">{LEVELS.find((l) => l.value === r.level)?.label ?? String(r.level)}</Badge>
                ),
            },
            { label: "Semesters", render: (r) => `1–${String(r.semesters)}` },
            { label: "Regulation", render: (r) => (r.regulation ? String(r.regulation) : none) },
            { label: "Batches", render: (r) => String(r.batch_count ?? 0) },
          ]}
          isReadOnly={(r) => Boolean(r.is_legacy)}
          readOnlyNote="Holds migrated data"
          onChanged={() => setVersion((v) => v + 1)}
        />
      </div>
      <ProgrammeCourses institutionId={institutionId} version={version} />
    </div>
  );
}

const COURSE_TYPES = [
  { value: "theory", label: "Theory" },
  { value: "lab", label: "Lab" },
  { value: "project", label: "Project" },
  { value: "elective", label: "Elective" },
];

const courseTypeLabel = (t: unknown) => COURSE_TYPES.find((c) => c.value === t)?.label ?? String(t);

type Programme = { id: number; name: string; code: string; semesters: number; is_legacy: boolean };
type Placement = {
  id: number;
  semester: number;
  course_id: number;
  code: string;
  name: string;
  credits: number | string | null;
  course_type: string | null;
  regulation: string | null;
};
type Course = { id: number; code: string; name: string; regulation: string | null };

const emptyNew = { code: "", name: "", credits: "", course_type: "", regulation: "" };

/** US-29: courses placed in each semester of a programme. */
function ProgrammeCourses({ institutionId, version }: { institutionId: number; version: number }) {
  const base = `/institutions/${institutionId}`;
  const toast = useToast();
  const programmes = useAsync<Programme[]>(() => api(`${base}/programmes`), [base, version]);
  const choices = (programmes.data ?? []).filter((p) => !p.is_legacy);
  const [programmeId, setProgrammeId] = useState<number | null>(null);
  const programme = choices.find((p) => p.id === programmeId) ?? choices[0] ?? null;
  const pid = programme?.id ?? null;
  const [semesterFilter, setSemesterFilter] = useState("");

  const placements = useAsync<Placement[]>(
    () => (pid ? api(`${base}/programmes/${pid}/courses`) : Promise.resolve([])),
    [base, pid, version],
  );
  const catalogue = useAsync<Course[]>(() => api(`${base}/courses`), [base, version]);

  const [mode, setMode] = useState<"existing" | "new">("existing");
  const [semester, setSemester] = useState("1");
  const [courseId, setCourseId] = useState("");
  const [newCourse, setNewCourse] = useState(emptyNew);
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<Placement | null>(null);

  if (choices.length === 0) {
    return (
      <Card>
        <CardHeader title="Courses by semester" />
        <p className="muted">Create a programme above to place courses in its semesters.</p>
      </Card>
    );
  }

  const semesters = Array.from({ length: programme!.semesters }, (_, i) => i + 1);
  const placedIds = new Set((placements.data ?? []).map((p) => p.course_id));
  const fail = (err: unknown, fallback: string) => toast.push(err instanceof Error ? err.message : fallback, "error");

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const body =
        mode === "existing"
          ? { semester: Number(semester), course_id: Number(courseId) }
          : {
              semester: Number(semester),
              new_course: {
                code: newCourse.code.trim(),
                name: newCourse.name.trim(),
                credits: newCourse.credits === "" ? null : Number(newCourse.credits),
                course_type: newCourse.course_type || null,
                regulation: newCourse.regulation.trim() || null,
              },
            };
      await api(`${base}/programmes/${pid}/courses`, { method: "POST", body });
      toast.push(`Course added to semester ${semester}.`, "success");
      setCourseId("");
      setNewCourse(emptyNew);
      await Promise.all([placements.reload(), catalogue.reload()]);
    } catch (err) {
      fail(err, "Could not add the course.");
    } finally {
      setBusy(false);
    }
  }

  async function move(p: Placement, to: string) {
    try {
      await api(`${base}/programmes/${pid}/courses/${p.id}`, { method: "PUT", body: { semester: Number(to) } });
      toast.push(`${p.code} moved to semester ${to}.`, "success");
      await placements.reload();
    } catch (err) {
      fail(err, "Could not move the course.");
    }
  }

  async function remove() {
    if (!removing) return;
    try {
      await api(`${base}/programmes/${pid}/courses/${removing.id}`, { method: "DELETE" });
      toast.push(`${removing.code} removed from the programme.`, "success");
      await placements.reload();
    } catch (err) {
      fail(err, "Could not remove the course.");
    } finally {
      setRemoving(null);
    }
  }

  const setNew = (k: keyof typeof emptyNew) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setNewCourse((c) => ({ ...c, [k]: e.target.value }));

  return (
    <Card pad={false}>
      <CardHeader
        title="Courses by semester"
        action={
          <div className="row gap-2">
            <Select
              value={String(pid)}
              onChange={(e) => {
                setProgrammeId(Number(e.target.value));
                setSemesterFilter("");
              }}
              aria-label="Programme"
            >
              {choices.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.code})
                </option>
              ))}
            </Select>
            <Select value={semesterFilter} onChange={(e) => setSemesterFilter(e.target.value)} aria-label="Show semester">
              <option value="">All semesters</option>
              {semesters.map((n) => (
                <option key={n} value={n}>
                  Semester {n}
                </option>
              ))}
            </Select>
          </div>
        }
      />
      <AsyncView
        state={placements}
        isEmpty={(d) => d.filter((p) => !semesterFilter || p.semester === Number(semesterFilter)).length === 0}
        empty={
          <EmptyState icon={<Icon.Book size={24} />} title="No courses in this semester yet">
            Add a course below, or link one that another programme already uses.
          </EmptyState>
        }
      >
        {(rows) => (
          <Table columns={["Semester", "Code", "Title", "Credits", "Type", "Regulation", "Actions"]}>
            {rows
              .filter((p) => !semesterFilter || p.semester === Number(semesterFilter))
              .map((p) => (
                <tr key={p.id}>
                  <td>{p.semester}</td>
                  <td className="strong">{p.code}</td>
                  <td>{p.name}</td>
                  <td>{p.credits === null ? none : String(p.credits)}</td>
                  <td>{p.course_type ? courseTypeLabel(p.course_type) : none}</td>
                  <td>{p.regulation ?? none}</td>
                  <td>
                    <div className="row gap-2">
                      <Select value={String(p.semester)} onChange={(e) => void move(p, e.target.value)} aria-label={`Move ${p.code} to semester`}>
                        {semesters.map((n) => (
                          <option key={n} value={n}>
                            Sem {n}
                          </option>
                        ))}
                      </Select>
                      <Button size="sm" variant="danger" icon={<Icon.Trash size={14} />} onClick={() => setRemoving(p)} aria-label={`Remove ${p.code} from programme`}>
                        Remove
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
          </Table>
        )}
      </AsyncView>
      <form onSubmit={add} className="stack gap-3" style={{ padding: "var(--s-4)" }}>
        <div className="row gap-3" role="radiogroup" aria-label="Course source">
          <label className="row gap-2 text-sm">
            <input type="radio" checked={mode === "existing"} onChange={() => setMode("existing")} /> Link an existing course
          </label>
          <label className="row gap-2 text-sm">
            <input type="radio" checked={mode === "new"} onChange={() => setMode("new")} /> Create a new course
          </label>
        </div>
        <div className="row gap-3" style={{ flexWrap: "wrap", alignItems: "flex-end" }}>
          <Field label="Semester">
            <Select value={semester} onChange={(e) => setSemester(e.target.value)} aria-label="Semester">
              {semesters.map((n) => (
                <option key={n} value={n}>
                  Semester {n}
                </option>
              ))}
            </Select>
          </Field>
          {mode === "existing" ? (
            <Field label="Course">
              <Select required value={courseId} onChange={(e) => setCourseId(e.target.value)} aria-label="Course" style={{ minWidth: 260 }}>
                <option value="">Select a course…</option>
                {(catalogue.data ?? [])
                  .filter((c) => !placedIds.has(c.id))
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.code} {c.name}
                      {c.regulation ? ` (${c.regulation})` : ""}
                    </option>
                  ))}
              </Select>
            </Field>
          ) : (
            <>
              <Field label="Course code">
                <Input required maxLength={64} value={newCourse.code} onChange={setNew("code")} placeholder="e.g. CS301" aria-label="Course code" />
              </Field>
              <Field label="Course title">
                <Input required maxLength={255} value={newCourse.name} onChange={setNew("name")} placeholder="e.g. Operating Systems" aria-label="Course title" />
              </Field>
              <Field label="Credits">
                <Input type="number" min={0} max={40} step="0.5" value={newCourse.credits} onChange={setNew("credits")} aria-label="Credits" style={{ maxWidth: 100 }} />
              </Field>
              <Field label="Type">
                <Select value={newCourse.course_type} onChange={setNew("course_type")} aria-label="Type">
                  <option value="">None</option>
                  {COURSE_TYPES.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Regulation">
                <Input maxLength={32} value={newCourse.regulation} onChange={setNew("regulation")} placeholder="e.g. R2023" aria-label="Regulation" style={{ maxWidth: 140 }} />
              </Field>
            </>
          )}
          <Button type="submit" loading={busy} icon={<Icon.Plus size={14} />}>
            Add to semester
          </Button>
        </div>
      </form>
      <ConfirmDialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        onConfirm={() => void remove()}
        title="Remove course from programme"
        message={removing ? `Remove ${removing.code} from semester ${removing.semester}? The course stays in the catalogue.` : ""}
        confirmLabel="Remove"
        tone="danger"
      />
    </Card>
  );
}

type Member = { user_id: number; full_name: string; email: string | null; roles: string[]; status: string };

/* US-33: the College Admin makes a faculty member Head of a Department. An HoD
   approves or rejects exams of that department only. */
function HodPanel({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const toast = useToast();
  const depts = useAsync<CrudRow[]>(() => api(`${base}/departments`), [base]);
  const faculty = useAsync<Member[]>(() => api(`${base}/members?role=teacher&status=active`), [base]);
  const [saving, setSaving] = useState<number | null>(null);

  async function save(dept: CrudRow, value: string) {
    setSaving(Number(dept.id));
    try {
      await api(`${base}/departments/${dept.id}/hod`, { method: "PUT", body: { user_id: value ? Number(value) : null } });
      toast.push(value ? `Head of ${String(dept.name)} updated.` : `${String(dept.name)} has no head now.`, "success");
      await depts.reload();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : "Could not save the head of department.", "error");
    } finally {
      setSaving(null);
    }
  }

  const people = faculty.data ?? [];
  return (
    <Card pad={false}>
      <CardHeader title="Heads of department" />
      <div className="card-pad stack gap-3">
        <p className="muted text-sm" style={{ margin: 0 }}>
          A Head of Department approves or rejects exams of their department&apos;s courses. College settings, the audit log and scheduling stay with College Admins.
        </p>
        <AsyncView state={depts} isEmpty={(d) => d.length === 0} empty={<p className="muted text-sm">Add a department first.</p>}>
          {(rows) => (
            <Table columns={["Department", "Head of department"]}>
              {rows.map((d) => (
                <tr key={String(d.id)}>
                  <td>{String(d.name)}</td>
                  <td>
                    <Select
                      aria-label={`Head of ${String(d.name)}`}
                      value={d.hod_user_id ? String(d.hod_user_id) : ""}
                      disabled={saving === Number(d.id) || faculty.loading}
                      onChange={(e) => void save(d, e.target.value)}
                      style={{ maxWidth: 320 }}
                    >
                      <option value="">No head</option>
                      {people.map((p) => (
                        <option key={p.user_id} value={p.user_id}>
                          {p.full_name}
                          {p.email ? ` (${p.email})` : ""}
                        </option>
                      ))}
                    </Select>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </AsyncView>
      </div>
    </Card>
  );
}
