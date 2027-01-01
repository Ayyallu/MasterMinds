"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { getAll } from "@/lib/paging";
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
import { tr } from "@/lib/i18n";

type Tab = "years" | "structure" | "programmes" | "batches" | "groups";

export default function AcademicPage() {
  const me = useMe();
  const institutionId = me.active_institution_id;
  const [tab, setTab] = useState<Tab>("years");

  if (!institutionId) {
    return (
      <>
        <PageHeader title={tr("adminAcademic.academicStructure")} />
        <Card>
          <p className="muted">{tr("adminAcademic.noInstitutionIsLinkedTo")}</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title={tr("adminAcademic.academicStructure")}
        subtitle={tr("adminAcademic.defineTheAcademicFrameworkAcademic")}
      />
      <Tabs
        tabs={[
          { id: "years", label: tr("adminAcademic.yearsTerms") },
          { id: "structure", label: tr("adminAcademic.studyYearsDepartmentsCourses") },
          { id: "programmes", label: tr("adminAcademic.programmes") },
          { id: "batches", label: tr("adminAcademic.batchesSections") },
          { id: "groups", label: tr("adminAcademic.sectionsOld") },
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

const none = <span className="faint">-</span>;

function YearsTab({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const years = useOptions(institutionId, "/academic-years");
  const yearName = (id: unknown) => years.options.find((o) => o.value === id)?.label ?? "-";

  return (
    <div className="stack gap-4">
      <div className="grid crud-grid">
        <CrudSection
          title={tr("adminAcademic.academicYear")}
          noun={tr("adminAcademic.academicYear2")}
          basePath={`${base}/academic-years`}
          emptyIcon={<Icon.Calendar size={24} />}
          emptyHint={tr("adminAcademic.createYourFirstAcademicYear")}
          fields={[
            { key: "name", label: tr("adminAcademic.name"), required: true, placeholder: "e.g. 2025–2026" },
            { key: "is_current", label: tr("adminAcademic.markAsCurrentYear"), type: "checkbox" },
          ]}
          columns={[
            { label: tr("adminAcademic.name"), render: (r) => String(r.name) },
            { label: tr("adminAcademic.current"), render: (r) => (r.is_current ? <Badge tone="success" dot>{tr("adminAcademic.current")}</Badge> : none) },
          ]}
          onChanged={years.reload}
        />
      </div>
      <div className="grid crud-grid">
        <CrudSection
          title={tr("adminAcademic.term")}
          noun={tr("adminAcademic.term2")}
          basePath={`${base}/terms`}
          emptyIcon={<Icon.Clock size={24} />}
          emptyHint={tr("adminAcademic.addTermsOrSemestersWithin")}
          fields={[
            { key: "academic_year_id", label: tr("adminAcademic.academicYear"), type: "select", required: true, options: years.options },
            { key: "name", label: tr("adminAcademic.termName"), required: true, placeholder: tr("adminAcademic.eGSemester1") },
            { key: "sequence", label: tr("adminAcademic.sequence"), type: "number", default: 1 },
          ]}
          columns={[
            { label: tr("adminAcademic.name"), render: (r) => String(r.name) },
            { label: tr("adminAcademic.academicYear"), render: (r) => yearName(r.academic_year_id) },
            { label: tr("adminAcademic.sequence"), render: (r) => String(r.sequence) },
          ]}
        />
      </div>
    </div>
  );
}

function StructureTab({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const depts = useOptions(institutionId, "/departments");
  const deptName = (id: unknown) => depts.options.find((o) => o.value === id)?.label ?? "-";

  return (
    <div className="stack gap-4">
      <div className="grid crud-grid">
        <CrudSection
          title={tr("adminAcademic.yearOfStudy")}
          noun={tr("adminAcademic.yearOfStudy2")}
          nounPlural={tr("adminAcademic.yearsOfStudy")}
          basePath={`${base}/grade-levels`}
          emptyIcon={<Icon.GraduationCap size={24} />}
          emptyHint={tr("adminAcademic.addYearsOfStudySuch")}
          fields={[{ key: "name", label: tr("adminAcademic.name"), required: true, placeholder: tr("adminAcademic.eGYear1") }]}
          columns={[{ label: tr("adminAcademic.name"), render: (r) => String(r.name) }]}
        />
      </div>
      <div className="grid crud-grid">
        <CrudSection
          title={tr("adminAcademic.department")}
          noun={tr("adminAcademic.department2")}
          basePath={`${base}/departments`}
          emptyIcon={<Icon.Building size={24} />}
          emptyHint={tr("adminAcademic.addDepartmentsToGroupYour")}
          fields={[
            { key: "name", label: tr("adminAcademic.name"), required: true, placeholder: tr("adminAcademic.eGComputerScience") },
            { key: "code", label: tr("adminAcademic.codeOptional"), placeholder: tr("adminAcademic.eGCse") },
          ]}
          columns={[
            { label: tr("adminAcademic.name"), render: (r) => String(r.name) },
            { label: tr("adminAcademic.code"), render: (r) => (r.code ? String(r.code) : none) },
          ]}
          onChanged={depts.reload}
        />
      </div>
      <HodPanel institutionId={institutionId} />
      <div className="grid crud-grid">
        <CrudSection
          title={tr("adminAcademic.course")}
          noun={tr("adminAcademic.course2")}
          basePath={`${base}/courses`}
          emptyIcon={<Icon.Book size={24} />}
          emptyHint={tr("adminAcademic.addTheCoursesYourDepartments")}
          fields={[
            { key: "name", label: tr("adminAcademic.name"), required: true, placeholder: tr("adminAcademic.eGDataStructures") },
            { key: "code", label: tr("adminAcademic.code"), required: true, placeholder: tr("adminAcademic.eGCs201") },
            { key: "department_id", label: tr("adminAcademic.departmentOptional"), type: "select", options: depts.options },
            { key: "credits", label: tr("adminAcademic.creditsOptional"), type: "number", nullable: true, step: "0.5" },
            { key: "course_type", label: tr("adminAcademic.typeOptional"), type: "select", numeric: false, options: COURSE_TYPES },
            { key: "regulation", label: tr("adminAcademic.regulationOptional"), placeholder: "e.g. R2023" },
          ]}
          columns={[
            { label: tr("adminAcademic.name"), render: (r) => String(r.name) },
            { label: tr("adminAcademic.code"), render: (r) => String(r.code) },
            { label: tr("adminAcademic.credits"), render: (r) => (r.credits === null || r.credits === undefined ? none : String(r.credits)) },
            { label: tr("adminAcademic.type"), render: (r) => (r.course_type ? courseTypeLabel(r.course_type) : none) },
            { label: tr("adminAcademic.regulation"), render: (r) => (r.regulation ? String(r.regulation) : none) },
            { label: tr("adminAcademic.department"), render: (r) => (r.department_id ? deptName(r.department_id) : none) },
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
    id ? opts.find((o) => o.value === id)?.label ?? "-" : none;

  return (
    <div className="grid crud-grid">
      <CrudSection
        title={tr("adminAcademic.section")}
        noun={tr("adminAcademic.section2")}
        basePath={`${base}/class-groups`}
        emptyIcon={<Icon.Users size={24} />}
        emptyHint={tr("adminAcademic.createClassesSectionsOrBatches")}
        fields={[
          { key: "name", label: tr("adminAcademic.name"), required: true, placeholder: tr("adminAcademic.eGBTechCse") },
          {
            key: "kind",
            label: tr("adminAcademic.kind"),
            type: "select",
            required: true,
            numeric: false,
            default: "class",
            options: [
              { value: "class", label: tr("adminAcademic.class") },
              { value: "section", label: tr("adminAcademic.section") },
              { value: "batch", label: tr("adminAcademic.batch") },
            ],
          },
          { key: "grade_level_id", label: tr("adminAcademic.yearOfStudyOptional"), type: "select", options: grades.options },
          { key: "term_id", label: tr("adminAcademic.termOptional"), type: "select", options: terms.options },
          { key: "course_id", label: tr("adminAcademic.courseOptional"), type: "select", options: courses.options },
        ]}
        columns={[
          { label: tr("adminAcademic.name"), render: (r) => String(r.name) },
          { label: tr("adminAcademic.kind"), render: (r) => <Badge tone="neutral">{String(r.kind)}</Badge> },
          { label: tr("adminAcademic.yearOfStudy"), render: (r) => label(grades.options, r.grade_level_id) },
          { label: tr("adminAcademic.term"), render: (r) => label(terms.options, r.term_id) },
          { label: tr("adminAcademic.course"), render: (r) => label(courses.options, r.course_id) },
        ]}
      />
    </div>
  );
}

const LEVELS = [
  { value: "ug", get label() {
    return tr("adminAcademic.ug");
  } },
  { value: "pg", get label() {
    return tr("adminAcademic.pg");
  } },
  { value: "diploma", get label() {
    return tr("adminAcademic.diploma");
  } },
  { value: "phd", get label() {
    return tr("adminAcademic.phd");
  } },
];

function ProgrammesTab({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}`;
  const depts = useOptions(institutionId, "/departments");
  const [version, setVersion] = useState(0);

  return (
    <div className="stack gap-4">
      {depts.options.length === 0 && (
        <Card>
          <p className="muted">{tr("adminAcademic.addADepartmentFirstStudy")}</p>
        </Card>
      )}
      <div className="grid crud-grid">
        <CrudSection
          title={tr("adminAcademic.programme")}
          noun={tr("adminAcademic.programme2")}
          basePath={`${base}/programmes`}
          emptyIcon={<Icon.GraduationCap size={24} />}
          emptyHint={tr("adminAcademic.addProgrammesSuchAsB")}
          fields={[
            { key: "department_id", label: tr("adminAcademic.department"), type: "select", required: true, options: depts.options },
            { key: "name", label: tr("adminAcademic.name"), required: true, placeholder: tr("adminAcademic.eGBTechComputer") },
            { key: "code", label: tr("adminAcademic.code"), required: true, placeholder: tr("adminAcademic.eGBtcse") },
            { key: "level", label: tr("adminAcademic.level"), type: "select", required: true, numeric: false, default: "ug", options: LEVELS },
            { key: "semesters", label: tr("adminAcademic.semesters112"), type: "number", required: true, default: 8 },
            { key: "regulation", label: tr("adminAcademic.regulationOptional"), placeholder: "e.g. R2023" },
          ]}
          columns={[
            { label: tr("adminAcademic.name"), render: (r) => String(r.name) },
            { label: tr("adminAcademic.code"), render: (r) => (r.is_legacy ? none : String(r.code)) },
            { label: tr("adminAcademic.department"), render: (r) => (r.department_name ? String(r.department_name) : none) },
            {
              label: tr("adminAcademic.level"),
              render: (r) =>
                r.is_legacy ? (
                  <Badge tone="neutral">{tr("adminAcademic.migrated")}</Badge>
                ) : (
                  <Badge tone="neutral">{LEVELS.find((l) => l.value === r.level)?.label ?? String(r.level)}</Badge>
                ),
            },
            { label: tr("adminAcademic.semesters"), render: (r) => `1–${String(r.semesters)}` },
            { label: tr("adminAcademic.regulation"), render: (r) => (r.regulation ? String(r.regulation) : none) },
            { label: tr("adminAcademic.batches"), render: (r) => String(r.batch_count ?? 0) },
          ]}
          isReadOnly={(r) => Boolean(r.is_legacy)}
          readOnlyNote={tr("adminAcademic.holdsMigratedData")}
          onChanged={() => setVersion((v) => v + 1)}
        />
      </div>
      <ProgrammeCourses institutionId={institutionId} version={version} />
    </div>
  );
}

const COURSE_TYPES = [
  { value: "theory", get label() {
    return tr("adminAcademic.theory");
  } },
  { value: "lab", get label() {
    return tr("adminAcademic.lab");
  } },
  { value: "project", get label() {
    return tr("adminAcademic.project");
  } },
  { value: "elective", get label() {
    return tr("adminAcademic.elective");
  } },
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
        <CardHeader title={tr("adminAcademic.coursesBySemester")} />
        <p className="muted">{tr("adminAcademic.createAProgrammeAboveTo")}</p>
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
      toast.push(tr("adminAcademic.courseAddedToSemester", { semester }), "success");
      setCourseId("");
      setNewCourse(emptyNew);
      await Promise.all([placements.reload(), catalogue.reload()]);
    } catch (err) {
      fail(err, tr("adminAcademic.couldNotAddTheCourse"));
    } finally {
      setBusy(false);
    }
  }

  async function move(p: Placement, to: string) {
    try {
      await api(`${base}/programmes/${pid}/courses/${p.id}`, { method: "PUT", body: { semester: Number(to) } });
      toast.push(tr("adminAcademic.movedToSemester", { code: p.code, to }), "success");
      await placements.reload();
    } catch (err) {
      fail(err, tr("adminAcademic.couldNotMoveTheCourse"));
    }
  }

  async function remove() {
    if (!removing) return;
    try {
      await api(`${base}/programmes/${pid}/courses/${removing.id}`, { method: "DELETE" });
      toast.push(tr("adminAcademic.removedFromTheProgramme", { code: removing.code }), "success");
      await placements.reload();
    } catch (err) {
      fail(err, tr("adminAcademic.couldNotRemoveTheCourse"));
    } finally {
      setRemoving(null);
    }
  }

  const setNew = (k: keyof typeof emptyNew) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setNewCourse((c) => ({ ...c, [k]: e.target.value }));

  return (
    <Card pad={false}>
      <CardHeader
        title={tr("adminAcademic.coursesBySemester")}
        action={
          <div className="row gap-2">
            <Select
              value={String(pid)}
              onChange={(e) => {
                setProgrammeId(Number(e.target.value));
                setSemesterFilter("");
              }}
              aria-label={tr("adminAcademic.programme")}
            >
              {choices.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.code})
                </option>
              ))}
            </Select>
            <Select value={semesterFilter} onChange={(e) => setSemesterFilter(e.target.value)} aria-label={tr("adminAcademic.showSemester")}>
              <option value="">{tr("adminAcademic.allSemesters")}</option>
              {semesters.map((n) => (
                <option key={n} value={n}>
                  {tr("adminAcademic.semester", { n })}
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
          <EmptyState icon={<Icon.Book size={24} />} title={tr("adminAcademic.noCoursesInThisSemester")}>
            {tr("adminAcademic.addACourseBelowOr")}
          </EmptyState>
        }
      >
        {(rows) => (
          <Table columns={[tr("adminAcademic.semester2"), tr("adminAcademic.code"), tr("adminAcademic.title"), tr("adminAcademic.credits"), tr("adminAcademic.type"), tr("adminAcademic.regulation"), tr("adminAcademic.actions")]}>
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
                      <Select value={String(p.semester)} onChange={(e) => void move(p, e.target.value)} aria-label={tr("adminAcademic.moveToSemester", { code: p.code })}>
                        {semesters.map((n) => (
                          <option key={n} value={n}>
                            {tr("adminAcademic.sem", { n })}
                          </option>
                        ))}
                      </Select>
                      <Button size="sm" variant="danger" icon={<Icon.Trash size={14} />} onClick={() => setRemoving(p)} aria-label={tr("adminAcademic.removeFromProgramme", { code: p.code })}>
                        {tr("adminAcademic.remove")}
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
          </Table>
        )}
      </AsyncView>
      <form onSubmit={add} className="stack gap-3" style={{ padding: "var(--s-4)" }}>
        <div className="row gap-3" role="radiogroup" aria-label={tr("adminAcademic.courseSource")}>
          <label className="row gap-2 text-sm">
            <input type="radio" checked={mode === "existing"} onChange={() => setMode("existing")} />{" "}{tr("adminAcademic.linkAnExistingCourse")}
          </label>
          <label className="row gap-2 text-sm">
            <input type="radio" checked={mode === "new"} onChange={() => setMode("new")} />{" "}{tr("adminAcademic.createANewCourse")}
          </label>
        </div>
        <div className="row gap-3" style={{ flexWrap: "wrap", alignItems: "flex-end" }}>
          <Field label={tr("adminAcademic.semester2")}>
            <Select value={semester} onChange={(e) => setSemester(e.target.value)} aria-label={tr("adminAcademic.semester2")}>
              {semesters.map((n) => (
                <option key={n} value={n}>
                  {tr("adminAcademic.semester", { n })}
                </option>
              ))}
            </Select>
          </Field>
          {mode === "existing" ? (
            <Field label={tr("adminAcademic.course")}>
              <Select required value={courseId} onChange={(e) => setCourseId(e.target.value)} aria-label={tr("adminAcademic.course")} style={{ minWidth: 260 }}>
                <option value="">{tr("adminAcademic.selectACourse")}</option>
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
              <Field label={tr("adminAcademic.courseCode")}>
                <Input required maxLength={64} value={newCourse.code} onChange={setNew("code")} placeholder={tr("adminAcademic.eGCs301")} aria-label={tr("adminAcademic.courseCode")} />
              </Field>
              <Field label={tr("adminAcademic.courseTitle")}>
                <Input required maxLength={255} value={newCourse.name} onChange={setNew("name")} placeholder={tr("adminAcademic.eGOperatingSystems")} aria-label={tr("adminAcademic.courseTitle")} />
              </Field>
              <Field label={tr("adminAcademic.credits")}>
                <Input type="number" min={0} max={40} step="0.5" value={newCourse.credits} onChange={setNew("credits")} aria-label={tr("adminAcademic.credits")} style={{ maxWidth: 100 }} />
              </Field>
              <Field label={tr("adminAcademic.type")}>
                <Select value={newCourse.course_type} onChange={setNew("course_type")} aria-label={tr("adminAcademic.type")}>
                  <option value="">{tr("adminAcademic.none")}</option>
                  {COURSE_TYPES.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label={tr("adminAcademic.regulation")}>
                <Input maxLength={32} value={newCourse.regulation} onChange={setNew("regulation")} placeholder="e.g. R2023" aria-label={tr("adminAcademic.regulation")} style={{ maxWidth: 140 }} />
              </Field>
            </>
          )}
          <Button type="submit" loading={busy} icon={<Icon.Plus size={14} />}>
            {tr("adminAcademic.addToSemester")}
          </Button>
        </div>
      </form>
      <ConfirmDialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        onConfirm={() => void remove()}
        title={tr("adminAcademic.removeCourseFromProgramme")}
        message={removing ? tr("adminAcademic.removeFromSemesterTheCourse", { code: removing.code, semester: removing.semester }) : ""}
        confirmLabel={tr("adminAcademic.remove")}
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
  const faculty = useAsync<Member[]>(() => getAll(`${base}/members?role=teacher&status=active`), [base]);
  const [saving, setSaving] = useState<number | null>(null);

  async function save(dept: CrudRow, value: string) {
    setSaving(Number(dept.id));
    try {
      await api(`${base}/departments/${dept.id}/hod`, { method: "PUT", body: { user_id: value ? Number(value) : null } });
      toast.push(value ? tr("adminAcademic.headOfUpdated", { String: String(dept.name) }) : tr("adminAcademic.hasNoHeadNow", { String: String(dept.name) }), "success");
      await depts.reload();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminAcademic.couldNotSaveTheHead"), "error");
    } finally {
      setSaving(null);
    }
  }

  const people = faculty.data ?? [];
  return (
    <Card pad={false}>
      <CardHeader title={tr("adminAcademic.headsOfDepartment")} />
      <div className="card-pad stack gap-3">
        <p className="muted text-sm" style={{ margin: 0 }}>
          {tr("adminAcademic.aHeadOfDepartmentApproves")}
        </p>
        <AsyncView state={depts} isEmpty={(d) => d.length === 0} empty={<p className="muted text-sm">{tr("adminAcademic.addADepartmentFirst")}</p>}>
          {(rows) => (
            <Table columns={[tr("adminAcademic.department"), tr("adminAcademic.headOfDepartment")]}>
              {rows.map((d) => (
                <tr key={String(d.id)}>
                  <td>{String(d.name)}</td>
                  <td>
                    <Select
                      aria-label={tr("adminAcademic.headOf", { String: String(d.name) })}
                      value={d.hod_user_id ? String(d.hod_user_id) : ""}
                      disabled={saving === Number(d.id) || faculty.loading}
                      onChange={(e) => void save(d, e.target.value)}
                      style={{ maxWidth: 320 }}
                    >
                      <option value="">{tr("adminAcademic.noHead")}</option>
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
