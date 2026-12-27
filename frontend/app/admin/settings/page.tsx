"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { MfaCard } from "@/components/MfaSetup";
import { PasswordCard } from "@/components/ChangePassword";
import { DeleteAccountCard } from "@/components/DeleteAccount";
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
import { tr } from "@/lib/i18n";

export default function SettingsPage() {
  const me = useMe();
  return (
    <>
      <PageHeader title={tr("adminSettings.security")} subtitle={tr("adminSettings.manageYourPasswordAndMulti")} />
      <div className="grid grid-cards" style={{ alignItems: "start" }}>
        <PasswordCard />
        {!me.is_super_admin && <DeleteAccountCard />}
        {me.is_super_admin && <MfaCard enabled={Boolean(me.mfa_enabled)} />}
        {me.is_super_admin && me.mfa_enabled && <SuperAdminsCard meId={me.id} />}
      </div>
    </>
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
      toast.push(tr("adminSettings.mfaResetForTheyMust", { full_name: target.full_name }), "success");
      setTarget(null);
      admins.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminSettings.couldNotResetMfa"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card pad={false}>
      <CardHeader title={tr("adminSettings.superAdmins")} />
      <AsyncView state={admins} isEmpty={(rows) => rows.length === 0} empty={<p className="card-pad muted text-sm">{tr("adminSettings.noSuperAdminsFound")}</p>}>
        {(rows) => (
          <Table columns={[tr("adminSettings.name"), tr("adminSettings.mfa"), tr("adminSettings.recoveryCodes"), ""]}>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>
                  <div>{r.full_name}{r.id === meId ? tr("adminSettings.you") : ""}</div>
                  <div className="muted text-xs">{r.email}</div>
                </td>
                <td>{r.mfa_enabled ? <Badge tone="success">{tr("adminSettings.on")}</Badge> : <Badge tone="warning">{tr("adminSettings.notSetUp")}</Badge>}</td>
                <td>{r.mfa_enabled ? r.recovery_codes_left : "—"}</td>
                <td>
                  {r.id !== meId && r.mfa_enabled && (
                    <Button size="sm" variant="secondary" onClick={() => { setReason(""); setError(null); setTarget(r); }}>
                      {tr("adminSettings.resetMfa")}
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
        title={tr("adminSettings.resetMfaFor", { v: target?.full_name ?? "" })}
        actions={
          <>
            <Button variant="secondary" onClick={() => setTarget(null)} disabled={busy}>{tr("adminSettings.cancel")}</Button>
            <Button variant="danger" loading={busy} disabled={reason.trim().length < 3} onClick={reset}>{tr("adminSettings.resetMfa")}</Button>
          </>
        }
      >
        <div className="stack gap-3">
          <p className="muted text-sm" style={{ margin: 0 }}>
            {tr("adminSettings.onlyDoThisAfterConfirming")}
          </p>
          <Field label={tr("adminSettings.reason")} hint={tr("adminSettings.keptInTheAuditLog")} htmlFor="mfa-reset-reason">
            <Textarea id="mfa-reset-reason" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={tr("adminSettings.eGLostPhoneIdentity")} />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
        </div>
      </Dialog>
    </Card>
  );
}
