"use client";

/* US-18 (gap #10): timeline of one attempt's integrity signals, for College
   Admins. Evidence for a fair human review, not proof and never a penalty. */
import { api } from "@/lib/api";
import { Alert, Button, Dialog, Table, useAsync } from "./ui";
import { tr } from "@/lib/i18n";

type Event = { kind: "device" | "left_tab"; at: string; duration_seconds: number | null; ip: string | null; user_agent: string | null };
type Timeline = {
  attempt_id: number; student_name: string | null; register_number: string | null;
  started_at: string; submitted_at: string | null; left_tab_count: number; left_tab_seconds: number;
  devices: number; events: Event[];
};

const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

function seconds(n: number): string {
  return n >= 60 ? tr("integrity.minSec", { m: Math.floor(n / 60), s: n % 60 }) : tr("integrity.sec", { s: n });
}

export function IntegrityTimeline({ institutionId, attemptId, onClose }: { institutionId: number; attemptId: number; onClose: () => void }) {
  const state = useAsync<Timeline>(() => api(`/institutions/${institutionId}/attempts/${attemptId}/integrity`), [institutionId, attemptId]);
  const tl = state.data;
  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("integrity.title", { name: tl?.student_name ?? "" })}
      actions={<Button variant="secondary" onClick={onClose}>{tr("integrity.close")}</Button>}
    >
      {state.error ? (
        <Alert tone="error">{state.error}</Alert>
      ) : !tl ? (
        <p className="muted">{tr("integrity.loading")}</p>
      ) : (
        <div className="stack gap-4">
          <p className="muted text-sm" style={{ margin: 0 }}>{tr("integrity.explain")}</p>
          <p style={{ margin: 0 }}>
            {tr("integrity.summary", { n: tl.left_tab_count, total: seconds(tl.left_tab_seconds), devices: tl.devices })}
          </p>
          <Table columns={[tr("integrity.time"), tr("integrity.event"), tr("integrity.details")]}>
            <tr>
              <td className="tabular">{time(tl.started_at)}</td>
              <td>{tr("integrity.started")}</td>
              <td />
            </tr>
            {tl.events.map((e, i) => (
              <tr key={i}>
                <td className="tabular">{time(e.at)}</td>
                <td>{e.kind === "left_tab" ? tr("integrity.leftTab") : tr("integrity.device")}</td>
                <td className="text-sm" style={{ overflowWrap: "anywhere" }}>
                  {e.kind === "left_tab"
                    ? seconds(e.duration_seconds ?? 0)
                    : [e.ip, e.user_agent].filter(Boolean).join(" · ") || "—"}
                </td>
              </tr>
            ))}
            {tl.submitted_at && (
              <tr>
                <td className="tabular">{time(tl.submitted_at)}</td>
                <td>{tr("integrity.submitted")}</td>
                <td />
              </tr>
            )}
          </Table>
        </div>
      )}
    </Dialog>
  );
}
