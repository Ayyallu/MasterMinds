"use client";

import { useMemo, useState } from "react";
import { api, apiBlob } from "@/lib/api";
import { formatInZone, safeZone } from "@/lib/zonedTime";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { hasRole } from "@/lib/session";
import {
  AsyncView,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Input,
  PageHeader,
  Select,
  Table,
  useAsync,
  useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";

type AuditEvent = {
  id: number;
  created_at: string;
  time_zone: string;
  event_type: string;
  actor_user_id: number | null;
  actor_name: string | null;
  actor_email: string | null;
  institution_id: number | null;
  institution_name: string | null;
  target: string | null;
  reason: string | null;
  detail: Record<string, unknown> | null;
};
type AuditPage = { items: AuditEvent[]; total: number; page: number; page_size: number; time_zone: string };
type Filters = { actions: string[]; actors: { id: number; full_name: string; email: string | null }[] };
type InstitutionRow = { id: number; name: string; code: string };
type Period = "" | "today" | "7" | "30" | "custom";

/** "score.corrected" -> "Score corrected" */
function actionLabel(type: string): string {
  const text = type.replace(/[._]/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Today's date (YYYY-MM-DD) in the given zone, shifted by `days`. */
function dayIn(zone: string, days = 0): string {
  const d = new Date(Date.now() + days * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: safeZone(zone), year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

function detailText(detail: Record<string, unknown> | null): string {
  if (!detail) return "";
  return Object.entries(detail)
    .filter(([k]) => k !== "reason")
    .map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" · ");
}

export default function AuditLogPage() {
  const me = useMe();
  const toast = useToast();
  const platform = me.is_super_admin;
  const ownInstitution = me.active_institution_id;
  const allowed = platform || (hasRole(me, "institution_admin") && ownInstitution);

  const [institution, setInstitution] = useState<string>("");
  const [action, setAction] = useState("");
  const [actor, setActor] = useState("");
  const [period, setPeriod] = useState<Period>("30");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [zone, setZone] = useState("UTC");
  const [exporting, setExporting] = useState(false);

  const base = platform ? "/admin/audit-events" : `/institutions/${ownInstitution}/audit-events`;

  const query = useMemo(() => {
    const p = new URLSearchParams();
    if (platform && institution) p.set("institution_id", institution);
    if (action) p.set("action", action);
    if (actor) p.set("actor_user_id", actor);
    if (period === "today") p.set("date_from", dayIn(zone));
    if (period === "7" || period === "30") p.set("date_from", dayIn(zone, -(Number(period) - 1)));
    if (period === "custom") {
      if (from) p.set("date_from", from);
      if (to) p.set("date_to", to);
    }
    return p;
  }, [platform, institution, action, actor, period, from, to, zone]);

  const institutions = useAsync<InstitutionRow[]>(
    () => (platform ? api("/admin/institutions") : Promise.resolve([])),
    [platform],
  );
  const filters = useAsync<Filters>(() => {
    if (!allowed) return Promise.resolve({ actions: [], actors: [] });
    const p = platform && institution ? `?institution_id=${institution}` : "";
    return api(`${base}/filters${p}`);
  }, [base, institution, allowed]);
  const events = useAsync<AuditPage>(async () => {
    if (!allowed) return { items: [], total: 0, page: 1, page_size: 50, time_zone: "UTC" };
    const p = new URLSearchParams(query);
    p.set("page", String(page));
    const res = await api<AuditPage>(`${base}?${p.toString()}`);
    setZone(res.time_zone);
    return res;
  }, [base, query.toString(), page, allowed]);

  const categories = useMemo(() => {
    const set = new Set((filters.data?.actions ?? []).map((a) => a.split(".")[0] + "."));
    return [...set].sort();
  }, [filters.data]);

  function change<T>(setter: (v: T) => void) {
    return (v: T) => {
      setter(v);
      setPage(1);
    };
  }

  async function exportCsv() {
    setExporting(true);
    try {
      const blob = await apiBlob(`${base}.csv?${query.toString()}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = platform ? "audit-log-platform.csv" : "audit-log.csv";
      a.click();
      URL.revokeObjectURL(url);
      toast.push(tr("adminAudit.auditLogExported"), "success");
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminAudit.exportFailed"), "error");
    } finally {
      setExporting(false);
    }
  }

  if (!allowed) {
    return (
      <>
        <PageHeader title={tr("adminAudit.auditLog")} />
        <Card><p className="muted">{tr("adminAudit.onlyInstitutionAdminsAndSuper")}</p></Card>
      </>
    );
  }

  const data = events.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <PageHeader
        title={tr("adminAudit.auditLog")}
        subtitle={
          platform
            ? tr("adminAudit.everyRecordedActionAcrossThe")
            : tr("adminAudit.whoDidWhatInYour")
        }
        actions={
          <Button variant="secondary" icon={<Icon.FileText size={16} />} onClick={exportCsv} loading={exporting}>
            {tr("adminAudit.exportCsv")}
          </Button>
        }
      />

      <Card pad={false}>
        <CardHeader
          title={data ? tr("adminAudit.event", { total: data.total.toLocaleString(), v: data.total === 1 ? "" : "s" }) : tr("adminAudit.events")}
          action={
            <div className="row gap-2 wrap">
              {platform && (
                <Select value={institution} onChange={(e) => change(setInstitution)(e.target.value)} aria-label={tr("adminAudit.institutionFilter")} style={{ width: 190 }}>
                  <option value="">{tr("adminAudit.allInstitutions")}</option>
                  {(institutions.data ?? []).map((i) => (
                    <option key={i.id} value={String(i.id)}>{i.name}</option>
                  ))}
                </Select>
              )}
              <Select value={action} onChange={(e) => change(setAction)(e.target.value)} aria-label={tr("adminAudit.actionFilter")} style={{ width: 200 }}>
                <option value="">{tr("adminAudit.allActions")}</option>
                {categories.length > 0 && (
                  <optgroup label={tr("adminAudit.groups")}>
                    {categories.map((c) => <option key={c} value={c}>{tr("adminAudit.allEvents", { v: actionLabel(c).toLowerCase() })}</option>)}
                  </optgroup>
                )}
                <optgroup label={tr("adminAudit.actions")}>
                  {(filters.data?.actions ?? []).map((a) => <option key={a} value={a}>{actionLabel(a)}</option>)}
                </optgroup>
              </Select>
              <Select value={actor} onChange={(e) => change(setActor)(e.target.value)} aria-label={tr("adminAudit.personFilter")} style={{ width: 180 }}>
                <option value="">{tr("adminAudit.anyone")}</option>
                {(filters.data?.actors ?? []).map((u) => (
                  <option key={u.id} value={String(u.id)}>{u.full_name}</option>
                ))}
              </Select>
              <Select value={period} onChange={(e) => change(setPeriod)(e.target.value as Period)} aria-label={tr("adminAudit.dateFilter")} style={{ width: 150 }}>
                <option value="">{tr("adminAudit.anyTime")}</option>
                <option value="today">{tr("adminAudit.today")}</option>
                <option value="7">{tr("adminAudit.last7Days")}</option>
                <option value="30">{tr("adminAudit.last30Days")}</option>
                <option value="custom">{tr("adminAudit.customRange")}</option>
              </Select>
              {period === "custom" && (
                <>
                  <Input type="date" value={from} onChange={(e) => change(setFrom)(e.target.value)} aria-label={tr("adminAudit.fromDate")} style={{ width: 150 }} />
                  <Input type="date" value={to} onChange={(e) => change(setTo)(e.target.value)} aria-label={tr("adminAudit.toDate")} style={{ width: 150 }} />
                </>
              )}
            </div>
          }
        />
        <AsyncView
          state={events}
          isEmpty={(d) => d.items.length === 0}
          empty={
            <EmptyState icon={<Icon.Shield size={24} />} title={tr("adminAudit.noEventsMatch")}>
              {tr("adminAudit.tryAWiderDateRange")}
            </EmptyState>
          }
        >
          {(d) => (
            <>
              <Table columns={[tr("adminAudit.time"), tr("adminAudit.action"), tr("adminAudit.by"), ...(platform ? [tr("adminAudit.institution")] : []), tr("adminAudit.target"), tr("adminAudit.reasonDetails")]}>
                {d.items.map((ev) => (
                  <tr key={ev.id}>
                    <td className="text-sm" style={{ whiteSpace: "nowrap" }}>
                      {formatInZone(ev.created_at, ev.time_zone)}
                      {platform && <div className="muted text-xs">{ev.time_zone}</div>}
                    </td>
                    <td><Badge>{actionLabel(ev.event_type)}</Badge></td>
                    <td className="text-sm">
                      {ev.actor_user_id === null ? (
                        <span className="muted">{tr("adminAudit.system")}</span>
                      ) : (
                        <>
                          <div className="strong">{ev.actor_name ?? tr("adminAudit.user", { actor_user_id: ev.actor_user_id })}</div>
                          {ev.actor_email && <div className="muted text-xs">{ev.actor_email}</div>}
                        </>
                      )}
                    </td>
                    {platform && <td className="text-sm">{ev.institution_name ?? <span className="muted">{tr("adminAudit.platform")}</span>}</td>}
                    <td className="mono text-xs">{ev.target ?? "—"}</td>
                    <td className="text-sm">
                      {ev.reason && <div>{ev.reason}</div>}
                      {detailText(ev.detail) && <div className="muted text-xs">{detailText(ev.detail)}</div>}
                      {!ev.reason && !detailText(ev.detail) && <span className="muted">—</span>}
                    </td>
                  </tr>
                ))}
              </Table>
              <div className="row gap-3 card-pad" style={{ justifyContent: "space-between", alignItems: "center" }}>
                <span className="muted text-sm">
                  {tr("adminAudit.pageOfNewestFirst50", { page: d.page, pages })}
                </span>
                <div className="row gap-2">
                  <Button variant="secondary" size="sm" disabled={d.page <= 1} onClick={() => setPage(d.page - 1)} icon={<Icon.ChevronLeft size={14} />}>
                    {tr("adminAudit.newer")}
                  </Button>
                  <Button variant="secondary" size="sm" disabled={d.page >= pages} onClick={() => setPage(d.page + 1)}>
                    {tr("adminAudit.older")}{" "}<Icon.ChevronRight size={14} />
                  </Button>
                </div>
              </div>
            </>
          )}
        </AsyncView>
      </Card>
    </>
  );
}
