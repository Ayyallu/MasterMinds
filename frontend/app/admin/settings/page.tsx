"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { MfaCard } from "@/components/MfaSetup";
import {
  Alert,
  AsyncView,
  Badge,
  Button,
  Card,
  CardHeader,
  Dialog,
  Field,
  Input,
  PageHeader,
  Table,
  Textarea,
  useAsync,
  useToast,
} from "@/components/ui";

export default function SettingsPage() {
  const me = useMe();
  return (
    <>
      <PageHeader title="Security" subtitle="Manage your password and multi-factor authentication." />
      <div className="grid grid-cards" style={{ alignItems: "start" }}>
        <PasswordCard />
        {me.is_super_admin && <MfaCard enabled={Boolean(me.mfa_enabled)} />}
        {me.is_super_admin && me.mfa_enabled && <SuperAdminsCard meId={me.id} />}
      </div>
    </>
  );
}

function PasswordCard() {
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (next !== confirm) {
      setError("New passwords do not match.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password/change", {
        method: "POST",
        body: { current_password: current, new_password: next },
      });
      setCurrent("");
      setNext("");
      setConfirm("");
      toast.push("Password updated.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not change password.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card pad={false}>
      <CardHeader title="Change password" />
      <form className="card-pad stack gap-4" onSubmit={submit}>
        <Field label="Current password">
          <Input type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} aria-label="Current password" />
        </Field>
        <Field label="New password" hint="At least 8 characters.">
          <Input type="password" autoComplete="new-password" minLength={8} required value={next} onChange={(e) => setNext(e.target.value)} aria-label="New password" />
        </Field>
        <Field label="Confirm new password">
          <Input type="password" autoComplete="new-password" minLength={8} required value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-label="Confirm new password" />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
        <div>
          <Button type="submit" loading={busy}>
            Update password
          </Button>
        </div>
      </form>
    </Card>
  );
}

type SuperAdminRow = {
  id: number;
  full_name: string;
  email: string | null;
  mfa_enabled: boolean;
  recovery_codes_left: number;
};

/** Lets one Super Admin unlock another who lost their authenticator and codes. */
function SuperAdminsCard({ meId }: { meId: number }) {
  const toast = useToast();
  const admins = useAsync<SuperAdminRow[]>(() => api("/auth/super-admins"), []);
  const [target, setTarget] = useState<SuperAdminRow | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function reset() {
    if (!target) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/auth/super-admins/${target.id}/mfa-reset`, { method: "POST", body: { reason: reason.trim() } });
      toast.push(`MFA reset for ${target.full_name}. They must set it up again at their next sign-in.`, "success");
      setTarget(null);
      admins.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reset MFA.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card pad={false}>
      <CardHeader title="Super Admins" />
      <AsyncView state={admins} isEmpty={(rows) => rows.length === 0} empty={<p className="card-pad muted text-sm">No Super Admins found.</p>}>
        {(rows) => (
          <Table columns={["Name", "MFA", "Recovery codes", ""]}>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>
                  <div>{r.full_name}{r.id === meId ? " (you)" : ""}</div>
                  <div className="muted text-xs">{r.email}</div>
                </td>
                <td>{r.mfa_enabled ? <Badge tone="success">On</Badge> : <Badge tone="warning">Not set up</Badge>}</td>
                <td>{r.mfa_enabled ? r.recovery_codes_left : "—"}</td>
                <td>
                  {r.id !== meId && r.mfa_enabled && (
                    <Button size="sm" variant="secondary" onClick={() => { setReason(""); setError(null); setTarget(r); }}>
                      Reset MFA
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </AsyncView>
      <Dialog
        open={target !== null}
        onClose={() => setTarget(null)}
        title={`Reset MFA for ${target?.full_name ?? ""}?`}
        actions={
          <>
            <Button variant="secondary" onClick={() => setTarget(null)} disabled={busy}>Cancel</Button>
            <Button variant="danger" loading={busy} disabled={reason.trim().length < 3} onClick={reset}>Reset MFA</Button>
          </>
        }
      >
        <div className="stack gap-3">
          <p className="muted text-sm" style={{ margin: 0 }}>
            Only do this after confirming their identity. Their authenticator and recovery codes stop working, they are signed out
            everywhere, and they must set up MFA again at their next sign-in.
          </p>
          <Field label="Reason" hint="Kept in the audit log. At least 3 characters." htmlFor="mfa-reset-reason">
            <Textarea id="mfa-reset-reason" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Lost phone; identity confirmed by video call" />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
        </div>
      </Dialog>
    </Card>
  );
}
