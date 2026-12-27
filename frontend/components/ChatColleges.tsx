"use client";

/* The Super Admin turns the chatbot on or off for each college. "On" makes it
   available: its College Admin then turns it on for students. */
import { useState } from "react";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { Alert, AsyncView, Badge, Button, Card, EmptyState, Table, useAsync, useToast } from "@/components/ui";

type College = {
  institution_id: number; name: string; code: string; allowed: boolean; on_for_students: boolean; documents: number;
};

export function ChatColleges() {
  const toast = useToast();
  const state = useAsync(() => api<{ server_on: boolean; colleges: College[] }>("/admin/chat/colleges"), []);
  const [busy, setBusy] = useState<number | null>(null);

  async function change(c: College) {
    setBusy(c.institution_id);
    try {
      await api(`/admin/chat/colleges/${c.institution_id}`, { method: "PUT", body: { allowed: !c.allowed } });
      toast.push(tr(c.allowed ? "chatbot.collegeTurnedOff" : "chatbot.collegeTurnedOn", { name: c.name }), "success");
      await state.reload();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("chatbot.failed"), "error");
    } finally {
      setBusy(null);
    }
  }

  return (
    <AsyncView state={state}>
      {({ server_on, colleges }) => (
        <div className="stack gap-4">
          {!server_on && <Alert tone="warning">{tr("chatbot.serverOff")}</Alert>}
          <Alert tone="info">{tr("chatbot.testFirst")}</Alert>
          <Card pad={false}>
            {colleges.length === 0 ? (
              <EmptyState title={tr("chatbot.noColleges")} />
            ) : (
              <Table columns={[tr("chatbot.college"), tr("chatbot.title"), tr("chatbot.forStudents"), tr("chatbot.documents"), tr("chatbot.change")]}>
                {colleges.map((c) => (
                  <tr key={c.institution_id}>
                    <td>
                      <div className="stack">
                        <span className="strong">{c.name}</span>
                        <span className="muted text-xs mono">{c.code}</span>
                      </div>
                    </td>
                    <td><Badge tone={c.allowed ? "success" : "neutral"}>{tr(c.allowed ? "chatbot.on" : "chatbot.off")}</Badge></td>
                    <td className="text-sm">
                      {tr(!c.allowed ? "chatbot.off" : c.on_for_students ? "chatbot.on" : "chatbot.waitingForAdmin")}
                    </td>
                    <td>{c.documents}</td>
                    <td>
                      <Button
                        size="sm"
                        variant={c.allowed ? "secondary" : "primary"}
                        loading={busy === c.institution_id}
                        disabled={busy !== null}
                        onClick={() => void change(c)}
                        aria-label={tr(c.allowed ? "chatbot.turnOffFor" : "chatbot.turnOnFor", { name: c.name })}
                      >
                        {tr(c.allowed ? "chatbot.turnOff" : "chatbot.turnOn")}
                      </Button>
                    </td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        </div>
      )}
    </AsyncView>
  );
}
