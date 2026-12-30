"use client";

/* US-113: the College Admin decides whether AI may suggest marks. */
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Alert, Badge, Button, Card, CardHeader, ConfirmDialog, LoadingState, PageHeader, useAsync, useToast } from "@/components/ui";
import { useState } from "react";
import { tr } from "@/lib/i18n";

type Settings = { enabled: boolean; provider: string; model: string };

/** Names of companies stay the same in every language. */
const COMPANY: Record<string, string> = { nvidia: "NVIDIA", openai: "OpenAI", claude: "Anthropic (Claude)" };

export default function AiMarkingPage() {
  const me = useMe();
  const toast = useToast();
  const url = `/institutions/${me.active_institution_id}/ai-marking`;
  const isAdmin = me.roles.includes("institution_admin");
  const settings = useAsync<Settings | null>(async () => (isAdmin ? api<Settings>(url) : null), [url, isAdmin]);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  if (!isAdmin) return <Alert tone="error">{tr("aiMarking.adminsOnly")}</Alert>;
  if (settings.error) return <Alert tone="error">{settings.error}</Alert>;
  if (!settings.data) return <LoadingState />;
  const { enabled, provider } = settings.data;
  const company = COMPANY[provider] ?? tr("aiMarking.demoAi");

  async function change(next: boolean) {
    setBusy(true);
    try {
      await api(url, { method: "PUT", body: { enabled: next } });
      toast.push(next ? tr("aiMarking.turnedOn") : tr("aiMarking.turnedOff"), "success");
      settings.reload();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("aiMarking.failed"), "error");
    } finally {
      setBusy(false);
      setAsking(false);
    }
  }

  return (
    <>
      <PageHeader title={tr("aiMarking.title")} subtitle={tr("aiMarking.subtitle")} />
      <Card pad={false} style={{ maxWidth: 720 }}>
        <CardHeader
          title={tr("aiMarking.setting")}
          action={<Badge tone={enabled ? "success" : "neutral"} dot>{enabled ? tr("aiMarking.on") : tr("aiMarking.off")}</Badge>}
        />
        <div className="card-pad stack gap-4">
          <ul className="stack gap-2" style={{ margin: 0, paddingInlineStart: "var(--s-5)", lineHeight: 1.6 }}>
            <li>{tr("aiMarking.pointPerson")}</li>
            <li>{tr("aiMarking.pointSent", { company })}</li>
            <li>{tr("aiMarking.pointNames")}</li>
            <li>{tr("aiMarking.pointTold")}</li>
            <li>{tr("aiMarking.pointModel")}</li>
          </ul>
          <Alert tone="warning">{tr("aiMarking.checkFirst")}</Alert>
          <div>
            {enabled ? (
              <Button variant="secondary" loading={busy} onClick={() => void change(false)}>{tr("aiMarking.turnOff")}</Button>
            ) : (
              <Button onClick={() => setAsking(true)}>{tr("aiMarking.turnOn")}</Button>
            )}
          </div>
        </div>
      </Card>
      <ConfirmDialog
        open={asking}
        onClose={() => setAsking(false)}
        onConfirm={() => void change(true)}
        title={tr("aiMarking.confirmTitle")}
        message={tr("aiMarking.confirmMessage", { company })}
        confirmLabel={tr("aiMarking.turnOn")}
        loading={busy}
      />
    </>
  );
}
