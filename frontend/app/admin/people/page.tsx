"use client";

import { StudentRecords } from "@/components/Cohorts";
import Link from "next/link";
import { useMemo, useState } from "react";
import { api } from "@/lib/api";
import { tokenLink } from "@/lib/urlToken";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import {
  Alert,
  AsyncView,
  Badge,
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  Dialog,
  EmptyState,
  Field,
  Input,
  Select,
  Stat,
  StatusBadge,
  Table,
  Tabs,
  Textarea,
  useAsync,
  useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";

type ClassGroupRow = { id: number; name: string; kind: string };
type RosterResult = {
  import_id: number;
  status: string;
  total_rows: number;
  valid_rows: number;
  error_rows: number;
  errors: { row: number; message: string }[];
  committed: boolean;
};
type Member = {
  user_id: number;
  full_name: string;
  email: string | null;
  register_number: string | null;
  roles: string[];
  status: string;
  joined_at: string;
  /** Programme, batch and section (US-30); null while not placed. */
  placement?: { programme: string | null; batch: string | null; section: string | null } | null;
  enrollments: { enrollment_id: number; class_group_id: number; class_group_name: string }[];
};
type Assignment = {
  id: number;
  teacher_user_id: number;
  teacher_name: string;
  class_group_id: number;
  class_group_name: string;
};

export default function PeoplePage() {
  const me = useMe();
  const institutionId = me.active_institution_id;
  const [placing, setPlacing] = useState("");
  const [tab, setTab] = useState<"students" | "records" | "staff" | "invite" | "roster">("students");

  if (!institutionId) {
    return (
      <>
        <PageHeaderLocal />
        <Card>
          <p className="muted">{tr("adminPeople.noInstitutionIsLinkedTo")}</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeaderLocal />
      <Tabs
        tabs={[
          { id: "students", label: tr("adminPeople.students") },
          { id: "records", label: tr("adminPeople.studentRecords") },
          { id: "staff", label: tr("adminPeople.facultyAssignments") },
          { id: "invite", label: tr("adminPeople.invitations") },
          { id: "roster", label: tr("adminPeople.rosterImport") },
        ]}
        value={tab}
        onChange={(next) => {
          setPlacing("");
          setTab(next);
        }}
      />
      {tab === "students" && (
        <StudentsTab
          institutionId={institutionId}
          myId={me.id}
          onPlace={(m) => {
            setPlacing(m.register_number ?? m.full_name);
            setTab("records");
          }}
        />
      )}
      {tab === "records" && <StudentRecords institutionId={institutionId} initialQuery={placing} />}
      {tab === "staff" && <StaffTab institutionId={institutionId} myId={me.id} />}
      {tab === "invite" && <InviteTab institutionId={institutionId} />}
      {tab === "roster" && <RosterTab institutionId={institutionId} />}
    </>
  );
}

function PageHeaderLocal() {
  return (
    <div className="page-header">
      <div>
        <h1 className="page-title">{tr("adminPeople.people")}</h1>
        <p className="page-subtitle">{tr("adminPeople.approveAndEnrollStudentsAssign")}</p>
      </div>
    </div>
  );
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback;
}

/** Shows a one-time link (invitation or password set-up) for the admin to hand over. */
function LinkDialog({ title, link, note, onClose }: { title: string; link: string; note: string; onClose: () => void }) {
  const toast = useToast();
  return (
    <Dialog
      open
      onClose={onClose}
      title={title}
      actions={
        <>
          <Button
            variant="secondary"
            icon={<Icon.FileText size={16} />}
            onClick={() => {
              void navigator.clipboard?.writeText(link).then(
                () => toast.push(tr("adminPeople.linkCopied"), "success"),
                () => toast.push(tr("adminPeople.copyFailedSelectTheLink"), "error"),
              );
            }}
          >
            {tr("adminPeople.copyLink")}
          </Button>
          <Button onClick={onClose}>{tr("adminPeople.done")}</Button>
        </>
      }
    >
      <div className="stack gap-3">
        <Input readOnly value={link} className="mono text-xs" onFocus={(e) => e.currentTarget.select()} aria-label={tr("adminPeople.oneTimeLink")} />
        <p className="muted text-sm" style={{ margin: 0 }}>{note}</p>
      </div>
    </Dialog>
  );
}

function useAccessLink(institutionId: number) {
  const toast = useToast();
  const [link, setLink] = useState<{ name: string; url: string } | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  async function issue(m: Member) {
    setBusyId(m.user_id);
    try {
      const res = await api<{ token?: string; email_sent?: boolean; sent_to?: string }>(
        `/institutions/${institutionId}/members/${m.user_id}/access-link`,
        { method: "POST" },
      );
      if (res.email_sent || !res.token) {
        toast.push(tr("adminPeople.passwordLinkEmailedToIt", { v: res.sent_to ?? m.full_name }), "success");
      } else {
        setLink({ name: m.full_name, url: tokenLink("/reset-password", res.token) });
      }
    } catch (err) {
      toast.push(errorText(err, tr("adminPeople.couldNotCreateTheLink")), "error");
    } finally {
      setBusyId(null);
    }
  }
  const dialog = link && (
    <LinkDialog
      title={tr("adminPeople.passwordLinkFor", { name: link.name })}
      link={link.url}
      note={tr("adminPeople.shareThisWithTheMember")}
      onClose={() => setLink(null)}
    />
  );
  return { issue, busyId, dialog };
}

function StudentsTab({
  institutionId,
  myId,
  onPlace,
}: {
  institutionId: number;
  myId: number;
  /** Opens the student's record, where programme, batch and section are set. */
  onPlace: (m: Member) => void;
}) {
  const toast = useToast();
  const [filter, setFilter] = useState<"pending" | "active" | "disabled" | "">("");
  const [query, setQuery] = useState("");
  const members = useAsync<Member[]>(
    () => api(`/institutions/${institutionId}/members?role=student${filter ? `&status=${filter}` : ""}`),
    [institutionId, filter],
  );
  const groups = useAsync<ClassGroupRow[]>(() => api(`/institutions/${institutionId}/class-groups`), [institutionId]);
  const pendingCount = useAsync<Member[]>(
    () => api(`/institutions/${institutionId}/members?role=student&status=pending`),
    [institutionId],
  );
  const access = useAccessLink(institutionId);
  const [busy, setBusy] = useState<number | null>(null);
  const [rejecting, setRejecting] = useState<Member | null>(null);
  const [enrolling, setEnrolling] = useState<Member | null>(null);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const rows = members.data ?? [];
    if (!q) return rows;
    return rows.filter((m) =>
      [m.full_name, m.register_number ?? "", m.email ?? ""].some((v) => v.toLowerCase().includes(q)),
    );
  }, [members.data, query]);

  async function refresh() {
    await Promise.all([members.reload(), pendingCount.reload()]);
  }

  async function approve(m: Member) {
    setBusy(m.user_id);
    try {
      await api(`/institutions/${institutionId}/memberships/approve`, { method: "POST", body: { user_id: m.user_id } });
      toast.push(tr("adminPeople.approved", { full_name: m.full_name }), "success");
      await refresh();
    } catch (err) {
      toast.push(errorText(err, tr("adminPeople.couldNotApprove")), "error");
    } finally {
      setBusy(null);
    }
  }

  async function reject() {
    if (!rejecting) return;
    setBusy(rejecting.user_id);
    try {
      await api(`/institutions/${institutionId}/memberships/reject`, { method: "POST", body: { user_id: rejecting.user_id } });
      toast.push(tr("adminPeople.sRegistrationWasRejected", { full_name: rejecting.full_name }), "success");
      setRejecting(null);
      await refresh();
    } catch (err) {
      toast.push(errorText(err, tr("adminPeople.couldNotReject")), "error");
    } finally {
      setBusy(null);
    }
  }

  const pending = pendingCount.data?.length ?? 0;

  return (
    <div className="stack gap-4">
      {pending > 0 && filter !== "pending" && (
        <Alert tone="warning">
          {tr("adminPeople.studentRegistration", { pending })}{" "}
          <button type="button" className="link-button" onClick={() => setFilter("pending")}>{tr("adminPeople.showPending")}</button>
        </Alert>
      )}
      <Card pad={false}>
        <CardHeader
          title={tr("adminPeople.students")}
          action={
            <div className="row gap-2 wrap">
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={tr("adminPeople.searchNameOrRegisterNo")}
                aria-label={tr("adminPeople.searchStudents")}
                style={{ width: 220 }}
              />
              <Select value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)} aria-label={tr("adminPeople.statusFilter")} style={{ width: 150 }}>
                <option value="">{tr("adminPeople.allStatuses")}</option>
                <option value="pending">{tr("adminPeople.pendingApproval")}</option>
                <option value="active">{tr("adminPeople.active")}</option>
                <option value="disabled">{tr("adminPeople.rejectedDisabled")}</option>
              </Select>
            </div>
          }
        />
        <AsyncView
          state={members}
          isEmpty={() => visible.length === 0}
          empty={<EmptyState title={tr("adminPeople.noStudentsFound")}>{tr("adminPeople.inviteStudentsLetThemSelf")}</EmptyState>}
        >
          {() => (
            <Table columns={[tr("adminPeople.name"), tr("adminPeople.registerNo"), tr("adminPeople.status"), tr("adminPeople.section"), tr("adminPeople.actions")]}>
              {visible.map((m) => (
                <tr key={m.user_id}>
                  <td>
                    <div className="strong">{m.full_name}</div>
                    {m.email && <div className="muted text-xs">{m.email}</div>}
                  </td>
                  <td className="mono">{m.register_number ?? "—"}</td>
                  <td><StatusBadge status={m.status === "disabled" ? "rejected" : m.status} /></td>
                  <td>
                    {m.placement
                      ? <Badge>{[m.placement.programme, m.placement.batch, m.placement.section].filter(Boolean).join(" · ")}</Badge>
                      : m.enrollments.length
                      ? m.enrollments.map((e) => <Badge key={e.enrollment_id}>{e.class_group_name}</Badge>)
                      : <span className="muted">{tr("adminPeople.notPlaced")}</span>}
                  </td>
                  <td>
                    <div className="row gap-2 wrap">
                      {m.status === "pending" ? (
                        <>
                          <Button size="sm" variant="success" loading={busy === m.user_id} onClick={() => approve(m)}>{tr("adminPeople.approve")}</Button>
                          <Button size="sm" variant="ghost" disabled={busy === m.user_id} onClick={() => setRejecting(m)}>{tr("adminPeople.reject")}</Button>
                        </>
                      ) : m.status === "active" ? (
                        <>
                          {!m.placement && (
                            <Button size="sm" variant="secondary" onClick={() => onPlace(m)}>{tr("adminPeople.setSection")}</Button>
                          )}
                          {/* Only colleges that still use the old sections. */}
                          {!m.placement && (groups.data ?? []).length > 0 && (
                            <Button size="sm" variant="ghost" onClick={() => setEnrolling(m)}>
                              {m.enrollments.length ? tr("adminPeople.moveClass") : tr("adminPeople.enroll")}
                            </Button>
                          )}
                          {m.user_id !== myId && (
                            <Button size="sm" variant="ghost" loading={access.busyId === m.user_id} onClick={() => access.issue(m)}>
                              {tr("adminPeople.passwordLink")}
                            </Button>
                          )}
                        </>
                      ) : (
                        <span className="muted text-sm">—</span>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </AsyncView>
      </Card>
      {access.dialog}
      <ConfirmDialog
        open={rejecting !== null}
        onClose={() => setRejecting(null)}
        onConfirm={reject}
        title={tr("adminPeople.rejectRegistration")}
        message={rejecting ? tr("adminPeople.willNotBeAbleTo", { full_name: rejecting.full_name, v: rejecting.register_number ?? "no register number" }) : ""}
        confirmLabel={tr("adminPeople.reject")}
        tone="danger"
        loading={rejecting !== null && busy === rejecting.user_id}
      />
      {enrolling && (
        <EnrollDialog
          institutionId={institutionId}
          member={enrolling}
          groups={groups.data ?? []}
          onClose={() => setEnrolling(null)}
          onDone={async () => {
            setEnrolling(null);
            await members.reload();
          }}
        />
      )}
    </div>
  );
}

function EnrollDialog({
  institutionId,
  member,
  groups,
  onClose,
  onDone,
}: {
  institutionId: number;
  member: Member;
  groups: ClassGroupRow[];
  onClose: () => void;
  onDone: () => Promise<void>;
}) {
  const toast = useToast();
  const current = member.enrollments[0];
  const [classGroupId, setClassGroupId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      if (current) {
        await api(`/institutions/${institutionId}/enrollments/transfer`, {
          method: "POST",
          body: { enrollment_id: current.enrollment_id, new_class_group_id: Number(classGroupId) },
        });
        toast.push(tr("adminPeople.moved", { full_name: member.full_name }), "success");
      } else {
        await api(`/institutions/${institutionId}/enrollments`, {
          method: "POST",
          body: { student_user_id: member.user_id, class_group_id: Number(classGroupId) },
        });
        toast.push(tr("adminPeople.enrolled", { full_name: member.full_name }), "success");
      }
      await onDone();
    } catch (err) {
      setError(errorText(err, tr("adminPeople.couldNotSaveTheEnrollment")));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={current ? tr("adminPeople.moveToAnotherClass", { full_name: member.full_name }) : tr("adminPeople.enroll2", { full_name: member.full_name })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>{tr("adminPeople.cancel")}</Button>
          <Button onClick={save} loading={busy} disabled={!classGroupId}>{current ? tr("adminPeople.move") : tr("adminPeople.enroll")}</Button>
        </>
      }
    >
      <div className="stack gap-3">
        {current && <p className="muted text-sm" style={{ margin: 0 }}>{tr("adminPeople.currentlyIn")}{" "}<strong>{current.class_group_name}</strong>{tr("adminPeople.theOldEnrollmentIsKept")}</p>}
        <Field label={tr("adminPeople.section")}>
          <Select value={classGroupId} onChange={(e) => setClassGroupId(e.target.value)} aria-label={tr("adminPeople.section")}>
            <option value="">{tr("adminPeople.selectASection")}</option>
            {groups
              .filter((g) => g.id !== current?.class_group_id)
              .map((g) => (
                <option key={g.id} value={g.id}>{g.name}</option>
              ))}
          </Select>
        </Field>
        {groups.length === 0 && <Alert tone="info">{tr("adminPeople.createASectionUnderAcademic")}</Alert>}
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}

function StaffTab({ institutionId, myId }: { institutionId: number; myId: number }) {
  const toast = useToast();
  const teachers = useAsync<Member[]>(() => api(`/institutions/${institutionId}/members?role=teacher`), [institutionId]);
  const assignments = useAsync<Assignment[]>(() => api(`/institutions/${institutionId}/teacher-assignments`), [institutionId]);
  const groups = useAsync<ClassGroupRow[]>(() => api(`/institutions/${institutionId}/class-groups`), [institutionId]);
  const access = useAccessLink(institutionId);
  const [teacherId, setTeacherId] = useState("");
  const [classGroupId, setClassGroupId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<Assignment | null>(null);

  async function assign(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(`/institutions/${institutionId}/teacher-assignments`, {
        method: "POST",
        body: { teacher_user_id: Number(teacherId), class_group_id: Number(classGroupId) },
      });
      toast.push(tr("adminPeople.facultyMemberAssigned"), "success");
      setClassGroupId("");
      await assignments.reload();
    } catch (err) {
      setError(errorText(err, tr("adminPeople.couldNotAssignTheFaculty")));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!removing) return;
    setBusy(true);
    try {
      await api(`/institutions/${institutionId}/teacher-assignments/${removing.id}`, { method: "DELETE" });
      toast.push(tr("adminPeople.assignmentRemoved"), "success");
      setRemoving(null);
      await assignments.reload();
    } catch (err) {
      toast.push(errorText(err, tr("adminPeople.couldNotRemoveTheAssignment")), "error");
    } finally {
      setBusy(false);
    }
  }

  // Sections of the old model; new colleges choose the faculty of each course.
  const oldModel = (groups.data ?? []).length > 0 || (assignments.data ?? []).length > 0;
  const activeTeachers = (teachers.data ?? []).filter((t) => t.status === "active");

  return (
    <div className="stack gap-6">
      <Alert tone="info">
        {tr("adminPeople.facultyWriteExamsFor")} <Link href="/admin/courses">{tr("adminPeople.openCourses")}</Link>
      </Alert>
      {oldModel && <Card pad={false}>
        <CardHeader title={tr("adminPeople.assignFacultyToASection")} />
        <form className="card-pad row gap-3 wrap" style={{ alignItems: "flex-end" }} onSubmit={assign}>
          <Field label={tr("adminPeople.facultyMember")}>
            <Select value={teacherId} onChange={(e) => setTeacherId(e.target.value)} aria-label={tr("adminPeople.facultyMember")} style={{ minWidth: 220 }}>
              <option value="">{tr("adminPeople.selectAFacultyMember")}</option>
              {activeTeachers.map((t) => (
                <option key={t.user_id} value={t.user_id}>{t.full_name}{t.email ? ` (${t.email})` : ""}</option>
              ))}
            </Select>
          </Field>
          <Field label={tr("adminPeople.section")}>
            <Select value={classGroupId} onChange={(e) => setClassGroupId(e.target.value)} aria-label={tr("adminPeople.section")} style={{ minWidth: 200 }}>
              <option value="">{tr("adminPeople.selectASection")}</option>
              {(groups.data ?? []).map((g) => (
                <option key={g.id} value={g.id}>{g.name}</option>
              ))}
            </Select>
          </Field>
          <Button type="submit" loading={busy} disabled={!teacherId || !classGroupId} icon={<Icon.Plus size={16} />}>{tr("adminPeople.assign")}</Button>
        </form>
        {error && <div className="card-pad" style={{ paddingTop: 0 }}><Alert tone="error">{error}</Alert></div>}
        <AsyncView
          state={assignments}
          isEmpty={(rows) => rows.length === 0}
          empty={<EmptyState title={tr("adminPeople.noAssignmentsYet")}>{tr("adminPeople.facultyCanOnlyCreateExams")}</EmptyState>}
        >
          {(rows) => (
            <Table columns={[tr("adminPeople.section"), tr("adminPeople.faculty"), ""]}>
              {rows.map((a) => (
                <tr key={a.id}>
                  <td className="strong">{a.class_group_name}</td>
                  <td>{a.teacher_name}</td>
                  <td style={{ textAlign: "right" }}>
                    <Button size="sm" variant="ghost" onClick={() => setRemoving(a)}>{tr("adminPeople.remove")}</Button>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </AsyncView>
      </Card>}

      <Card pad={false}>
        <CardHeader title={tr("adminPeople.faculty")} />
        <AsyncView
          state={teachers}
          isEmpty={(rows) => rows.length === 0}
          empty={<EmptyState title={tr("adminPeople.noFacultyYet")}>{tr("adminPeople.inviteFacultyFromTheInvitations")}</EmptyState>}
        >
          {(rows) => (
            <Table columns={[tr("adminPeople.name"), tr("adminPeople.email"), tr("adminPeople.status"), ""]}>
              {rows.map((t) => (
                <tr key={t.user_id}>
                  <td className="strong">{t.full_name}</td>
                  <td>{t.email ?? "—"}</td>
                  <td><StatusBadge status={t.status} /></td>
                  <td style={{ textAlign: "right" }}>
                    {t.status === "active" && t.user_id !== myId && (
                      <Button size="sm" variant="ghost" loading={access.busyId === t.user_id} onClick={() => access.issue(t)}>{tr("adminPeople.passwordLink")}</Button>
                    )}
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </AsyncView>
      </Card>
      {access.dialog}
      <ConfirmDialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        onConfirm={remove}
        title={tr("adminPeople.removeAssignment")}
        message={removing ? tr("adminPeople.willNoLongerBeAble", { teacher_name: removing.teacher_name, class_group_name: removing.class_group_name }) : ""}
        confirmLabel={tr("adminPeople.remove")}
        tone="danger"
        loading={busy}
      />
    </div>
  );
}

type InvitationRow = {
  id: number; email: string | null; role: string; register_number: string | null;
  status: "pending" | "accepted" | "revoked" | "expired"; expires_at: string; created_at: string;
  created_by_name: string | null;
};

/** US-22 (gap #9): every invitation with its status; revoke or re-send. */
function InvitationList({ institutionId, reloadKey, onLink }: { institutionId: number; reloadKey: number; onLink: (link: string) => void }) {
  const toast = useToast();
  const base = `/institutions/${institutionId}/invitations`;
  const [filter, setFilter] = useState("");
  const list = useAsync<InvitationRow[]>(() => api(filter ? `${base}?status=${filter}` : base), [base, filter, reloadKey]);
  const [revoking, setRevoking] = useState<InvitationRow | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const who = (r: InvitationRow) => r.email ?? r.register_number ?? tr("invitations.noEmail");

  async function revoke() {
    if (!revoking) return;
    setBusy(revoking.id);
    try {
      await api(`${base}/${revoking.id}/revoke`, { method: "POST" });
      toast.push(tr("invitations.revoked"), "success");
      setRevoking(null);
      await list.reload();
    } catch (err) {
      toast.push(errorText(err, tr("invitations.failed")), "error");
    } finally {
      setBusy(null);
    }
  }

  async function resend(r: InvitationRow) {
    setBusy(r.id);
    try {
      const res = await api<{ invitation_token?: string; email_sent?: boolean }>(`${base}/${r.id}/resend`, { method: "POST" });
      if (res.email_sent) toast.push(tr("invitations.resentTo", { email: r.email ?? "" }), "success");
      else if (res.invitation_token) onLink(tokenLink("/invite", res.invitation_token));
      await list.reload();
    } catch (err) {
      toast.push(errorText(err, tr("invitations.failed")), "error");
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card pad={false} style={{ gridColumn: "1 / -1" }}>
      <CardHeader
        title={tr("invitations.title")}
        action={
          <Select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label={tr("invitations.filter")}>
            <option value="">{tr("invitations.all")}</option>
            <option value="pending">{tr("invitations.pending")}</option>
            <option value="expired">{tr("invitations.expired")}</option>
            <option value="accepted">{tr("invitations.accepted")}</option>
            <option value="revoked">{tr("invitations.revokedFilter")}</option>
          </Select>
        }
      />
      <AsyncView state={list}>
        {(rows) => rows.length === 0 ? (
          <p className="muted text-sm card-pad">{tr("invitations.none")}</p>
        ) : (
          <Table columns={[tr("invitations.who"), tr("adminPeople.role"), tr("invitations.status"), tr("invitations.expires"), tr("invitations.sentBy"), ""]}>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="strong">{who(r)}</td>
                <td>{r.role === "teacher" ? tr("adminPeople.faculty") : tr("adminPeople.student")}</td>
                <td><StatusBadge status={r.status} /></td>
                <td className="tabular">{new Date(r.expires_at).toLocaleDateString()}</td>
                <td>{r.created_by_name ?? "—"}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  {(r.status === "pending" || r.status === "expired") && (
                    <div className="row gap-2">
                      <Button size="sm" variant="secondary" loading={busy === r.id} onClick={() => void resend(r)}
                        aria-label={tr("invitations.resendFor", { who: who(r) })}>
                        {tr("invitations.resend")}
                      </Button>
                      <Button size="sm" variant="ghost" disabled={busy === r.id} onClick={() => setRevoking(r)}
                        aria-label={tr("invitations.revokeFor", { who: who(r) })}>
                        {tr("invitations.revoke")}
                      </Button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </AsyncView>
      <ConfirmDialog
        open={revoking !== null}
        onClose={() => setRevoking(null)}
        onConfirm={revoke}
        title={tr("invitations.revokeTitle")}
        message={revoking ? tr("invitations.revokeMessage", { who: who(revoking) }) : ""}
        confirmLabel={tr("invitations.revoke")}
        tone="danger"
        loading={busy !== null}
      />
    </Card>
  );
}

function InviteTab({ institutionId }: { institutionId: number }) {
  const toast = useToast();
  const [reloadKey, setReloadKey] = useState(0);
  const [role, setRole] = useState("teacher");
  const [email, setEmail] = useState("");
  const [registerNumber, setRegisterNumber] = useState("");
  const [busy, setBusy] = useState(false);
  const [link, setLink] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const sentTo = email.trim();
      const res = await api<{ invitation_token?: string; email_sent?: boolean }>(`/institutions/${institutionId}/invitations`, {
        method: "POST",
        body: {
          role,
          email: email.trim() || null,
          register_number: role === "student" ? registerNumber.trim() || null : null,
        },
      });
      if (res.email_sent) {
        toast.push(tr("adminPeople.invitationSentTo", { sentTo }), "success");
      } else {
        toast.push(tr("adminPeople.invitationCreated"), "success");
        if (res.invitation_token) setLink(tokenLink("/invite", res.invitation_token));
      }
      setReloadKey((k) => k + 1);
      setEmail("");
      setRegisterNumber("");
    } catch (err) {
      setError(errorText(err, tr("adminPeople.couldNotCreateInvitation")));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid grid-cards" style={{ alignItems: "start" }}>
      <Card pad={false}>
        <CardHeader title={tr("adminPeople.inviteAMember")} />
        <form className="card-pad stack gap-4" onSubmit={submit}>
          <Field label={tr("adminPeople.role")}>
            <Select value={role} onChange={(e) => setRole(e.target.value)} aria-label={tr("adminPeople.role")}>
              <option value="teacher">{tr("adminPeople.faculty")}</option>
              <option value="student">{tr("adminPeople.student")}</option>
            </Select>
          </Field>
          <Field label={tr("adminPeople.emailOptional")}>
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder={tr("adminPeople.memberInstitutionEdu")} aria-label={tr("adminPeople.email")} />
          </Field>
          {role === "student" && (
            <Field label={tr("adminPeople.registerNumber")} hint={tr("adminPeople.theStudentSignsInWith")}>
              <Input value={registerNumber} onChange={(e) => setRegisterNumber(e.target.value)} aria-label={tr("adminPeople.registerNumber")} />
            </Field>
          )}
          {error && <Alert tone="error">{error}</Alert>}
          <div>
            <Button type="submit" loading={busy} icon={<Icon.Plus size={16} />}>{tr("adminPeople.createInvitation")}</Button>
          </div>
        </form>
      </Card>
      <Card>
        <div className="row gap-3 items-start">
          <Icon.Info size={18} />
          <p className="muted text-sm" style={{ margin: 0 }}>
            {tr("adminPeople.withAnEmailAddressThe")}
          </p>
        </div>
      </Card>
      <InvitationList institutionId={institutionId} reloadKey={reloadKey} onLink={setLink} />
      {link && (
        <LinkDialog
          title={tr("adminPeople.invitationLink")}
          link={link}
          note={tr("adminPeople.shareThisLinkPrivatelyWith")}
          onClose={() => setLink(null)}
        />
      )}
    </div>
  );
}

function RosterTab({ institutionId }: { institutionId: number }) {
  const toast = useToast();
  const [csv, setCsv] = useState("");
  const [classCode, setClassCode] = useState("");
  const [preview, setPreview] = useState<RosterResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(commit: boolean) {
    setBusy(true);
    setError(null);
    try {
      const res = await api<RosterResult>(`/institutions/${institutionId}/roster/import`, {
        method: "POST",
        body: { csv_text: csv, class_group_code: classCode.trim() || null, commit },
      });
      setPreview(res);
      if (commit) toast.push(tr("adminPeople.importedRows", { valid_rows: res.valid_rows }), "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminPeople.rosterImportFailed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack gap-6">
      <Card pad={false}>
        <CardHeader title={tr("adminPeople.importRosterFromCsv")} />
        <div className="card-pad stack gap-4">
          <Field label={tr("adminPeople.sectionCodeOptional")}>
            <Input value={classCode} onChange={(e) => setClassCode(e.target.value)} placeholder={tr("adminPeople.eGCse1a")} aria-label={tr("adminPeople.sectionCode")} style={{ maxWidth: 260 }} />
          </Field>
          <Field label={tr("adminPeople.csvContent")} hint={tr("adminPeople.pasteRosterRowsValidateFirst")}>
            <Textarea
              value={csv}
              onChange={(e) => setCsv(e.target.value)}
              style={{ minHeight: 160, fontFamily: "var(--font-mono)", fontSize: "var(--text-sm)" }}
              placeholder={tr("adminPeople.registerNumberFullNameEmail")}
              aria-label={tr("adminPeople.csvContent")}
            />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <div className="row gap-3 wrap">
            <Button variant="secondary" onClick={() => run(false)} loading={busy} disabled={!csv.trim()} icon={<Icon.Search size={16} />}>
              {tr("adminPeople.validatePreview")}
            </Button>
            <Button
              onClick={() => run(true)}
              loading={busy}
              disabled={!csv.trim() || !preview || preview.error_rows > 0}
              icon={<Icon.Upload size={16} />}
            >
              {tr("adminPeople.commitImport")}
            </Button>
          </div>
          {preview && preview.error_rows > 0 && (
            <Alert tone="warning">{tr("adminPeople.resolveTheErrorRowS", { error_rows: preview.error_rows })}</Alert>
          )}
        </div>
      </Card>

      {preview && (
        <Card pad={false}>
          <CardHeader
            title={tr("adminPeople.import", { import_id: preview.import_id })}
            action={<Badge tone={preview.committed ? "success" : "warning"} dot>{preview.committed ? tr("adminPeople.committed") : tr("adminPeople.preview")}</Badge>}
          />
          <div className="card-pad stack gap-4">
            <div className="grid grid-stats">
              <Stat label={tr("adminPeople.totalRows")} value={preview.total_rows} icon={<Icon.FileText size={18} />} />
              <Stat label={tr("adminPeople.valid")} value={preview.valid_rows} icon={<Icon.CheckCircle size={18} />} />
              <Stat label={tr("adminPeople.errors")} value={preview.error_rows} icon={<Icon.AlertCircle size={18} />} />
            </div>
            {preview.errors.length > 0 && (
              <Table columns={[tr("adminPeople.row"), tr("adminPeople.error")]}>
                {preview.errors.map((er, i) => (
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
    </div>
  );
}
