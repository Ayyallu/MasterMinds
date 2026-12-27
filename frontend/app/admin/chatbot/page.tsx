"use client";

/* The Super Admin turns the chatbot on or off per college (ChatColleges).
   US-61, US-63: the College Admin turns the chatbot on or off, limits its use
   and sees which courses have shared material. Documents are shared from Courses (CourseSyllabus). */
import { useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { ChatColleges } from "@/components/ChatColleges";
import { CollegeDocuments } from "@/components/CollegeDocuments";
import { useMe } from "@/components/SessionProvider";
import { Alert, Badge, Button, Card, CardHeader, Field, Input, LoadingState, PageHeader, Table, useToast } from "@/components/ui";

type Limits = { daily_limit: number; budget_percent: number; monthly_questions: number };

type ChatSettings = {
  available: boolean;
  enabled: boolean;
  courses: { id: number; code: string; name: string; documents: number }[];
  limits: Limits;
  month: {
    own_key: boolean;
    questions: number;
    spent_inr: string;
    share_inr: string;
    paused: "questions" | "share" | "budget" | "no_price" | "no_key" | null;
  };
};

const PAUSED = {
  questions: "chatbot.pausedQuestions",
  share: "chatbot.pausedShare",
  budget: "chatbot.pausedBudget",
  no_price: "chatbot.pausedNoPrice",
  no_key: "chatbot.pausedNoKey",
} as const;

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const rupees = (v: string) => inr.format(Number(v));

const msg = (err: unknown) => (err instanceof Error ? err.message : tr("chatbot.failed"));

export default function ChatbotPage() {
  const me = useMe();
  if (me.is_super_admin) {
    return (
      <>
        <PageHeader title={tr("chatbot.title")} subtitle={tr("chatbot.subtitlePlatform")} />
        <ChatColleges />
      </>
    );
  }
  return <CollegeChatbot />;
}

function CollegeChatbot() {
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
            <LimitsCard
              data={data}
              path={`/institutions/${me.active_institution_id}/chat/limits`}
              onSaved={(d) => {
                setData(d);
                toast.push(tr("chatbot.limitsSaved"), "success");
              }}
            />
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
            {me.active_institution_id !== undefined && <CollegeDocuments institutionId={me.active_institution_id} />}
          </>
        )}
      </div>
    </>
  );
}

/** US-63: how much students may use it, and where this month stands. */
function LimitsCard({ data, path, onSaved }: { data: ChatSettings; path: string; onSaved: (d: ChatSettings) => void }) {
  const { limits, month } = data;
  const [form, setForm] = useState({
    daily_limit: String(limits.daily_limit),
    budget_percent: String(limits.budget_percent),
    monthly_questions: String(limits.monthly_questions),
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (Object.values(form).some((v) => !/^\d+$/.test(v.trim()))) return setError(tr("chatbot.wholeNumbers"));
    setBusy(true);
    setError(null);
    try {
      const body = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, Number(v)]));
      onSaved(await api<ChatSettings>(path, { method: "PUT", body }));
    } catch (err) {
      setError(msg(err));
    } finally {
      setBusy(false);
    }
  }

  const input = (name: keyof Limits) => (
    <Input id={`chat-${name}`} inputMode="numeric" value={form[name]} onChange={(e) => setForm({ ...form, [name]: e.target.value })} />
  );
  return (
    <Card pad={false}>
      <CardHeader title={tr("chatbot.limits")} />
      <form className="card-pad stack gap-3" onSubmit={save} noValidate>
        {month.paused && <Alert tone="warning">{tr(PAUSED[month.paused])}</Alert>}
        <p style={{ margin: 0 }} data-testid="chat-month">
          {month.own_key
            ? tr("chatbot.monthQuestions", { n: month.questions, limit: limits.monthly_questions })
            : tr("chatbot.monthSpend", { spent: rupees(month.spent_inr), share: rupees(month.share_inr), n: month.questions })}
        </p>
        <Field label={tr("chatbot.dailyLimit")} htmlFor="chat-daily_limit">{input("daily_limit")}</Field>
        {month.own_key ? (
          <Field label={tr("chatbot.monthlyQuestions")} htmlFor="chat-monthly_questions" hint={tr("chatbot.monthlyQuestionsHint")}>
            {input("monthly_questions")}
          </Field>
        ) : (
          <Field label={tr("chatbot.budgetPercent")} htmlFor="chat-budget_percent" hint={tr("chatbot.budgetPercentHint")}>
            {input("budget_percent")}
          </Field>
        )}
        {error && <Alert tone="error">{error}</Alert>}
        <div className="row wrap gap-3" style={{ alignItems: "center" }}>
          <Button type="submit" loading={busy}>{tr("chatbot.saveLimits")}</Button>
          <Link href="/admin/ai-usage">{tr("chatbot.seeUsage")}</Link>
        </div>
      </form>
    </Card>
  );
}
