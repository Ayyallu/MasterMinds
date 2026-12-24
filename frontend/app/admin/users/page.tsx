"use client";

/* US-46: the Super Admin finds any account across colleges, sends an access
   link, disables or re-enables it with a reason, or changes a staff member's
   roles in a college. College Admins keep their own People screen. */
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ResetPasswordDialog } from "@/components/ResetPasswordDialog";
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
import { tr } from "@/lib/i18n";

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
  get super_admin() {
    return tr("adminUsers.superAdmin");
  },
  get central_academic_reviewer() {
    return tr("adminUsers.centralReviewer");
  },
  get institution_admin() {
    return tr("adminUsers.collegeAdmin");
  },
  get teacher() {
    return tr("adminUsers.faculty");
  },
  get student() {
    return tr("adminUsers.student");
  },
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
  | { kind: "password"; user: UserRow };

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
      .catch((err) => live && setError(msg(err, tr("adminUsers.searchFailed"))))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [submitted, page]);

  if (!me.is_super_admin) {
    return (
      <>
        <PageHeader title={tr("adminUsers.users")} />
        <Card>
          <p className="muted">{tr("adminUsers.onlyTheSuperAdminCan")}</p>
        </Card>
      </>
    );
  }

  function search(e: React.FormEvent) {
    e.preventDefault();
    const term = q.trim();
    if (term.length === 1) {
      setError(tr("adminUsers.enterAtLeast2Characters"));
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
      if (result.email_sent) toast.push(tr("adminUsers.accessLinkEmailedTo", { sent_to: result.sent_to }), "success");
      else setLink({ user, result });
    } catch (err) {
      toast.push(msg(err, tr("adminUsers.couldNotCreateAnAccess")), "error");
    }
  }

  return (
    <>
      <PageHeader
        title={tr("adminUsers.users")}
        subtitle={tr("adminUsers.findAnyAccountAcrossColleges")}
      />
      <Card style={{ marginBottom: "var(--s-6)" }}>
        <form className="filters" style={{ margin: 0 }} onSubmit={search}>
          <Field label={tr("adminUsers.nameEmailOrRollNumber")}>
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("adminUsers.eGPriyaOr23cs001")} aria-label={tr("adminUsers.nameEmailOrRollNumber")} />
          </Field>
          <Field label={tr("adminUsers.college")}>
            <Select value={collegeId} onChange={(e) => setCollegeId(e.target.value)} aria-label={tr("adminUsers.college")}>
              <option value="">{tr("adminUsers.allColleges")}</option>
              {colleges.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.code})
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("adminUsers.role")}>
            <Select value={role} onChange={(e) => setRole(e.target.value)} aria-label={tr("adminUsers.role")}>
              <option value="">{tr("adminUsers.anyRole")}</option>
              {Object.entries(ROLE_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("adminUsers.status")}>
            <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label={tr("adminUsers.status")}>
              <option value="">{tr("adminUsers.anyStatus")}</option>
              <option value="active">{tr("adminUsers.active")}</option>
              <option value="disabled">{tr("adminUsers.disabled")}</option>
              <option value="pending">{tr("adminUsers.pending")}</option>
            </Select>
          </Field>
          <Button type="submit" icon={<Icon.Search size={16} />} loading={loading}>
            {tr("adminUsers.search")}
          </Button>
        </form>
      </Card>

      {error && <Alert tone="error">{error}</Alert>}

      {loading && !data ? (
        <LoadingState label={tr("adminUsers.searchingUsers")} />
      ) : !data ? (
        <Card>
          <EmptyState icon={<Icon.Users size={24} />} title={tr("adminUsers.searchForAnAccount")}>
            {tr("adminUsers.searchByPartOfA")}
          </EmptyState>
        </Card>
      ) : data.items.length === 0 ? (
        <Card>
          <EmptyState icon={<Icon.Search size={24} />} title={tr("adminUsers.noUsersMatch")}>
            {tr("adminUsers.tryAShorterSearchOr")}
          </EmptyState>
        </Card>
      ) : (
        <Card pad={false}>
          <Table columns={[tr("adminUsers.name"), tr("adminUsers.status"), tr("adminUsers.collegesAndRoles"), tr("adminUsers.actions")]}>
            {data.items.map((u) => (
              <tr key={u.id}>
                <td>
                  <div className="strong">{u.full_name}</div>
                  <div className="muted text-sm">{u.email ?? tr("adminUsers.noEmail")}</div>
                </td>
                <td>
                  <Badge tone={STATUS_TONE[u.status] ?? "neutral"}>{u.status}</Badge>
                </td>
                <td>
                  <div className="stack gap-2">
                    {u.platform_roles.length > 0 && (
                      <div className="text-sm">{tr("adminUsers.platform", { v: u.platform_roles.map((r) => ROLE_LABEL[r] ?? r).join(", ") })}</div>
                    )}
                    {u.colleges.map((c) => (
                      <div key={c.institution_id} className="row gap-2 wrap text-sm">
                        <span className="strong">{c.code}</span>
                        <span>{c.roles.map((r) => ROLE_LABEL[r] ?? r).join(", ") || tr("adminUsers.noRole")}</span>
                        {c.roll_number && <span className="muted">{tr("adminUsers.roll", { roll_number: c.roll_number })}</span>}
                        {c.membership_status !== "active" && <Badge tone="warning">{c.membership_status}</Badge>}
                        {!c.roles.includes("student") && u.id !== me.id && (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setAction({ kind: "roles", user: u, college: c })}
                            aria-label={tr("adminUsers.changeRolesOfIn", { full_name: u.full_name, code: c.code })}
                          >
                            {tr("adminUsers.changeRoles")}
                          </Button>
                        )}
                      </div>
                    ))}
                  </div>
                </td>
                <td>
                  {u.id === me.id ? (
                    <span className="muted text-sm">{tr("adminUsers.thisIsYou")}</span>
                  ) : (
                    <div className="row gap-2 wrap">
                      {u.status === "active" && !u.is_super_admin && (
                        <Button size="sm" variant="secondary" onClick={() => void sendLink(u)} aria-label={tr("adminUsers.sendAccessLinkTo", { full_name: u.full_name })}>
                          {tr("adminUsers.sendAccessLink")}
                        </Button>
                      )}
                      {u.status === "active" && !u.is_super_admin && (
                        <Button size="sm" variant="secondary" onClick={() => setAction({ kind: "password", user: u })} aria-label={tr("adminReset.openFor", { name: u.full_name })}>
                          {tr("adminReset.button")}
                        </Button>
                      )}
                      {u.status === "disabled" ? (
                        <Button size="sm" variant="secondary" onClick={() => setAction({ kind: "enable", user: u })} aria-label={tr("adminUsers.enable2", { full_name: u.full_name })}>
                          {tr("adminUsers.enable")}
                        </Button>
                      ) : (
                        <Button size="sm" variant="danger" onClick={() => setAction({ kind: "disable", user: u })} aria-label={tr("adminUsers.disable2", { full_name: u.full_name })}>
                          {tr("adminUsers.disable")}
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
              {tr("adminUsers.userPageOf50Per", { total: data.total, page: data.page, pages: data.pages })}
            </span>
            <div className="row gap-2">
              <Button variant="secondary" size="sm" disabled={data.page <= 1} onClick={() => setPage(data.page - 1)} icon={<Icon.ChevronLeft size={14} />}>
                {tr("adminUsers.previous")}
              </Button>
              <Button variant="secondary" size="sm" disabled={data.page >= data.pages} onClick={() => setPage(data.page + 1)}>
                {tr("adminUsers.next")}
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
            toast.push(action.kind === "disable" ? tr("adminUsers.isDisabledAndSignedOut", { full_name: u.full_name }) : tr("adminUsers.isEnabled", { full_name: u.full_name }), "success");
          }}
        />
      )}
      {action && action.kind === "password" && (
        <ResetPasswordDialog path={`/admin/users/${action.user.id}/reset-password`} name={action.user.full_name} onClose={() => setAction(null)} />
      )}
      {action && action.kind === "roles" && (
        <RolesDialog
          user={action.user}
          college={action.college}
          onClose={() => setAction(null)}
          onDone={(u) => {
            replace(u);
            setAction(null);
            toast.push(tr("adminUsers.rolesOfUpdated", { full_name: u.full_name }), "success");
          }}
        />
      )}
      {link && (
        <Dialog
          open
          onClose={() => setLink(null)}
          title={tr("adminUsers.accessLinkFor", { full_name: link.user.full_name })}
          actions={<Button onClick={() => setLink(null)}>{tr("adminUsers.done")}</Button>}
        >
          <div className="stack gap-3">
            <Alert tone="warning">{tr("adminUsers.theLinkCouldNotBe")}</Alert>
            <Input readOnly value={`${window.location.origin}/reset-password?token=${link.result.token}`} aria-label={tr("adminUsers.accessLink")} />
            <p className="muted text-sm" style={{ margin: 0 }}>
              {tr("adminUsers.worksOnceAndExpiresOn", { v: new Date(link.result.expires_at).toLocaleString() })}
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
      setError(msg(err, tr("adminUsers.couldNotUpdateTheAccount")));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={kind === "disable" ? tr("adminUsers.disable3", { full_name: user.full_name }) : tr("adminUsers.enable3", { full_name: user.full_name })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            {tr("adminUsers.cancel")}
          </Button>
          <Button variant={kind === "disable" ? "danger" : "primary"} loading={busy} onClick={() => void submit()} disabled={reason.trim().length < 3}>
            {kind === "disable" ? tr("adminUsers.disableAccount") : tr("adminUsers.enableAccount")}
          </Button>
        </>
      }
    >
      <div className="stack gap-3">
        <p style={{ margin: 0 }}>
          {kind === "disable"
            ? tr("adminUsers.theyAreSignedOutEverywhere")
            : tr("adminUsers.theyCanSignInAgain")}
        </p>
        <Field label={tr("adminUsers.reason")} hint={tr("adminUsers.recordedInTheAuditLog")}>
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} aria-label={tr("adminUsers.reason")} />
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
      setError(msg(err, tr("adminUsers.couldNotChangeRoles")));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("adminUsers.rolesOfIn", { full_name: user.full_name, code: college.code })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            {tr("adminUsers.cancel")}
          </Button>
          <Button loading={busy} onClick={() => void submit()} disabled={roles.length === 0 || reason.trim().length < 3}>
            {tr("adminUsers.saveRoles")}
          </Button>
        </>
      }
    >
      <div className="stack gap-3">
        <label className="row gap-2">
          <input type="checkbox" checked={faculty} onChange={(e) => setFaculty(e.target.checked)} />
          {tr("adminUsers.faculty")}
        </label>
        <label className="row gap-2">
          <input type="checkbox" checked={admin} onChange={(e) => setAdmin(e.target.checked)} />
          {tr("adminUsers.collegeAdmin")}
        </label>
        {roles.length === 0 && <p className="muted text-sm" style={{ margin: 0 }}>{tr("adminUsers.chooseAtLeastOneRole")}</p>}
        <Field label={tr("adminUsers.reason")} hint={tr("adminUsers.recordedInTheCollegesAudit")}>
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} aria-label={tr("adminUsers.reason")} />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
