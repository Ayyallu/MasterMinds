"use client";

/* US-129: questions that students reported, each once, for the course's
   faculty, its Head of Department and College Admins. Never who reported. */
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { type MessageKey, tr } from "@/lib/i18n";
import { QuestionCard, type QuestionVersion } from "@/components/QuestionView";
import { useMe } from "@/components/SessionProvider";
import { Alert, AsyncView, Badge, Button, Card, Dialog, EmptyState, Field, PageHeader, Tabs, Textarea, useAsync, useToast } from "@/components/ui";

type Outcome = "corrected" | "retired" | "nothing_wrong";
type Reported = {
  question_id: number;
  question: QuestionVersion;
  course_code: string | null;
  course_name: string | null;
  reports: number;
  reasons: { reason: string; count: number }[];
  comments: string[];
  last_reported_at: string;
  shared: boolean;
  retired: boolean;
  can_retire: boolean;
  new_version: { version_no: number; status: string } | null;
  outcome: Outcome | null;
  reply: string | null;
  decided_at: string | null;
};
type Listed = { waiting: number; questions: Reported[] };

export default function QuestionReportsPage() {
  const me = useMe();
  const toast = useToast();
  const base = `/institutions/${me.active_institution_id}/question-reports`;
  const [tab, setTab] = useState<"waiting" | "answered">("waiting");
  const state = useAsync<Listed>(() => api<Listed>(`${base}?decided=${tab === "answered"}`), [base, tab]);
  const [open, setOpen] = useState<Reported | null>(null);

  return (
    <>
      <PageHeader title={tr("questionReports.title")} subtitle={tr("questionReports.subtitle")} />
      <div className="stack gap-4" style={{ maxWidth: 860 }}>
        <Tabs
          tabs={[
            { id: "waiting", label: tr("questionReports.waiting") },
            { id: "answered", label: tr("questionReports.answered") },
          ]}
          value={tab}
          onChange={setTab}
        />
        <AsyncView state={state}>
          {(data) =>
            data.questions.length === 0 ? (
              <Card>
                <EmptyState title={tr(tab === "waiting" ? "questionReports.noneWaiting" : "questionReports.noneAnswered")} />
              </Card>
            ) : (
              <ul className="stack gap-6" style={{ margin: 0, padding: 0, listStyle: "none" }}>
                {data.questions.map((r) => (
                  <li key={`${r.question_id}-${r.decided_at}`} className="stack gap-3">
                    <div className="row between wrap gap-2">
                      <span className="strong">{r.course_code ? `${r.course_code} ${r.course_name}` : ""}</span>
                      <div className="row gap-2 wrap">
                        {r.shared && <Badge tone="neutral">{tr("questionReports.shared")}</Badge>}
                        <Badge tone="warning">{tr("questionReports.count", { n: r.reports })}</Badge>
                      </div>
                    </div>
                    <QuestionCard q={r.question} />
                    <Card className="stack gap-3">
                      <div className="stack gap-1">
                        <span className="muted text-sm">{tr("questionReports.reasons")}</span>
                        <div className="row gap-2 wrap">
                          {r.reasons.map((x) => (
                            <Badge key={x.reason} tone="neutral">{`${tr(`questionReport.${x.reason}` as MessageKey)}: ${x.count}`}</Badge>
                          ))}
                        </div>
                      </div>
                      {r.comments.length > 0 && (
                        <div className="stack gap-1">
                          <span className="muted text-sm">{tr("questionReports.comments")}</span>
                          <ul style={{ margin: 0, paddingInlineStart: "var(--s-5)" }}>
                            {r.comments.map((c, i) => <li key={i} className="break-any">{c}</li>)}
                          </ul>
                        </div>
                      )}
                      {r.new_version && (
                        <p className="text-sm" style={{ margin: 0 }}>
                          {tr("questionReports.newVersion", { n: r.new_version.version_no, status: r.new_version.status.replace("_", " ") })}
                        </p>
                      )}
                      {r.outcome ? (
                        <p className="break-any" style={{ margin: 0 }}>
                          <Badge tone="success">{tr(`questionReports.${r.outcome}`)}</Badge> {r.reply}
                        </p>
                      ) : (
                        <div className="row wrap gap-2">
                          <Button size="sm" onClick={() => setOpen(r)}>{tr("questionReports.answer")}</Button>
                          {!r.shared && (
                            <Link className="btn btn-secondary btn-sm" href={`/admin/questions?question=${r.question_id}`}>{tr("questionReports.open")}</Link>
                          )}
                        </div>
                      )}
                    </Card>
                  </li>
                ))}
              </ul>
            )
          }
        </AsyncView>
      </div>
      {open && (
        <AnswerDialog
          reported={open}
          url={`${base}/${open.question_id}`}
          onClose={() => setOpen(null)}
          onDone={() => {
            toast.push(tr("questionReports.sent"), "success");
            setOpen(null);
            state.reload();
          }}
        />
      )}
    </>
  );
}

function AnswerDialog({ reported, url, onClose, onDone }: { reported: Reported; url: string; onClose: () => void; onDone: () => void }) {
  const [outcome, setOutcome] = useState<Outcome | "">("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const choices: { id: Outcome; hint: string; off: boolean }[] = [
    ...(reported.shared ? [] : [{
      id: "corrected" as const,
      hint: tr(reported.new_version ? "questionReports.correctedHint" : "questionReports.correctFirst"),
      off: !reported.new_version,
    }]),
    { id: "retired", hint: tr(reported.can_retire ? "questionReports.retiredHint" : "questionReports.retireAdmin"), off: !reported.can_retire },
    { id: "nothing_wrong", hint: tr("questionReports.nothingHint"), off: false },
  ];

  async function send() {
    setBusy(true);
    setError(null);
    try {
      await api(url, { method: "POST", body: { outcome, reply } });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("questionReports.failed"));
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("questionReports.answer")}
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>{tr("ui.cancel")}</Button>
          <Button loading={busy} disabled={!outcome || reply.trim().length < 3} onClick={() => void send()}>{tr("questionReports.send")}</Button>
        </>
      }
    >
      <div className="stack gap-4">
        <fieldset className="stack gap-3" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="label">{tr("questionReports.outcome")}</legend>
          {choices.map((c) => (
            <label key={c.id} className="row gap-2" style={{ alignItems: "flex-start" }}>
              <input type="radio" name="outcome" disabled={c.off} checked={outcome === c.id} onChange={() => setOutcome(c.id)} style={{ marginTop: 4 }} />
              <span className="stack">
                <span className="strong">{tr(`questionReports.${c.id}`)}</span>
                <span className="muted text-sm">{c.hint}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <Field label={tr("questionReports.reply")} htmlFor="report-reply" hint={tr("questionReports.replyHint")}>
          <Textarea id="report-reply" rows={3} maxLength={500} value={reply} onChange={(e) => setReply(e.target.value)} />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
