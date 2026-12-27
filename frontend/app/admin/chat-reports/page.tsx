"use client";

/* US-64: chatbot answers that students reported, for the course's faculty,
   its Head of Department and College Admins; those about the college go to
   College Admins only (US-81). It never says who sent them. */
import { useState } from "react";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { MathText } from "@/components/MathText";
import { useMe } from "@/components/SessionProvider";
import {
  Alert, AsyncView, Badge, Button, Card, Dialog, EmptyState, Field, Input, PageHeader, Tabs, Textarea, useAsync, useToast,
} from "@/components/ui";

type Report = {
  id: number;
  course_code: string | null; // null: about the college itself (US-81)
  course_name: string | null;
  question: string;
  answer: string;
  sources: { title: string; label: string }[];
  reason: string;
  created_at: string;
  correction: string | null;
  in_course_material: boolean;
};
type Listed = { waiting: number; reports: Report[] };

const pre = { margin: 0, whiteSpace: "pre-wrap" } as const;

export default function ChatReportsPage() {
  const me = useMe();
  const toast = useToast();
  const base = `/institutions/${me.active_institution_id}/chat/reports`;
  const [tab, setTab] = useState<"waiting" | "corrected">("waiting");
  const state = useAsync<Listed>(() => api<Listed>(`${base}?corrected=${tab === "corrected"}`), [base, tab]);
  const [open, setOpen] = useState<{ report: Report; action: "correct" | "material" } | null>(null);

  if (!me.chat_available) return <Alert tone="info">{tr("chatbot.notAvailable")}</Alert>;
  return (
    <>
      <PageHeader title={tr("chatReports.title")} subtitle={tr("chatReports.subtitle")} />
      <div className="stack gap-4" style={{ maxWidth: 860 }}>
        <Tabs
          tabs={[
            { id: "waiting", label: tr("chatReports.waiting") },
            { id: "corrected", label: tr("chatReports.corrected") },
          ]}
          value={tab}
          onChange={setTab}
        />
        <AsyncView state={state}>
          {(data) =>
            data.reports.length === 0 ? (
              <Card>
                <EmptyState title={tr(tab === "waiting" ? "chatReports.noneWaiting" : "chatReports.noneCorrected")} />
              </Card>
            ) : (
              <ul className="stack gap-4" style={{ margin: 0, padding: 0, listStyle: "none" }}>
                {data.reports.map((r) => (
                  <li key={r.id}>
                    <Card className="stack gap-3">
                      <div className="row between wrap gap-2">
                        <span className="strong">{r.course_code ? `${r.course_code} ${r.course_name}` : tr("collegeDocs.title")}</span>
                        <span className="muted text-sm">{new Date(r.created_at).toLocaleDateString(undefined, { dateStyle: "medium" })}</span>
                      </div>
                      <Part label={tr("chatReports.question")} text={r.question} />
                      <Part label={tr("chatReports.answer")} text={r.answer}>
                        <p className="muted text-sm break-any" style={{ margin: 0 }}>
                          {tr("tryChat.from", { pages: r.sources.map((s) => `${s.title}, ${s.label}`).join("; ") })}
                        </p>
                      </Part>
                      <Part label={tr("chatReports.reason")} text={r.reason} />
                      {r.correction && <Part label={tr("chatReports.correction")} text={r.correction} />}
                      <div className="row wrap gap-2">
                        {r.in_course_material ? (
                          <Badge tone="success">{tr(r.course_code ? "chatReports.inMaterial" : "chatReports.inCollege")}</Badge>
                        ) : (
                          <>
                            <Button size="sm" variant={r.correction ? "secondary" : "primary"} onClick={() => setOpen({ report: r, action: "correct" })}>
                              {tr(r.correction ? "chatReports.change" : "chatReports.write")}
                            </Button>
                            {r.correction && (
                              <Button size="sm" onClick={() => setOpen({ report: r, action: "material" })}>{tr(r.course_code ? "chatReports.add" : "chatReports.addCollege")}</Button>
                            )}
                          </>
                        )}
                      </div>
                    </Card>
                  </li>
                ))}
              </ul>
            )
          }
        </AsyncView>
      </div>
      {open?.action === "correct" && (
        <CorrectDialog
          report={open.report}
          url={`${base}/${open.report.id}/correct`}
          onClose={() => setOpen(null)}
          onDone={(saved) => {
            toast.push(tr("chatReports.saved"), "success");
            setOpen({ report: saved, action: "material" }); // offer it to everyone next
            state.reload();
          }}
        />
      )}
      {open?.action === "material" && (
        <MaterialDialog
          report={open.report}
          url={`${base}/${open.report.id}/course-material`}
          onClose={() => setOpen(null)}
          onDone={() => {
            toast.push(tr(open.report.course_code ? "chatReports.added" : "chatReports.addedCollege"), "success");
            setOpen(null);
            state.reload();
          }}
        />
      )}
    </>
  );
}

function Part({ label, text, children }: { label: string; text: string; children?: React.ReactNode }) {
  return (
    <div className="stack gap-1">
      <span className="muted text-sm">{label}</span>
      <p className="break-any" style={pre}><MathText text={text} /></p>
      {children}
    </div>
  );
}

/** Sends one change and shows why it was refused. */
function useSend(url: string, onDone: (saved: Report) => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const send = async (body: object) => {
    setBusy(true);
    setError(null);
    try {
      onDone(await api<Report>(url, { method: "POST", body }));
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("chatReports.failed"));
      setBusy(false);
    }
  };
  return { busy, error, send };
}

type DialogProps = { report: Report; url: string; onClose: () => void; onDone: (saved: Report) => void };

function CorrectDialog({ report, url, onClose, onDone }: DialogProps) {
  const [text, setText] = useState(report.correction ?? "");
  const { busy, error, send } = useSend(url, onDone);
  return (
    <Dialog
      open
      onClose={onClose}
      title={tr(report.correction ? "chatReports.change" : "chatReports.write")}
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>{tr("ui.cancel")}</Button>
          <Button loading={busy} disabled={text.trim().length < 3} onClick={() => void send({ correction: text })}>{tr("chatReports.save")}</Button>
        </>
      }
    >
      <div className="stack gap-3">
        <Field label={tr("chatReports.correction")} htmlFor="correction" hint={tr("chatReports.correctionHint")}>
          <Textarea id="correction" rows={5} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}

function MaterialDialog({ report, url, onClose, onDone }: DialogProps) {
  const [question, setQuestion] = useState(report.question.slice(0, 500));
  const [confirmed, setConfirmed] = useState(false);
  const { busy, error, send } = useSend(url, onDone);
  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("chatReports.addTitle")}
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>{tr("chatReports.notNow")}</Button>
          <Button
            loading={busy}
            disabled={!confirmed || question.trim().length < 3}
            onClick={() => void send({ question, no_exam_questions: confirmed })}
          >
            {tr(report.course_code ? "chatReports.add" : "chatReports.addCollege")}
          </Button>
        </>
      }
    >
      <div className="stack gap-3">
        <p style={{ margin: 0 }}>{tr(report.course_code ? "chatReports.addHelp" : "chatReports.addHelpCollege")}</p>
        <Field label={tr("chatReports.question")} htmlFor="material-question" hint={tr("chatReports.questionHint")}>
          <Input id="material-question" maxLength={500} value={question} onChange={(e) => setQuestion(e.target.value)} />
        </Field>
        <Part label={tr("chatReports.correction")} text={report.correction ?? ""} />
        <label className="row gap-2">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          <span>{tr("chatReports.confirm")}</span>
        </label>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
