"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { CrudSection, type CrudRow } from "@/components/CrudSection";
import { Badge, Card, PageHeader, Tabs, useAsync } from "@/components/ui";

type Tab = "years" | "structure" | "programmes" | "groups";

export default function AcademicPage() {
  const me = useMe();
  const institutionId = me.institution_ids[0];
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
          { id: "groups", label: "Sections" },
        ]}
        value={tab}
        onChange={setTab}
      />
      {tab === "years" && <YearsTab institutionId={institutionId} />}
      {tab === "structure" && <StructureTab institutionId={institutionId} />}
      {tab === "programmes" && <ProgrammesTab institutionId={institutionId} />}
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
          ]}
          columns={[
            { label: "Name", render: (r) => String(r.name) },
            { label: "Code", render: (r) => String(r.code) },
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
        />
      </div>
    </div>
  );
}
