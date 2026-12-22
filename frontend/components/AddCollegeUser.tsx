"use client";

import { type FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { tokenLink } from "@/lib/urlToken";
import { Icon } from "@/components/icons";
import { Alert, Button, Dialog, Field, Input, Select, useToast } from "@/components/ui";
import { tr } from "@/lib/i18n";

type SectionOpt = { id: number; name: string };
type BatchOpt = { id: number; name: string; current_semester: number | null; sections: SectionOpt[] };
type ProgrammeOpt = { id: number; code: string; name: string; semesters: number; batches: BatchOpt[] };
type Options = { departments: { id: number; name: string; code: string | null }[]; programmes: ProgrammeOpt[] };

type Created = {
  user_id: number;
  full_name: string;
  institution_code: string;
  roll_number: string | null;
  email_sent: boolean;
  sent_to?: string;
  token?: string;
};

type Kind = "staff" | "student";

/**
 * US-44: the Super Admin creates a staff member or student in one college.
 * Staff get a set-password email (or a one-time link when email is off);
 * students get a one-time link unless an email was given and delivered.
 */
export function AddCollegeUserDialog({
  college,
  onClose,
}: {
  college: { id: number; name: string; code: string };
  onClose: () => void;
}) {
  const toast = useToast();
  const [options, setOptions] = useState<Options | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [kind, setKind] = useState<Kind>("staff");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [collegeAdmin, setCollegeAdmin] = useState(false);
  const [faculty, setFaculty] = useState(true);
  const [reviewer, setReviewer] = useState(false);
  const [department, setDepartment] = useState("");
  const [roll, setRoll] = useState("");
  const [programme, setProgramme] = useState("");
  const [batch, setBatch] = useState("");
  const [section, setSection] = useState("");
  const [semester, setSemester] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [created, setCreated] = useState<Created | null>(null);

  useEffect(() => {
    api<Options>(`/admin/institutions/${college.id}/user-options`)
      .then(setOptions)
      .catch((err) => setLoadError(err instanceof Error ? err.message : tr("addCollegeUser.couldNotLoadTheColleges")));
  }, [college.id]);

  const prog = useMemo(() => options?.programmes.find((p) => String(p.id) === programme), [options, programme]);
  const bat = useMemo(() => prog?.batches.find((b) => String(b.id) === batch), [prog, batch]);

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    setError(null);
    if (!name.trim()) return setError(tr("addCollegeUser.enterThePersonsName"));
    const body: Record<string, unknown> = { full_name: name.trim(), email: email.trim() || null };
    if (kind === "staff") {
      const roles = [collegeAdmin && "institution_admin", faculty && "teacher"].filter(Boolean);
      if (roles.length === 0 && !reviewer) return setError(tr("addCollegeUser.chooseAtLeastOneRole"));
      if (!email.trim()) return setError(tr("addCollegeUser.staffAccountsNeedAnEmail"));
      Object.assign(body, { roles, central_reviewer: reviewer, department_id: department ? Number(department) : null });
    } else {
      if (!roll.trim() || !programme || !batch || !section) return setError(tr("addCollegeUser.enterTheRollNumberAnd"));
      Object.assign(body, {
        roles: ["student"],
        roll_number: roll.trim(),
        programme_id: Number(programme),
        batch_id: Number(batch),
        section_id: Number(section),
        current_semester: semester ? Number(semester) : null,
      });
    }
    setSaving(true);
    try {
      const res = await api<Created>(`/admin/institutions/${college.id}/users`, { method: "POST", body });
      setCreated(res);
      toast.push(tr("addCollegeUser.addedTo", { full_name: res.full_name, name: college.name }), "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("addCollegeUser.couldNotCreateTheUser"));
    } finally {
      setSaving(false);
    }
  }

  if (created) {
    const link = created.token ? tokenLink("/reset-password", created.token) : null;
    return (
      <Dialog open onClose={onClose} title={tr("addCollegeUser.userCreated")} actions={<Button onClick={onClose}>{tr("addCollegeUser.done")}</Button>}>
        <div className="stack gap-3">
          {created.email_sent ? (
            <Alert tone="success">{tr("addCollegeUser.aSetPasswordEmailWas", { sent_to: created.sent_to })}</Alert>
          ) : (
            <>
              <Alert tone="info">{tr("addCollegeUser.emailWasNotSentGive", { full_name: created.full_name })}</Alert>
              <Input readOnly value={link ?? ""} className="mono text-xs" onFocus={(e) => e.currentTarget.select()} aria-label={tr("addCollegeUser.oneTimeLink")} />
              <div>
                <Button
                  variant="secondary"
                  size="sm"
                  icon={<Icon.FileText size={14} />}
                  onClick={() => {
                    void navigator.clipboard?.writeText(link ?? "").then(
                      () => toast.push(tr("addCollegeUser.linkCopied"), "success"),
                      () => toast.push(tr("addCollegeUser.copyFailedSelectTheLink"), "error"),
                    );
                  }}
                >
                  {tr("addCollegeUser.copyLink")}
                </Button>
              </div>
            </>
          )}
          {created.roll_number && (
            <p className="muted text-sm" style={{ margin: 0 }}>
              {tr("addCollegeUser.afterSettingAPasswordThe")}{" "}<span className="mono">{created.institution_code}</span>{" "}{tr("addCollegeUser.andRollNumber")}{" "}
              <span className="mono">{created.roll_number}</span>.
            </p>
          )}
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("addCollegeUser.addAUserTo", { name: college.name })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            {tr("addCollegeUser.cancel")}
          </Button>
          <Button onClick={() => submit()} loading={saving} disabled={!options}>
            {tr("addCollegeUser.createUser")}
          </Button>
        </>
      }
    >
      {loadError ? (
        <Alert tone="error">{loadError}</Alert>
      ) : (
        <form onSubmit={submit} noValidate className="stack gap-3">
          <div className="row gap-4 wrap" role="radiogroup" aria-label={tr("addCollegeUser.accountType")}>
            <label className="row gap-2 text-sm">
              <input type="radio" name="kind" checked={kind === "staff"} onChange={() => setKind("staff")} />{" "}{tr("addCollegeUser.staff")}
            </label>
            <label className="row gap-2 text-sm">
              <input type="radio" name="kind" checked={kind === "student"} onChange={() => setKind("student")} />{" "}{tr("addCollegeUser.student")}
            </label>
          </div>
          <Field label={tr("addCollegeUser.fullName")} htmlFor="cu-name">
            <Input id="cu-name" value={name} onChange={(e) => setName(e.target.value)} autoFocus />
          </Field>
          <Field label={kind === "staff" ? tr("addCollegeUser.email") : tr("addCollegeUser.emailOptional")} htmlFor="cu-email">
            <Input id="cu-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          {kind === "staff" ? (
            <>
              <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
                <legend className="text-sm strong">{tr("addCollegeUser.roles")}</legend>
                <label className="row gap-2 text-sm">
                  <input type="checkbox" checked={collegeAdmin} onChange={(e) => setCollegeAdmin(e.target.checked)} />{" "}{tr("addCollegeUser.collegeAdmin")}
                </label>
                <label className="row gap-2 text-sm">
                  <input type="checkbox" checked={faculty} onChange={(e) => setFaculty(e.target.checked)} />{" "}{tr("addCollegeUser.faculty")}
                </label>
                <label className="row gap-2 text-sm">
                  <input type="checkbox" checked={reviewer} onChange={(e) => setReviewer(e.target.checked)} />{" "}{tr("addCollegeUser.centralAcademicReviewerPlatform")}
                </label>
              </fieldset>
              <Field label={tr("addCollegeUser.departmentOptional")} htmlFor="cu-dept">
                <Select id="cu-dept" value={department} onChange={(e) => setDepartment(e.target.value)}>
                  <option value="">{tr("addCollegeUser.none")}</option>
                  {options?.departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </Select>
              </Field>
            </>
          ) : (
            <>
              <Field label={tr("addCollegeUser.rollNumber")} htmlFor="cu-roll">
                <Input id="cu-roll" value={roll} onChange={(e) => setRoll(e.target.value)} />
              </Field>
              {options && options.programmes.length === 0 && (
                <Alert tone="warning">{tr("addCollegeUser.thisCollegeHasNoProgrammes")}</Alert>
              )}
              <Field label={tr("addCollegeUser.programme")} htmlFor="cu-prog">
                <Select
                  id="cu-prog"
                  value={programme}
                  onChange={(e) => {
                    setProgramme(e.target.value);
                    setBatch("");
                    setSection("");
                  }}
                >
                  <option value="">{tr("addCollegeUser.choose")}</option>
                  {options?.programmes.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.code} · {p.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label={tr("addCollegeUser.batch")} htmlFor="cu-batch">
                <Select
                  id="cu-batch"
                  value={batch}
                  disabled={!prog}
                  onChange={(e) => {
                    setBatch(e.target.value);
                    setSection("");
                  }}
                >
                  <option value="">{tr("addCollegeUser.choose")}</option>
                  {prog?.batches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label={tr("addCollegeUser.section")} htmlFor="cu-section">
                <Select id="cu-section" value={section} disabled={!bat} onChange={(e) => setSection(e.target.value)}>
                  <option value="">{tr("addCollegeUser.choose")}</option>
                  {bat?.sections.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label={tr("addCollegeUser.semesterOptional")} htmlFor="cu-sem" hint={bat?.current_semester ? tr("addCollegeUser.defaultsToTheBatchsSemester", { current_semester: bat.current_semester }) : undefined}>
                <Select id="cu-sem" value={semester} disabled={!prog} onChange={(e) => setSemester(e.target.value)}>
                  <option value="">{tr("addCollegeUser.batchDefault")}</option>
                  {prog &&
                    Array.from({ length: prog.semesters }, (_, i) => i + 1).map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                </Select>
              </Field>
            </>
          )}
          {error && <Alert tone="error">{error}</Alert>}
        </form>
      )}
    </Dialog>
  );
}
