"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "@/components/icons";
import { InstitutionLogo, typeLabel, type InstitutionProfile } from "@/components/Institution";
import { AddCollegeUserDialog } from "@/components/AddCollegeUser";
import {
  MoreMenu,
  AsyncView,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  Input,
  PageHeader,
  StatusBadge,
  Table,
  useAsync,
  useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";

export default function InstitutionsPage() {
  const toast = useToast();
  const state = useAsync<InstitutionProfile[]>(() => api<InstitutionProfile[]>("/admin/institutions"), []);
  const [query, setQuery] = useState("");
  const [toggling, setToggling] = useState<InstitutionProfile | null>(null);
  const [busy, setBusy] = useState(false);
  const [addingTo, setAddingTo] = useState<InstitutionProfile | null>(null);

  async function toggleStatus() {
    if (!toggling) return;
    const action = toggling.status === "active" ? "disable" : "enable";
    setBusy(true);
    try {
      await api(`/admin/institutions/${toggling.id}/${action}`, { method: "POST" });
      toast.push(`${toggling.name} ${action}d.`, "success");
      await state.reload();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminInstitutions.couldNotInstitution", { action }), "error");
    } finally {
      setBusy(false);
      setToggling(null);
    }
  }

  const q = query.trim().toLowerCase();
  const filter = (rows: InstitutionProfile[]) =>
    q
      ? rows.filter((r) => [r.name, r.code, r.city, r.state, r.country].some((v) => v?.toLowerCase().includes(q)))
      : rows;

  return (
    <>
      <PageHeader
        title={tr("adminInstitutions.institutions")}
        subtitle={tr("adminInstitutions.everyCollegeAndUniversityOn")}
        actions={
          <Link href="/admin/institutions/new" className="btn btn-primary">
            <Icon.Plus size={16} />{" "}{tr("adminInstitutions.newInstitution")}
          </Link>
        }
      />

      <Card pad={false}>
        <div className="card-header">
          <span className="card-title">{tr("adminInstitutions.allInstitutions")}</span>
          <div style={{ width: 280, maxWidth: "100%" }}>
            <Input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={tr("adminInstitutions.searchNameCodeOrCity")}
              aria-label={tr("adminInstitutions.searchInstitutions")}
              style={{ height: 38 }}
            />
          </div>
        </div>
        <AsyncView
          state={state}
          isEmpty={(d) => d.length === 0}
          empty={
            <EmptyState
              icon={<Icon.Building size={24} />}
              title={tr("adminInstitutions.noInstitutionsYet")}
              action={
                <Link href="/admin/institutions/new" className="btn btn-primary btn-sm">
                  <Icon.Plus size={14} />{" "}{tr("adminInstitutions.createTheFirstInstitution")}
                </Link>
              }
            >
              {tr("adminInstitutions.createAnInstitutionDirectlyOr")}
            </EmptyState>
          }
        >
          {(rows) => {
            const shown = filter(rows);
            if (shown.length === 0) {
              return <EmptyState icon={<Icon.Search size={24} />} title={tr("adminInstitutions.noMatches")}>{tr("adminInstitutions.tryADifferentSearch")}</EmptyState>;
            }
            return (
              <Table columns={[tr("adminInstitutions.institution"), tr("adminInstitutions.type"), tr("adminInstitutions.location"), tr("adminInstitutions.contact"), tr("adminInstitutions.status"), tr("adminInstitutions.actions")]}>
                {shown.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <div className="row gap-3">
                        <InstitutionLogo profile={r} size={40} />
                        <div className="stack" style={{ minWidth: 0 }}>
                          <Link href={`/admin/institutions/${r.id}`} className="strong">
                            {r.name}
                          </Link>
                          <span className="muted text-xs mono">{r.code}</span>
                        </div>
                      </div>
                    </td>
                    <td>{r.institution_type ? typeLabel(r.institution_type) : <span className="faint">-</span>}</td>
                    <td className="text-sm">
                      {r.city ? `${r.city}${r.state ? `, ${r.state}` : ""}` : <span className="faint">{tr("adminInstitutions.profileIncomplete")}</span>}
                    </td>
                    <td className="text-sm muted break-any">{r.email ?? <span className="faint">-</span>}</td>
                    <td>
                      <StatusBadge status={r.status} />
                    </td>
                    <td>
                      <div className="row gap-2">
                        <Link href={`/admin/institutions/${r.id}`} className="btn btn-secondary btn-sm">
                          <Icon.Pencil size={14} />{" "}{tr("adminInstitutions.edit")}
                        </Link>
                        <Button size="sm" variant="secondary" onClick={() => setAddingTo(r)} aria-label={tr("adminInstitutions.addUserTo", { name: r.name })}>
                          <Icon.Plus size={14} />{" "}{tr("adminInstitutions.addUser")}
                        </Button>
                        <MoreMenu label={tr("adminInstitutions.moreActions", { name: r.name })}>
                        <Link href={`/admin/institutions/${r.id}/import`} className="btn btn-ghost btn-sm" aria-label={tr("adminInstitutions.importUsersInto", { name: r.name })}>
                          {tr("adminInstitutions.importUsers")}
                        </Link>
                        <Link href={`/admin/institutions/${r.id}/password-resets`} className="btn btn-ghost btn-sm" aria-label={tr("adminInstitutions.resetPasswordsOf", { name: r.name })}>
                          {tr("adminInstitutions.resetPasswords")}
                        </Link>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => setToggling(r)}
                          aria-label={r.status === "active" ? tr("adminInstitutions.disableName", { name: r.name }) : tr("adminInstitutions.enableName", { name: r.name })}
                        >
                          {r.status === "active" ? tr("adminInstitutions.disable") : tr("adminInstitutions.enable")}
                        </Button>
                        </MoreMenu>
                      </div>
                    </td>
                  </tr>
                ))}
              </Table>
            );
          }}
        </AsyncView>
      </Card>

      {addingTo && <AddCollegeUserDialog college={addingTo} onClose={() => setAddingTo(null)} />}

      <ConfirmDialog
        open={toggling !== null}
        onClose={() => setToggling(null)}
        onConfirm={toggleStatus}
        title={toggling?.status === "active" ? tr("adminInstitutions.disableInstitution") : tr("adminInstitutions.enableInstitution")}
        message={
          toggling?.status === "active"
            ? tr("adminInstitutions.willBeSuspendedYouCan", { name: toggling?.name })
            : tr("adminInstitutions.willBeReactivated", { name: toggling?.name })
        }
        confirmLabel={toggling?.status === "active" ? tr("adminInstitutions.disable") : tr("adminInstitutions.enable")}
        tone={toggling?.status === "active" ? "danger" : "success"}
        loading={busy}
      />
    </>
  );
}
