"use client";

/* US-122: the College Admin decides whether students see their internal marks. */
import { useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Alert, Badge, Button, Card, CardHeader, LoadingState, PageHeader, useAsync, useToast } from "@/components/ui";
import { tr } from "@/lib/i18n";

type Settings = { internal_marks: boolean };

export default function StudentMarksSettingPage() {
  const me = useMe();
  const toast = useToast();
  const url = `/institutions/${me.active_institution_id}/student-settings`;
  const isAdmin = me.roles.includes("institution_admin");
  const settings = useAsync<Settings | null>(async () => (isAdmin ? api<Settings>(url) : null), [url, isAdmin]);
  const [busy, setBusy] = useState(false);

  if (!isAdmin) return <Alert tone="error">{tr("aiMarking.adminsOnly")}</Alert>;
  if (settings.error) return <Alert tone="error">{settings.error}</Alert>;
  if (!settings.data) return <LoadingState />;
  const shown = settings.data.internal_marks;

  async function change() {
    setBusy(true);
    try {
      await api(url, { method: "PUT", body: { internal_marks: !shown } });
      toast.push(tr(shown ? "studentMarks.hidden" : "studentMarks.shown"), "success");
      settings.reload();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("aiMarking.failed"), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={tr("studentMarks.title")} subtitle={tr("studentMarks.subtitle")} />
      <Card pad={false} style={{ maxWidth: 720 }}>
        <CardHeader
          title={tr("studentMarks.setting")}
          action={<Badge tone={shown ? "success" : "neutral"} dot>{tr(shown ? "aiMarking.on" : "aiMarking.off")}</Badge>}
        />
        <div className="card-pad stack gap-4">
          <ul className="stack gap-2" style={{ margin: 0, paddingInlineStart: "var(--s-5)", lineHeight: 1.6 }}>
            <li>{tr("studentMarks.pointOwn")}</li>
            <li>{tr("studentMarks.pointPublished")}</li>
            <li>{tr("studentMarks.pointResults")}</li>
          </ul>
          <div>
            <Button variant={shown ? "secondary" : "primary"} loading={busy} onClick={() => void change()}>
              {tr(shown ? "aiMarking.turnOff" : "aiMarking.turnOn")}
            </Button>
          </div>
        </div>
      </Card>
    </>
  );
}
