"use client";

/* US-61: the College Admin turns the chatbot on or off and sees which courses
   have shared material. Documents are shared from Courses (CourseSyllabus). */
import { useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { useMe } from "@/components/SessionProvider";
import { Alert, Badge, Button, Card, CardHeader, LoadingState, PageHeader, Table, useToast } from "@/components/ui";

type ChatSettings = {
  available: boolean;
  enabled: boolean;
  courses: { id: number; code: string; name: string; documents: number }[];
};

const msg = (err: unknown) => (err instanceof Error ? err.message : tr("chatbot.failed"));

export default function ChatbotPage() {
  const me = useMe();
  const toast = useToast();
  const isAdmin = me.roles.includes("institution_admin");
  const path = `/institutions/${me.active_institution_id}/chat/settings`;
  const [data, setData] = useState<ChatSettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!isAdmin) return;
    let live = true;
    api<ChatSettings>(path)
      .then((d) => live && setData(d))
      .catch((err) => live && setError(msg(err)));
    return () => {
      live = false;
    };
  }, [path, isAdmin]);

  async function change(enabled: boolean) {
    setBusy(true);
    setError(null);
    try {
      setData(await api<ChatSettings>(path, { method: "PUT", body: { enabled } }));
      toast.push(enabled ? tr("chatbot.turnedOn") : tr("chatbot.turnedOff"), "success");
    } catch (err) {
      setError(msg(err));
    } finally {
      setBusy(false);
    }
  }

  if (!isAdmin) return <Alert tone="error">{tr("chatbot.adminsOnly")}</Alert>;
  return (
    <>
      <PageHeader title={tr("chatbot.title")} subtitle={tr("chatbot.subtitle")} />
      <div className="stack gap-4" style={{ maxWidth: 760 }}>
        {error && <Alert tone="error">{error}</Alert>}
        {!data && !error && <LoadingState label={tr("common.loading")} />}
        {data && !data.available && <Alert tone="info">{tr("chatbot.notAvailable")}</Alert>}
        {data?.available && (
          <>
            <Card pad={false}>
              <CardHeader
                title={
                  <span className="row gap-2">
                    {tr("chatbot.status")}
                    <Badge tone={data.enabled ? "success" : "neutral"}>{data.enabled ? tr("chatbot.on") : tr("chatbot.off")}</Badge>
                  </span>
                }
              />
              <div className="card-pad stack gap-3">
                <p style={{ margin: 0 }}>{data.enabled ? tr("chatbot.onHelp") : tr("chatbot.offHelp")}</p>
                <div>
                  <Button variant={data.enabled ? "secondary" : "primary"} loading={busy} onClick={() => void change(!data.enabled)}>
                    {data.enabled ? tr("chatbot.turnOff") : tr("chatbot.turnOn")}
                  </Button>
                </div>
              </div>
            </Card>
            <Card pad={false}>
              <CardHeader title={tr("chatbot.courses")} />
              <div className="card-pad stack gap-3">
                {data.courses.length === 0 ? (
                  <p className="muted" style={{ margin: 0 }}>{tr("chatbot.noCourses")}</p>
                ) : (
                  <Table columns={[tr("chatbot.course"), tr("chatbot.documents")]}>
                    {data.courses.map((c) => (
                      <tr key={c.id}>
                        <td>{c.code} {c.name}</td>
                        <td>{c.documents}</td>
                      </tr>
                    ))}
                  </Table>
                )}
                <p style={{ margin: 0 }}>{tr("chatbot.howToShare")}</p>
                <div>
                  <Link href="/admin/courses">{tr("chatbot.openCourses")}</Link>
                </div>
              </div>
            </Card>
          </>
        )}
      </div>
    </>
  );
}
