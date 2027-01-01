"use client";

/* US-31: course offerings per term. Admins create offerings, choose sections
   and faculty, and register students; faculty see only the offerings they teach. */

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { getAll } from "@/lib/paging";
import { hasRole } from "@/lib/session";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { InternalMarks } from "@/components/InternalMarks";
import { PracticeUse } from "@/components/PracticeUse";
import { CourseOutcomes } from "@/components/CourseOutcomes";
import { CourseSyllabus } from "@/components/CourseSyllabus";
import type { BatchRow } from "@/components/Cohorts";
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
  PageHeader,
  Select,
  Table,
  useAsync,
  useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";

type Offering = {
  id: number;
  name: string;
  course_id: number | null;
  course_code: string | null;
  course_name: string | null;
  course_type: string | null;
  term_id: number | null;
  term_name: string | null;
  registration_mode: "section" | "selected";
  is_legacy: boolean;
  sections: { id: number; name: string; batch: string; label: string }[];
  faculty: { id: number; full_name: string }[];
  registered_count: number;
  exam_count: number;
};
type Registered = { student_user_id: number; roll_number: string | null; full_name: string; section: string | null };
type OfferingDetail = Offering & { students: Registered[] };
type Option = { id: number; name: string; code?: string };
type Member = { user_id: number; full_name: string; roles: string[]; status: string };

const msg = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);
const none = <span className="faint">-</span>;

export default function CoursesPage() {
  const me = useMe();
  const institutionId = me.active_institution_id;
  const isAdmin = hasRole(me, "institution_admin") || me.is_super_admin;
  const [selected, setSelected] = useState<number | null>(null);
  const [version, setVersion] = useState(0);

  // US-107: the mark sheet's Back link reopens its offering.
  useEffect(() => {
    const raw = new URLSearchParams(window.location.search).get("offering");
    if (raw && /^\d+$/.test(raw)) setSelected(Number(raw));
  }, []);

  if (!institutionId) {
    return (
      <>
        <PageHeader title={tr("adminCourses.courses")} />
        <Card>
          <p className="muted">{tr("adminCourses.noInstitutionIsLinkedTo")}</p>
        </Card>
      </>
    );
  }
  const refresh = () => setVersion((v) => v + 1);

  return (
    <>
      <PageHeader
        title={tr("adminCourses.courses")}
        subtitle={
          isAdmin
            ? tr("adminCourses.offerCoursesEachTermTo")
            : tr("adminCourses.theCourseOfferingsYouTeach")
        }
      />
      <div className="stack gap-6">
        {isAdmin && <NewOffering institutionId={institutionId} onCreated={(id) => { setSelected(id); refresh(); }} />}
        <OfferingList institutionId={institutionId} version={version} selected={selected} onSelect={setSelected} />
        {selected !== null && (
          <OfferingPanel
            key={`${selected}-${version}`}
            institutionId={institutionId}
            offeringId={selected}
            isAdmin={isAdmin}
            onChanged={refresh}
            onDeleted={() => { setSelected(null); refresh(); }}
          />
        )}
        {selected !== null && <OfferingOutcomes key={`co-${selected}`} institutionId={institutionId} offeringId={selected} />}
        {selected !== null && <PracticeUse key={`practice-${selected}`} institutionId={institutionId} offeringId={selected} />}
        {selected !== null && <InternalMarks key={`marks-${selected}-${version}`} institutionId={institutionId} offeringId={selected} />}
      </div>
    </>
  );
}

/** US-42: the course outcomes of the selected offering's course. */
function OfferingOutcomes({ institutionId, offeringId }: { institutionId: number; offeringId: number }) {
  const path = `/institutions/${institutionId}/offerings/${offeringId}`;
  const off = useAsync<Offering>(() => api(path), [path]);
  if (!off.data?.course_id) return null;
  return (
    <>
      <CourseOutcomes institutionId={institutionId} courseId={off.data.course_id} />
      {/* US-43 */}
      <CourseSyllabus institutionId={institutionId} courseId={off.data.course_id} />
    </>
  );
}

function useStaffOptions(institutionId: number) {
  const base = `/institutions/${institutionId}`;
  const courses = useAsync<Option[]>(() => api(`${base}/courses`), [base]);
  const terms = useAsync<Option[]>(() => api(`${base}/terms`), [base]);
  const batches = useAsync<BatchRow[]>(() => api(`${base}/batches`), [base]);
  const members = useAsync<Member[]>(() => getAll(`${base}/members?role=teacher&role=institution_admin&status=active`), [base]);
  const faculty = (members.data ?? []).filter(
    (m) => m.status === "active" && (m.roles.includes("teacher") || m.roles.includes("institution_admin")),
  );
  const sections = (batches.data ?? [])
    .filter((b) => !b.is_legacy)
    .flatMap((b) => b.sections.map((s) => ({ id: s.id, label: `${b.programme_code ?? ""} ${b.name} ${s.name}`.trim() })));
  return { courses: courses.data ?? [], terms: terms.data ?? [], sections, faculty };
}

function CheckList({
  label,
  items,
  value,
  onChange,
}: {
  label: string;
  items: { id: number; label: string }[];
  value: number[];
  onChange: (v: number[]) => void;
}) {
  return (
    <fieldset className="stack gap-1" style={{ border: 0, padding: 0, margin: 0 }}>
      <legend className="label">{label}</legend>
      <div className="row gap-3" style={{ flexWrap: "wrap" }}>
        {items.length === 0 && <span className="muted text-sm">{tr("adminCourses.noneAvailable")}</span>}
        {items.map((it) => (
          <label key={it.id} className="row gap-1 text-sm">
            <input
              type="checkbox"
              checked={value.includes(it.id)}
              onChange={(e) => onChange(e.target.checked ? [...value, it.id] : value.filter((x) => x !== it.id))}
            />
            {it.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function NewOffering({ institutionId, onCreated }: { institutionId: number; onCreated: (id: number) => void }) {
  const toast = useToast();
  const opts = useStaffOptions(institutionId);
  const [courseId, setCourseId] = useState("");
  const [termId, setTermId] = useState("");
  const [mode, setMode] = useState<"section" | "selected">("section");
  const [name, setName] = useState("");
  const [sectionIds, setSectionIds] = useState<number[]>([]);
  const [facultyIds, setFacultyIds] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (sectionIds.length === 0) {
      toast.push(tr("adminCourses.chooseAtLeastOneSection"), "error");
      return;
    }
    setBusy(true);
    try {
      const off = await api<Offering>(`/institutions/${institutionId}/offerings`, {
        method: "POST",
        body: {
          course_id: Number(courseId),
          term_id: Number(termId),
          name: name.trim() || null,
          registration_mode: mode,
          section_ids: sectionIds,
          faculty_user_ids: facultyIds,
        },
      });
      toast.push(
        mode === "section"
          ? tr("adminCourses.offeredStudentSRegistered", { course_code: off.course_code, registered_count: off.registered_count })
          : tr("adminCourses.offeredRegisterTheChosenStudents", { course_code: off.course_code }),
        "success",
      );
      setName("");
      setSectionIds([]);
      setFacultyIds([]);
      onCreated(off.id);
    } catch (err) {
      toast.push(msg(err, tr("adminCourses.couldNotCreateTheOffering")), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card pad={false}>
      <CardHeader title={tr("adminCourses.offerACourse")} />
      <form onSubmit={submit} className="card-pad stack gap-4">
        <div className="row gap-3" style={{ flexWrap: "wrap", alignItems: "flex-end" }}>
          <Field label={tr("adminCourses.course")}>
            <Select required value={courseId} onChange={(e) => setCourseId(e.target.value)} aria-label={tr("adminCourses.offeringCourse")} style={{ minWidth: 240 }}>
              <option value="">{tr("adminCourses.select")}</option>
              {opts.courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.code} {c.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("adminCourses.term")}>
            <Select required value={termId} onChange={(e) => setTermId(e.target.value)} aria-label={tr("adminCourses.offeringTerm")}>
              <option value="">{tr("adminCourses.select")}</option>
              {opts.terms.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("adminCourses.registration")}>
            <Select value={mode} onChange={(e) => setMode(e.target.value as "section" | "selected")} aria-label={tr("adminCourses.registrationMode")}>
              <option value="section">{tr("adminCourses.wholeSectionsCoreCourse")}</option>
              <option value="selected">{tr("adminCourses.chosenStudentsElective")}</option>
            </Select>
          </Field>
          <Field label={tr("adminCourses.nameOptional")}>
            <Input value={name} maxLength={255} onChange={(e) => setName(e.target.value)} placeholder={tr("adminCourses.defaultsToCodeTitleAnd")} aria-label={tr("adminCourses.offeringName")} />
          </Field>
        </div>
        <CheckList label={mode === "section" ? tr("adminCourses.sectionsAllTheirStudentsAre") : tr("adminCourses.sectionsStudentsMayComeFrom")} items={opts.sections} value={sectionIds} onChange={setSectionIds} />
        <CheckList label={tr("adminCourses.faculty")} items={opts.faculty.map((f) => ({ id: f.user_id, label: f.full_name }))} value={facultyIds} onChange={setFacultyIds} />
        <div>
          <Button type="submit" loading={busy} icon={<Icon.Plus size={14} />}>
            {tr("adminCourses.createOffering")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function OfferingList({
  institutionId,
  version,
  selected,
  onSelect,
}: {
  institutionId: number;
  version: number;
  selected: number | null;
  onSelect: (id: number) => void;
}) {
  const list = useAsync<Offering[]>(() => api(`/institutions/${institutionId}/offerings`), [institutionId, version]);
  return (
    <Card pad={false}>
      <CardHeader title={tr("adminCourses.courseOfferings")} />
      <AsyncView
        state={list}
        isEmpty={(d) => d.length === 0}
        empty={
          <EmptyState icon={<Icon.Book size={24} />} title={tr("adminCourses.noCourseOfferings")}>
            {tr("adminCourses.offeringsYouTeachAppearHere")}
          </EmptyState>
        }
      >
        {(rows) => (
          <Table columns={[tr("adminCourses.course"), tr("adminCourses.term"), tr("adminCourses.sections"), tr("adminCourses.faculty"), tr("adminCourses.students"), ""]}>
            {rows.map((o) => (
              <tr key={o.id} aria-selected={selected === o.id}>
                <td className="strong">
                  {o.course_code ? `${o.course_code} ${o.course_name}` : o.name}
                  <div className="row gap-1">
                    {o.registration_mode === "selected" && <Badge tone="neutral">{tr("adminCourses.elective")}</Badge>}
                    {o.is_legacy && <Badge tone="neutral">{tr("adminCourses.migrated")}</Badge>}
                  </div>
                </td>
                <td>{o.term_name ?? none}</td>
                <td>{o.sections.length ? o.sections.map((s) => s.label).join(", ") : none}</td>
                <td>{o.faculty.length ? o.faculty.map((f) => f.full_name).join(", ") : none}</td>
                <td>{o.registered_count}</td>
                <td>
                  <Button size="sm" variant="secondary" onClick={() => onSelect(o.id)} aria-label={tr("adminCourses.open2", { v: o.course_code ?? o.name })}>
                    {tr("adminCourses.open")}
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </AsyncView>
    </Card>
  );
}

function OfferingPanel({
  institutionId,
  offeringId,
  isAdmin,
  onChanged,
  onDeleted,
}: {
  institutionId: number;
  offeringId: number;
  isAdmin: boolean;
  onChanged: () => void;
  onDeleted: () => void;
}) {
  const base = `/institutions/${institutionId}/offerings/${offeringId}`;
  const toast = useToast();
  const detail = useAsync<OfferingDetail>(() => api(base), [base]);
  const off = detail.data;
  const canEdit = isAdmin && off !== null && !off.is_legacy;
  const eligible = useAsync<Registered[]>(
    () => (canEdit && off?.registration_mode === "selected" ? api(`${base}/eligible-students`) : Promise.resolve([])),
    [base, canEdit, off?.registration_mode],
  );
  const [picked, setPicked] = useState<number[]>([]);
  const [dropping, setDropping] = useState<Registered | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);

  async function call(fn: () => Promise<string>, fallback: string) {
    setBusy(true);
    try {
      toast.push(await fn(), "success");
      onChanged();
    } catch (err) {
      toast.push(msg(err, fallback), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card pad={false}>
      <AsyncView state={detail}>
        {(o) => (
          <>
            <CardHeader
              title={o.course_code ? `${o.course_code} ${o.course_name}` : o.name}
              action={
                canEdit ? (
                  <div className="row gap-2">
                    {o.registration_mode === "section" && (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={busy}
                        onClick={() =>
                          void call(async () => {
                            const r = await api<{ registered: number }>(`${base}/registrations/sync-sections`, { method: "POST" });
                            return r.registered ? tr("adminCourses.newStudentSRegistered", { registered: r.registered }) : tr("adminCourses.everyoneInTheSectionsIs");
                          }, tr("adminCourses.couldNotRefreshRegistrations"))
                        }
                      >
                        {tr("adminCourses.registerNewSectionStudents")}
                      </Button>
                    )}
                    <Button size="sm" variant="danger" icon={<Icon.Trash size={14} />} onClick={() => setDeleting(true)} aria-label={tr("adminCourses.deleteOffering")}>
                      {tr("adminCourses.delete")}
                    </Button>
                  </div>
                ) : undefined
              }
            />
            <div className="card-pad stack gap-4">
              {o.is_legacy && <Alert tone="info">{tr("adminCourses.createdFromAnOldSection")}</Alert>}
              <p className="muted">
                {o.term_name ?? tr("adminCourses.noTerm")} · {o.registration_mode === "selected" ? tr("adminCourses.electiveChosenStudents") : tr("adminCourses.wholeSections")} ·{" "}
                {o.sections.map((s) => s.label).join(", ") || tr("adminCourses.noSections")}{" "}{tr("adminCourses.faculty2")}{" "}{o.faculty.map((f) => f.full_name).join(", ") || tr("adminCourses.none")}
              </p>
              {canEdit && o.registration_mode === "selected" && (
                <AsyncView state={eligible} isEmpty={(d) => d.length === 0} empty={<p className="muted text-sm">{tr("adminCourses.everyEligibleStudentIsRegistered")}</p>}>
                  {(rows) => (
                    <div className="stack gap-2">
                      <div className="row gap-2" style={{ justifyContent: "space-between" }}>
                        <strong>{tr("adminCourses.eligibleStudents", { length: rows.length })}</strong>
                        <div className="row gap-2">
                          <Button size="sm" variant="secondary" onClick={() => setPicked(picked.length === rows.length ? [] : rows.map((r) => r.student_user_id))}>
                            {picked.length === rows.length ? tr("adminCourses.clear") : tr("adminCourses.selectAll")}
                          </Button>
                          <Button
                            size="sm"
                            disabled={picked.length === 0}
                            loading={busy}
                            onClick={() =>
                              void call(async () => {
                                const r = await api<{ registered: number }>(`${base}/registrations`, {
                                  method: "POST",
                                  body: { student_user_ids: picked },
                                });
                                setPicked([]);
                                return `${r.registered} student(s) registered.`;
                              }, tr("adminCourses.couldNotRegisterTheStudents"))
                            }
                          >
                            {tr("adminCourses.registerSelected", { length: picked.length })}
                          </Button>
                        </div>
                      </div>
                      <Table columns={["", tr("adminCourses.rollNo"), tr("adminCourses.name"), tr("adminCourses.section")]}>
                        {rows.map((s) => (
                          <tr key={s.student_user_id}>
                            <td>
                              <input
                                type="checkbox"
                                checked={picked.includes(s.student_user_id)}
                                onChange={(e) =>
                                  setPicked(e.target.checked ? [...picked, s.student_user_id] : picked.filter((x) => x !== s.student_user_id))
                                }
                                aria-label={tr("adminCourses.choose", { v: s.roll_number ?? s.full_name })}
                              />
                            </td>
                            <td className="mono">{s.roll_number ?? none}</td>
                            <td>{s.full_name}</td>
                            <td>{s.section ?? none}</td>
                          </tr>
                        ))}
                      </Table>
                    </div>
                  )}
                </AsyncView>
              )}
              <strong>{tr("adminCourses.registeredStudents", { length: o.students.length })}</strong>
              {o.students.length === 0 ? (
                <p className="muted text-sm">{tr("adminCourses.noStudentsRegisteredYet")}</p>
              ) : (
                <Table columns={canEdit ? [tr("adminCourses.rollNo"), tr("adminCourses.name"), tr("adminCourses.section"), ""] : [tr("adminCourses.rollNo"), tr("adminCourses.name"), tr("adminCourses.section")]}>
                  {o.students.map((s) => (
                    <tr key={s.student_user_id}>
                      <td className="mono">{s.roll_number ?? none}</td>
                      <td>{s.full_name}</td>
                      <td>{s.section ?? none}</td>
                      {canEdit && (
                        <td>
                          <Button size="sm" variant="secondary" onClick={() => setDropping(s)} aria-label={tr("adminCourses.drop2", { v: s.roll_number ?? s.full_name })}>
                            {tr("adminCourses.drop")}
                          </Button>
                        </td>
                      )}
                    </tr>
                  ))}
                </Table>
              )}
            </div>
            <ConfirmDialog
              open={dropping !== null}
              onClose={() => setDropping(null)}
              onConfirm={() => {
                const s = dropping;
                setDropping(null);
                if (s)
                  void call(async () => {
                    await api(`${base}/registrations/${s.student_user_id}`, { method: "DELETE" });
                    return `${s.full_name} dropped from the course.`;
                  }, tr("adminCourses.couldNotDropTheStudent"));
              }}
              title={tr("adminCourses.dropStudent")}
              message={dropping ? tr("adminCourses.dropFromThisCourseEarlier", { full_name: dropping.full_name }) : ""}
              confirmLabel={tr("adminCourses.drop")}
              tone="danger"
            />
            <ConfirmDialog
              open={deleting}
              onClose={() => setDeleting(false)}
              onConfirm={async () => {
                setDeleting(false);
                try {
                  await api(base, { method: "DELETE" });
                  toast.push(tr("adminCourses.offeringDeleted"), "success");
                  onDeleted();
                } catch (err) {
                  toast.push(msg(err, tr("adminCourses.couldNotDeleteTheOffering")), "error");
                }
              }}
              title={tr("adminCourses.deleteOffering")}
              message={tr("adminCourses.deleteThisOfferingAndIts")}
              confirmLabel={tr("adminCourses.delete")}
              tone="danger"
            />
          </>
        )}
      </AsyncView>
    </Card>
  );
}
