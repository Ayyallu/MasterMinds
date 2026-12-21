"use client";

import { StudentRecords } from "@/components/Cohorts";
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
  const [tab, setTab] = useState<"students" | "records" | "staff" | "invite" | "roster">("students");

  if (!institutionId) {
    return (
      <>
        <PageHeaderLocal />
        <Card>
          <p className="muted">No institution is linked to your account.</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeaderLocal />
      <Tabs
        tabs={[
          { id: "students", label: "Students" },
          { id: "records", label: "Student records" },
          { id: "staff", label: "Faculty & assignments" },
          { id: "invite", label: "Invitations" },
          { id: "roster", label: "Roster import" },
        ]}
        value={tab}
        onChange={setTab}
      />
      {tab === "students" && <StudentsTab institutionId={institutionId} myId={me.id} />}
      {tab === "records" && <StudentRecords institutionId={institutionId} />}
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
        <h1 className="page-title">People</h1>
        <p className="page-subtitle">Approve and enroll students, assign faculty, send invitations and import rosters.</p>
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
                () => toast.push("Link copied.", "success"),
                () => toast.push("Copy failed — select the link and copy it manually.", "error"),
              );
            }}
          >
            Copy link
          </Button>
          <Button onClick={onClose}>Done</Button>
        </>
      }
    >
      <div className="stack gap-3">
        <Input readOnly value={link} className="mono text-xs" onFocus={(e) => e.currentTarget.select()} aria-label="One-time link" />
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
        toast.push(`Password link emailed to ${res.sent_to ?? m.full_name}. It expires in 7 days.`, "success");
      } else {
        setLink({ name: m.full_name, url: tokenLink("/reset-password", res.token) });
      }
    } catch (err) {
      toast.push(errorText(err, "Could not create the link."), "error");
    } finally {
      setBusyId(null);
    }
  }
  const dialog = link && (
    <LinkDialog
      title={`Password link for ${link.name}`}
      link={link.url}
      note="Share this with the member privately. It lets them set their own password, works once and expires in 7 days. Students added by a roster import use it to activate their account."
      onClose={() => setLink(null)}
    />
  );
  return { issue, busyId, dialog };
}

function StudentsTab({ institutionId, myId }: { institutionId: number; myId: number }) {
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
      toast.push(`${m.full_name} approved.`, "success");
      await refresh();
    } catch (err) {
      toast.push(errorText(err, "Could not approve."), "error");
    } finally {
      setBusy(null);
    }
  }

  async function reject() {
    if (!rejecting) return;
    setBusy(rejecting.user_id);
    try {
      await api(`/institutions/${institutionId}/memberships/reject`, { method: "POST", body: { user_id: rejecting.user_id } });
      toast.push(`${rejecting.full_name}'s registration was rejected.`, "success");
      setRejecting(null);
      await refresh();
    } catch (err) {
      toast.push(errorText(err, "Could not reject."), "error");
    } finally {
      setBusy(null);
    }
  }

  const pending = pendingCount.data?.length ?? 0;

  return (
    <div className="stack gap-4">
      {pending > 0 && filter !== "pending" && (
        <Alert tone="warning">
          {pending} student registration{pending === 1 ? " is" : "s are"} waiting for approval.{" "}
          <button type="button" className="link-button" onClick={() => setFilter("pending")}>Show pending</button>
        </Alert>
      )}
      <Card pad={false}>
        <CardHeader
          title="Students"
          action={
            <div className="row gap-2 wrap">
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search name or register no."
                aria-label="Search students"
                style={{ width: 220 }}
              />
              <Select value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)} aria-label="Status filter" style={{ width: 150 }}>
                <option value="">All statuses</option>
                <option value="pending">Pending approval</option>
                <option value="active">Active</option>
                <option value="disabled">Rejected / disabled</option>
              </Select>
            </div>
          }
        />
        <AsyncView
          state={members}
          isEmpty={() => visible.length === 0}
          empty={<EmptyState title="No students found">Invite students, let them self-register, or import a roster.</EmptyState>}
        >
          {() => (
            <Table columns={["Name", "Register no.", "Status", "Section", "Actions"]}>
              {visible.map((m) => (
                <tr key={m.user_id}>
                  <td>
                    <div className="strong">{m.full_name}</div>
                    {m.email && <div className="muted text-xs">{m.email}</div>}
                  </td>
                  <td className="mono">{m.register_number ?? "—"}</td>
                  <td><StatusBadge status={m.status === "disabled" ? "rejected" : m.status} /></td>
                  <td>
                    {m.enrollments.length
                      ? m.enrollments.map((e) => <Badge key={e.enrollment_id}>{e.class_group_name}</Badge>)
                      : <span className="muted">Not enrolled</span>}
                  </td>
                  <td>
                    <div className="row gap-2 wrap">
                      {m.status === "pending" ? (
                        <>
                          <Button size="sm" variant="success" loading={busy === m.user_id} onClick={() => approve(m)}>Approve</Button>
                          <Button size="sm" variant="ghost" disabled={busy === m.user_id} onClick={() => setRejecting(m)}>Reject</Button>
                        </>
                      ) : m.status === "active" ? (
                        <>
                          <Button size="sm" variant="secondary" onClick={() => setEnrolling(m)}>
                            {m.enrollments.length ? "Move class" : "Enroll"}
                          </Button>
                          {m.user_id !== myId && (
                            <Button size="sm" variant="ghost" loading={access.busyId === m.user_id} onClick={() => access.issue(m)}>
                              Password link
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
        title="Reject registration?"
        message={rejecting ? `${rejecting.full_name} (${rejecting.register_number ?? "no register number"}) will not be able to sign in.` : ""}
        confirmLabel="Reject"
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
        toast.push(`${member.full_name} moved.`, "success");
      } else {
        await api(`/institutions/${institutionId}/enrollments`, {
          method: "POST",
          body: { student_user_id: member.user_id, class_group_id: Number(classGroupId) },
        });
        toast.push(`${member.full_name} enrolled.`, "success");
      }
      await onDone();
    } catch (err) {
      setError(errorText(err, "Could not save the enrollment."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={current ? `Move ${member.full_name} to another class` : `Enroll ${member.full_name}`}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={save} loading={busy} disabled={!classGroupId}>{current ? "Move" : "Enroll"}</Button>
        </>
      }
    >
      <div className="stack gap-3">
        {current && <p className="muted text-sm" style={{ margin: 0 }}>Currently in <strong>{current.class_group_name}</strong>. The old enrollment is kept in history.</p>}
        <Field label="Section">
          <Select value={classGroupId} onChange={(e) => setClassGroupId(e.target.value)} aria-label="Section">
            <option value="">Select a section…</option>
            {groups
              .filter((g) => g.id !== current?.class_group_id)
              .map((g) => (
                <option key={g.id} value={g.id}>{g.name}</option>
              ))}
          </Select>
        </Field>
        {groups.length === 0 && <Alert tone="info">Create a section under Academic structure first.</Alert>}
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
      toast.push("Faculty member assigned.", "success");
      setClassGroupId("");
      await assignments.reload();
    } catch (err) {
      setError(errorText(err, "Could not assign the faculty member."));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!removing) return;
    setBusy(true);
    try {
      await api(`/institutions/${institutionId}/teacher-assignments/${removing.id}`, { method: "DELETE" });
      toast.push("Assignment removed.", "success");
      setRemoving(null);
      await assignments.reload();
    } catch (err) {
      toast.push(errorText(err, "Could not remove the assignment."), "error");
    } finally {
      setBusy(false);
    }
  }

  const activeTeachers = (teachers.data ?? []).filter((t) => t.status === "active");

  return (
    <div className="stack gap-6">
      <Card pad={false}>
        <CardHeader title="Assign faculty to a section" />
        <form className="card-pad row gap-3 wrap" style={{ alignItems: "flex-end" }} onSubmit={assign}>
          <Field label="Faculty member">
            <Select value={teacherId} onChange={(e) => setTeacherId(e.target.value)} aria-label="Faculty member" style={{ minWidth: 220 }}>
              <option value="">Select a faculty member…</option>
              {activeTeachers.map((t) => (
                <option key={t.user_id} value={t.user_id}>{t.full_name}{t.email ? ` (${t.email})` : ""}</option>
              ))}
            </Select>
          </Field>
          <Field label="Section">
            <Select value={classGroupId} onChange={(e) => setClassGroupId(e.target.value)} aria-label="Section" style={{ minWidth: 200 }}>
              <option value="">Select a section…</option>
              {(groups.data ?? []).map((g) => (
                <option key={g.id} value={g.id}>{g.name}</option>
              ))}
            </Select>
          </Field>
          <Button type="submit" loading={busy} disabled={!teacherId || !classGroupId} icon={<Icon.Plus size={16} />}>Assign</Button>
        </form>
        {error && <div className="card-pad" style={{ paddingTop: 0 }}><Alert tone="error">{error}</Alert></div>}
        <AsyncView
          state={assignments}
          isEmpty={(rows) => rows.length === 0}
          empty={<EmptyState title="No assignments yet">Faculty can only create exams for sections they are assigned to.</EmptyState>}
        >
          {(rows) => (
            <Table columns={["Section", "Faculty", ""]}>
              {rows.map((a) => (
                <tr key={a.id}>
                  <td className="strong">{a.class_group_name}</td>
                  <td>{a.teacher_name}</td>
                  <td style={{ textAlign: "right" }}>
                    <Button size="sm" variant="ghost" onClick={() => setRemoving(a)}>Remove</Button>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </AsyncView>
      </Card>

      <Card pad={false}>
        <CardHeader title="Faculty" />
        <AsyncView
          state={teachers}
          isEmpty={(rows) => rows.length === 0}
          empty={<EmptyState title="No faculty yet">Invite faculty from the Invitations tab.</EmptyState>}
        >
          {(rows) => (
            <Table columns={["Name", "Email", "Status", ""]}>
              {rows.map((t) => (
                <tr key={t.user_id}>
                  <td className="strong">{t.full_name}</td>
                  <td>{t.email ?? "—"}</td>
                  <td><StatusBadge status={t.status} /></td>
                  <td style={{ textAlign: "right" }}>
                    {t.status === "active" && t.user_id !== myId && (
                      <Button size="sm" variant="ghost" loading={access.busyId === t.user_id} onClick={() => access.issue(t)}>Password link</Button>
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
        title="Remove assignment?"
        message={removing ? `${removing.teacher_name} will no longer be able to create exams for ${removing.class_group_name}.` : ""}
        confirmLabel="Remove"
        tone="danger"
        loading={busy}
      />
    </div>
  );
}

function InviteTab({ institutionId }: { institutionId: number }) {
  const toast = useToast();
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
        toast.push(`Invitation sent to ${sentTo}.`, "success");
      } else {
        toast.push("Invitation created.", "success");
        if (res.invitation_token) setLink(tokenLink("/invite", res.invitation_token));
      }
      setEmail("");
      setRegisterNumber("");
    } catch (err) {
      setError(errorText(err, "Could not create invitation."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid grid-cards" style={{ alignItems: "start" }}>
      <Card pad={false}>
        <CardHeader title="Invite a member" />
        <form className="card-pad stack gap-4" onSubmit={submit}>
          <Field label="Role">
            <Select value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role">
              <option value="teacher">Faculty</option>
              <option value="student">Student</option>
            </Select>
          </Field>
          <Field label="Email (optional)">
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="member@institution.edu" aria-label="Email" />
          </Field>
          {role === "student" && (
            <Field label="Register number" hint="The student signs in with this and your institution code.">
              <Input value={registerNumber} onChange={(e) => setRegisterNumber(e.target.value)} aria-label="Register number" />
            </Field>
          )}
          {error && <Alert tone="error">{error}</Alert>}
          <div>
            <Button type="submit" loading={busy} icon={<Icon.Plus size={16} />}>Create invitation</Button>
          </div>
        </form>
      </Card>
      <Card>
        <div className="row gap-3 items-start">
          <Icon.Info size={18} />
          <p className="muted text-sm" style={{ margin: 0 }}>
            With an email address, the invitation is emailed to the person (when email is set up for this
            site). Otherwise you get a one-time link to send them yourself. They open it, set their name and
            password, and can sign in straight away. Links expire after 14 days.
          </p>
        </div>
      </Card>
      {link && (
        <LinkDialog
          title="Invitation link"
          link={link}
          note="Share this link privately with the person you invited. It is shown only once and works once."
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
      if (commit) toast.push(`Imported ${res.valid_rows} rows.`, "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Roster import failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack gap-6">
      <Card pad={false}>
        <CardHeader title="Import roster from CSV" />
        <div className="card-pad stack gap-4">
          <Field label="Section code (optional)">
            <Input value={classCode} onChange={(e) => setClassCode(e.target.value)} placeholder="e.g. CSE-1A" aria-label="Section code" style={{ maxWidth: 260 }} />
          </Field>
          <Field label="CSV content" hint="Paste roster rows. Validate first, then commit once clean.">
            <Textarea
              value={csv}
              onChange={(e) => setCsv(e.target.value)}
              style={{ minHeight: 160, fontFamily: "var(--font-mono)", fontSize: "var(--text-sm)" }}
              placeholder={"register_number,full_name,email\n2025-001,Jane Doe,jane@example.com"}
              aria-label="CSV content"
            />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <div className="row gap-3 wrap">
            <Button variant="secondary" onClick={() => run(false)} loading={busy} disabled={!csv.trim()} icon={<Icon.Search size={16} />}>
              Validate (preview)
            </Button>
            <Button
              onClick={() => run(true)}
              loading={busy}
              disabled={!csv.trim() || !preview || preview.error_rows > 0}
              icon={<Icon.Upload size={16} />}
            >
              Commit import
            </Button>
          </div>
          {preview && preview.error_rows > 0 && (
            <Alert tone="warning">Resolve the {preview.error_rows} error row(s) below before committing.</Alert>
          )}
        </div>
      </Card>

      {preview && (
        <Card pad={false}>
          <CardHeader
            title={`Import #${preview.import_id}`}
            action={<Badge tone={preview.committed ? "success" : "warning"} dot>{preview.committed ? "Committed" : "Preview"}</Badge>}
          />
          <div className="card-pad stack gap-4">
            <div className="grid grid-stats">
              <Stat label="Total rows" value={preview.total_rows} icon={<Icon.FileText size={18} />} />
              <Stat label="Valid" value={preview.valid_rows} icon={<Icon.CheckCircle size={18} />} />
              <Stat label="Errors" value={preview.error_rows} icon={<Icon.AlertCircle size={18} />} />
            </div>
            {preview.errors.length > 0 && (
              <Table columns={["Row", "Error"]}>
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
