"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "@/components/icons";
import {
  Alert,
  AsyncView,
  Badge,
  Button,
  Card,
  Dialog,
  EmptyState,
  Field,
  Input,
  PageHeader,
  StatusBadge,
  Table,
  Tabs,
  useAsync,
  useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";

type Registration = {
  id: number;
  institution_name: string;
  requested_code: string;
  contact_name: string;
  contact_email: string;
  status: string;
};

type Filter = "pending" | "approved" | "rejected";

export default function RegistrationsPage() {
  const toast = useToast();
  const [filter, setFilter] = useState<Filter>("pending");
  const [approving, setApproving] = useState<Registration | null>(null);
  const [rejecting, setRejecting] = useState<Registration | null>(null);

  const state = useAsync<Registration[]>(
    () => api<Registration[]>(`/admin/registrations?status_filter=${filter}`),
    [filter],
  );

  return (
    <>
      <PageHeader
        title={tr("adminRegistrations.institutionRegistrations")}
        subtitle={tr("adminRegistrations.reviewRegistrationRequestsProvisionInsti")}
      />

      <Tabs
        tabs={[
          { id: "pending", label: tr("adminRegistrations.pending") },
          { id: "approved", label: tr("adminRegistrations.approved") },
          { id: "rejected", label: tr("adminRegistrations.rejected") },
        ]}
        value={filter}
        onChange={setFilter}
      />

      <AsyncView
        state={state}
        isEmpty={(d) => d.length === 0}
        empty={
          <Card>
            <EmptyState title={tr("adminRegistrations.noRegistrations", { filter })}>
              {filter === "pending"
                ? tr("adminRegistrations.newInstitutionRegistrationRequestsWill")
                : tr("adminRegistrations.thereAreNoRegistrationsTo", { filter })}
            </EmptyState>
          </Card>
        }
      >
        {(rows) => (
          <Table columns={[tr("adminRegistrations.institution"), tr("adminRegistrations.code"), tr("adminRegistrations.contact"), tr("adminRegistrations.status"), ""]}>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>
                  <strong className="strong">{r.institution_name}</strong>
                </td>
                <td>
                  <Badge tone="neutral">{r.requested_code}</Badge>
                </td>
                <td>
                  <div className="stack">
                    <span>{r.contact_name}</span>
                    <span className="muted text-sm">{r.contact_email}</span>
                  </div>
                </td>
                <td>
                  <StatusBadge status={r.status} />
                </td>
                <td style={{ textAlign: "right" }}>
                  {r.status === "pending" && (
                    <div className="row gap-2" style={{ justifyContent: "flex-end" }}>
                      <Button size="sm" variant="success" icon={<Icon.Check size={16} />} onClick={() => setApproving(r)}>
                        {tr("adminRegistrations.approve")}
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => setRejecting(r)}>
                        {tr("adminRegistrations.reject")}
                      </Button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </AsyncView>

      {approving && (
        <ApproveDialog
          reg={approving}
          onClose={() => setApproving(null)}
          onDone={() => {
            setApproving(null);
            void state.reload();
          }}
        />
      )}

      <RejectDialog
        reg={rejecting}
        onClose={() => setRejecting(null)}
        onDone={() => {
          toast.push(tr("adminRegistrations.registrationRejected"), "info");
          setRejecting(null);
          void state.reload();
        }}
      />
    </>
  );
}

function ApproveDialog({
  reg,
  onClose,
  onDone,
}: {
  reg: Registration;
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const [adminEmail, setAdminEmail] = useState(reg.contact_email);
  const [adminName, setAdminName] = useState(`${reg.institution_name} Admin`);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tempPassword, setTempPassword] = useState<string | null>(null);

  async function approve() {
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ admin_temp_password?: string; admin_setup_email_sent?: boolean }>(
        `/admin/registrations/${reg.id}/approve`,
        { method: "POST", body: { admin_email: adminEmail.trim(), admin_full_name: adminName.trim() } },
      );
      if (res.admin_temp_password) {
        setTempPassword(res.admin_temp_password);
        toast.push(tr("adminRegistrations.approved2", { institution_name: reg.institution_name }), "success");
      } else {
        toast.push(
          res.admin_setup_email_sent
            ? tr("adminRegistrations.approvedWeEmailedALink", { institution_name: reg.institution_name, adminEmail: adminEmail.trim() })
            : tr("adminRegistrations.approved2", { institution_name: reg.institution_name }),
          "success",
        );
        onDone();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminRegistrations.approvalFailed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("adminRegistrations.approve2", { institution_name: reg.institution_name })}
      actions={
        tempPassword ? (
          <Button onClick={onDone}>{tr("adminRegistrations.done")}</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={onClose} disabled={busy}>
              {tr("adminRegistrations.cancel")}
            </Button>
            <Button variant="success" onClick={approve} loading={busy}>
              {tr("adminRegistrations.approveProvisionAdmin")}
            </Button>
          </>
        )
      }
    >
      {tempPassword ? (
        <div className="stack gap-3">
          <Alert tone="success">{tr("adminRegistrations.institutionApprovedAndTheAdmin")}</Alert>
          <Field label={tr("adminRegistrations.temporaryAdminPassword")} hint={tr("adminRegistrations.shareThisSecurelyItIs")}>
            <Input readOnly value={tempPassword} className="mono" onFocus={(e) => e.currentTarget.select()} />
          </Field>
        </div>
      ) : (
        <div className="stack gap-4">
          <p className="muted text-sm">
            {tr("adminRegistrations.approvingCreatesTheInstitutionAnd")}
          </p>
          <Field label={tr("adminRegistrations.adminEmail")}>
            <Input type="email" value={adminEmail} onChange={(e) => setAdminEmail(e.target.value)} aria-label={tr("adminRegistrations.adminEmail")} />
          </Field>
          <Field label={tr("adminRegistrations.adminFullName")}>
            <Input value={adminName} onChange={(e) => setAdminName(e.target.value)} aria-label={tr("adminRegistrations.adminFullName")} />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
        </div>
      )}
    </Dialog>
  );
}

function RejectDialog({
  reg,
  onClose,
  onDone,
}: {
  reg: Registration | null;
  onClose: () => void;
  onDone: () => void;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function reject() {
    if (!reg) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/admin/registrations/${reg.id}/reject`, { method: "POST", body: { reason: reason.trim() } });
      setReason("");
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminRegistrations.rejectFailed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={!!reg}
      onClose={onClose}
      title={reg ? tr("adminRegistrations.reject2", { institution_name: reg.institution_name }) : ""}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            {tr("adminRegistrations.cancel")}
          </Button>
          <Button variant="danger" onClick={reject} loading={busy} disabled={!reason.trim()}>
            {tr("adminRegistrations.rejectRequest")}
          </Button>
        </>
      }
    >
      <div className="stack gap-4">
        <Field label={tr("adminRegistrations.reason")} hint={tr("adminRegistrations.recordedInTheAuditLog")}>
          <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder={tr("adminRegistrations.eGDuplicateInstitutionCode")} aria-label={tr("adminRegistrations.rejectionReason")} />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
