"use client";

/* US-46: the Super Admin finds any account across colleges, sends an access
   link, disables or re-enables it with a reason, or changes a staff member's
   roles in a college. College Admins keep their own People screen. */
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import {
  Alert,
  Badge,
  Button,
  Card,
  Dialog,
  EmptyState,
  Field,
  Input,
  LoadingState,
  PageHeader,
  Select,
  Table,
  Textarea,
  useToast,
} from "@/components/ui";

type College = {
  institution_id: number;
  code: string;
  name: string;
  roll_number: string | null;
  membership_status: string;
  roles: string[];
};
type UserRow = {
  id: number;
  full_name: string;
  email: string | null;
  status: string;
  is_super_admin: boolean;
  platform_roles: string[];
  colleges: College[];
};
type Page = { items: UserRow[]; total: number; page: number; page_size: number; pages: number };
type Inst = { id: number; code: string; name: string };
type LinkResult = { email_sent: boolean; sent_to?: string; token?: string; expires_at: string };

const ROLE_LABEL: Record<string, string> = {
  super_admin: "Super Admin",
  central_academic_reviewer: "Central reviewer",
  institution_admin: "College Admin",
  teacher: "Faculty",
  student: "Student",
};
const STATUS_TONE: Record<string, "success" | "danger" | "warning"> = {
  active: "success",
  disabled: "danger",
  pending: "warning",
};
const msg = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);

type Action =
  | { kind: "disable" | "enable"; user: UserRow }
  | { kind: "roles"; user: UserRow; college: College }
  | { kind: "link"; user: UserRow };

export default function UsersPage() {
  const me = useMe();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [collegeId, setCollegeId] = useState("");
  const [role, setRole] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [submitted, setSubmitted] = useState<Record<string, string> | null>(null);
  const [data, setData] = useState<Page | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [colleges, setColleges] = useState<Inst[]>([]);
  const [action, setAction] = useState<Action | null>(null);
  const [link, setLink] = useState<{ user: UserRow; result: LinkResult } | null>(null);

  useEffect(() => {
    if (!me.is_super_admin) return;
    api<Inst[]>("/admin/institutions")
      .then((rows) => setColleges([...rows].sort((a, b) => a.name.localeCompare(b.name))))
      .catch(() => setColleges([]));
  }, [me.is_super_admin]);

  useEffect(() => {
    if (!submitted) return;
    let live = true;
    const params = new URLSearchParams({ ...submitted, page: String(page) });
    setLoading(true);
    setError(null);
    api<Page>(`/admin/users?${params.toString()}`)
      .then((d) => live && setData(d))
      .catch((err) => live && setError(msg(err, "Search failed.")))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [submitted, page]);

  if (!me.is_super_admin) {
    return (
      <>
        <PageHeader title="Users" />
        <Card>
          <p className="muted">Only the Super Admin can search users across colleges. Use People for your college.</p>
        </Card>
      </>
    );
  }

  function search(e: React.FormEvent) {
    e.preventDefault();
    const term = q.trim();
    if (term.length === 1) {
      setError("Enter at least 2 characters to search");
      return;
    }
    const params: Record<string, string> = {};
    if (term) params.q = term;
    if (collegeId) params.institution_id = collegeId;
    if (role) params.role = role;
    if (status) params.status = status;
    setPage(1);
    setSubmitted(params);
  }

  function replace(updated: UserRow) {
    setData((d) => d && { ...d, items: d.items.map((u) => (u.id === updated.id ? updated : u)) });
  }

  async function sendLink(user: UserRow) {
    try {
      const result = await api<LinkResult>(`/admin/users/${user.id}/access-link`, { method: "POST" });
      if (result.email_sent) toast.push(`Access link emailed to ${result.sent_to}.`, "success");
      else setLink({ user, result });
    } catch (err) {
      toast.push(msg(err, "Could not create an access link."), "error");
    }
  }

  return (
    <>
      <PageHeader
        title="Users"
        subtitle="Find any account across colleges to send an access link, disable or re-enable it, or change roles. Every action is audited."
      />
      <Card style={{ marginBottom: "var(--s-6)" }}>
        <form className="filters" style={{ margin: 0 }} onSubmit={search}>
          <Field label="Name, email or roll number">
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Priya or 23CS001" aria-label="Name, email or roll number" />
          </Field>
          <Field label="College">
            <Select value={collegeId} onChange={(e) => setCollegeId(e.target.value)} aria-label="College">
              <option value="">All colleges</option>
              {colleges.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.code})
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Role">
            <Select value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role">
              <option value="">Any role</option>
              {Object.entries(ROLE_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Status">
            <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
              <option value="">Any status</option>
              <option value="active">Active</option>
              <option value="disabled">Disabled</option>
              <option value="pending">Pending</option>
            </Select>
          </Field>
          <Button type="submit" icon={<Icon.Search size={16} />} loading={loading}>
            Search
          </Button>
        </form>
      </Card>

      {error && <Alert tone="error">{error}</Alert>}

      {loading && !data ? (
        <LoadingState label="Searching users…" />
      ) : !data ? (
        <Card>
          <EmptyState icon={<Icon.Users size={24} />} title="Search for an account">
            Search by part of a name, email or roll number, or filter by college, role or status.
          </EmptyState>
        </Card>
      ) : data.items.length === 0 ? (
        <Card>
          <EmptyState icon={<Icon.Search size={24} />} title="No users match">
            Try a shorter search or fewer filters.
          </EmptyState>
        </Card>
      ) : (
        <Card pad={false}>
          <Table columns={["Name", "Status", "Colleges and roles", "Actions"]}>
            {data.items.map((u) => (
              <tr key={u.id}>
                <td>
                  <div className="strong">{u.full_name}</div>
                  <div className="muted text-sm">{u.email ?? "No email"}</div>
                </td>
                <td>
                  <Badge tone={STATUS_TONE[u.status] ?? "neutral"}>{u.status}</Badge>
                </td>
                <td>
                  <div className="stack gap-2">
                    {u.platform_roles.length > 0 && (
                      <div className="text-sm">Platform: {u.platform_roles.map((r) => ROLE_LABEL[r] ?? r).join(", ")}</div>
                    )}
                    {u.colleges.map((c) => (
                      <div key={c.institution_id} className="row gap-2 wrap text-sm">
                        <span className="strong">{c.code}</span>
                        <span>{c.roles.map((r) => ROLE_LABEL[r] ?? r).join(", ") || "No role"}</span>
                        {c.roll_number && <span className="muted">Roll {c.roll_number}</span>}
                        {c.membership_status !== "active" && <Badge tone="warning">{c.membership_status}</Badge>}
                        {!c.roles.includes("student") && u.id !== me.id && (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setAction({ kind: "roles", user: u, college: c })}
                            aria-label={`Change roles of ${u.full_name} in ${c.code}`}
                          >
                            Change roles
                          </Button>
                        )}
                      </div>
                    ))}
                  </div>
                </td>
                <td>
                  {u.id === me.id ? (
                    <span className="muted text-sm">This is you</span>
                  ) : (
                    <div className="row gap-2 wrap">
                      {u.status === "active" && !u.is_super_admin && (
                        <Button size="sm" variant="secondary" onClick={() => void sendLink(u)} aria-label={`Send access link to ${u.full_name}`}>
                          Send access link
                        </Button>
                      )}
                      {u.status === "disabled" ? (
                        <Button size="sm" variant="secondary" onClick={() => setAction({ kind: "enable", user: u })} aria-label={`Enable ${u.full_name}`}>
                          Enable
                        </Button>
                      ) : (
                        <Button size="sm" variant="danger" onClick={() => setAction({ kind: "disable", user: u })} aria-label={`Disable ${u.full_name}`}>
                          Disable
                        </Button>
                      )}
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
          <div className="card-pad row between gap-3 wrap">
            <span className="muted text-sm" data-testid="users-total">
              {data.total} user{data.total === 1 ? "" : "s"} · page {data.page} of {data.pages} · 50 per page
            </span>
            <div className="row gap-2">
              <Button variant="secondary" size="sm" disabled={data.page <= 1} onClick={() => setPage(data.page - 1)} icon={<Icon.ChevronLeft size={14} />}>
                Previous
              </Button>
              <Button variant="secondary" size="sm" disabled={data.page >= data.pages} onClick={() => setPage(data.page + 1)}>
                Next
              </Button>
            </div>
          </div>
        </Card>
      )}

      {action && (action.kind === "disable" || action.kind === "enable") && (
        <StatusDialog
          kind={action.kind}
          user={action.user}
          onClose={() => setAction(null)}
          onDone={(u) => {
            replace(u);
            setAction(null);
            toast.push(action.kind === "disable" ? `${u.full_name} is disabled and signed out.` : `${u.full_name} is enabled.`, "success");
          }}
        />
      )}
      {action && action.kind === "roles" && (
        <RolesDialog
          user={action.user}
          college={action.college}
          onClose={() => setAction(null)}
          onDone={(u) => {
            replace(u);
            setAction(null);
            toast.push(`Roles of ${u.full_name} updated.`, "success");
          }}
        />
      )}
      {link && (
        <Dialog
          open
          onClose={() => setLink(null)}
          title={`Access link for ${link.user.full_name}`}
          actions={<Button onClick={() => setLink(null)}>Done</Button>}
        >
          <div className="stack gap-3">
            <Alert tone="warning">The link could not be emailed. Share it with the user securely; it is shown only once.</Alert>
            <Input readOnly value={`${window.location.origin}/reset-password?token=${link.result.token}`} aria-label="Access link" />
            <p className="muted text-sm" style={{ margin: 0 }}>
              Works once and expires on {new Date(link.result.expires_at).toLocaleString()}.
            </p>
          </div>
        </Dialog>
      )}
    </>
  );
}

function StatusDialog({
  kind,
  user,
  onClose,
  onDone,
}: {
  kind: "disable" | "enable";
  user: UserRow;
  onClose: () => void;
  onDone: (u: UserRow) => void;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      onDone(await api<UserRow>(`/admin/users/${user.id}/${kind}`, { method: "POST", body: { reason: reason.trim() } }));
    } catch (err) {
      setError(msg(err, "Could not update the account."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={kind === "disable" ? `Disable ${user.full_name}?` : `Enable ${user.full_name}?`}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant={kind === "disable" ? "danger" : "primary"} loading={busy} onClick={() => void submit()} disabled={reason.trim().length < 3}>
            {kind === "disable" ? "Disable account" : "Enable account"}
          </Button>
        </>
      }
    >
      <div className="stack gap-3">
        <p style={{ margin: 0 }}>
          {kind === "disable"
            ? "They are signed out everywhere at once and cannot sign in until the account is enabled again."
            : "They can sign in again with their existing password."}
        </p>
        <Field label="Reason" hint="Recorded in the audit log of each of their colleges.">
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} aria-label="Reason" />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}

function RolesDialog({
  user,
  college,
  onClose,
  onDone,
}: {
  user: UserRow;
  college: College;
  onClose: () => void;
  onDone: (u: UserRow) => void;
}) {
  const [admin, setAdmin] = useState(college.roles.includes("institution_admin"));
  const [faculty, setFaculty] = useState(college.roles.includes("teacher"));
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const roles = [...(admin ? ["institution_admin"] : []), ...(faculty ? ["teacher"] : [])];

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      onDone(
        await api<UserRow>(`/admin/users/${user.id}/roles`, {
          method: "PUT",
          body: { institution_id: college.institution_id, roles, reason: reason.trim() },
        }),
      );
    } catch (err) {
      setError(msg(err, "Could not change roles."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={`Roles of ${user.full_name} in ${college.code}`}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button loading={busy} onClick={() => void submit()} disabled={roles.length === 0 || reason.trim().length < 3}>
            Save roles
          </Button>
        </>
      }
    >
      <div className="stack gap-3">
        <label className="row gap-2">
          <input type="checkbox" checked={faculty} onChange={(e) => setFaculty(e.target.checked)} />
          Faculty
        </label>
        <label className="row gap-2">
          <input type="checkbox" checked={admin} onChange={(e) => setAdmin(e.target.checked)} />
          College Admin
        </label>
        {roles.length === 0 && <p className="muted text-sm" style={{ margin: 0 }}>Choose at least one role.</p>}
        <Field label="Reason" hint="Recorded in the college's audit log.">
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} aria-label="Reason" />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
