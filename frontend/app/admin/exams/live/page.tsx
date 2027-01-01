"use client";

/* US-112: who is writing a live exam. Refreshed every 15 seconds. Shows how
   many questions are answered, never which answers. */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Alert, Badge, Button, Card, LoadingState, PageHeader, Table } from "@/components/ui";
import { tr, useT } from "@/lib/i18n";

type State = "offline" | "writing" | "not_started" | "submitted";
type Row = {
  student_user_id: number;
  name: string | null;
  register_number: string | null;
  state: State;
  answered: number;
  seconds_left: number | null;
  last_heard_at: string | null;
  last_saved_at: string | null;
  submitted_at: string | null;
  extra_minutes?: number;
  left_exam?: number;
};
type Live = {
  title: string;
  status: string;
  end_at: string | null;
  at: string;
  total_questions: number;
  admin: boolean;
  counts: Record<State, number>;
  rows: Row[];
};

const EVERY_MS = 15_000;
const STATES: State[] = ["offline", "writing", "not_started", "submitted"];
const TONE = { offline: "danger", writing: "success", not_started: "neutral", submitted: "accent" } as const;

function stateLabel(s: State): string {
  if (s === "offline") return tr("live.offline");
  if (s === "writing") return tr("live.writing");
  return s === "not_started" ? tr("live.notStarted") : tr("live.submitted");
}

export default function LiveExamPage() {
  const me = useMe();
  const { lang } = useT();
  const institutionId = me.active_institution_id;
  const [examId, setExamId] = useState<string | null>(null);
  const [live, setLive] = useState<Live | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [only, setOnly] = useState<State | null>(null);

  useEffect(() => {
    const raw = new URLSearchParams(window.location.search).get("exam");
    setExamId(raw && /^\d+$/.test(raw) ? raw : "");
  }, []);

  const load = useCallback(async () => {
    if (!examId || !institutionId) return;
    try {
      setLive(await api<Live>(`/institutions/${institutionId}/exams/${examId}/live`));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("live.failed"));
    }
  }, [examId, institutionId]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    const run = async () => {
      if (document.visibilityState === "visible") await load();
      if (!stopped) timer = setTimeout(run, EVERY_MS);
    };
    void run();
    const onVisible = () => {
      if (document.visibilityState === "visible") void load();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [load]);

  const time = (iso: string) => new Date(iso).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });

  if (examId === "") return <Alert tone="info">{tr("live.noExam")}</Alert>;
  if (!live) return error ? <Alert tone="error">{error}</Alert> : <LoadingState />;

  const rows = only ? live.rows.filter((r) => r.state === only) : live.rows;
  const columns = [
    tr("live.roll"),
    tr("live.name"),
    tr("live.answered"),
    tr("live.timeLeft"),
    ...(live.admin ? [tr("live.leftExam")] : []),
    // The last column stays in view when the table scrolls on a phone.
    tr("live.state"),
  ];

  function detail(r: Row): string | null {
    if (r.state === "offline" && r.last_heard_at) return tr("live.offlineSince", { time: time(r.last_heard_at) });
    if (r.state === "writing" && r.last_heard_at) return tr("live.lastHeard", { time: time(r.last_heard_at) });
    // An app from before US-112 reports nothing but its answers.
    if (r.state === "writing" && r.last_saved_at) return tr("live.lastSaved", { time: time(r.last_saved_at) });
    if (r.state === "submitted" && r.submitted_at) return tr("live.at", { time: time(r.submitted_at) });
    return null;
  }

  return (
    <>
      <PageHeader
        title={tr("live.title")}
        subtitle={live.title}
        actions={
          <Link href={`/admin/exams/${examId}`} className="btn btn-secondary">
            {tr("live.back")}
          </Link>
        }
      />
      <div className="stack gap-4">
        {error && <Alert tone="warning">{tr("live.stale", { time: time(live.at) })}</Alert>}
        {live.status !== "live" && <Alert tone="info">{tr("live.notLive")}</Alert>}
        <div className="live-tiles" role="group" aria-label={tr("live.filter")}>
          {STATES.map((s) => (
            <button key={s} type="button" className="stat live-tile" aria-pressed={only === s} onClick={() => setOnly(only === s ? null : s)}>
              <span className="stat-label">
                <Badge tone={TONE[s]} dot>
                  {stateLabel(s)}
                </Badge>
              </span>
              <span className="stat-value">{live.counts[s]}</span>
            </button>
          ))}
        </div>
        <div className="row between gap-3 wrap">
          <span className="muted text-sm">{tr("live.updated", { time: new Date(live.at).toLocaleTimeString(lang) })}</span>
          {only && (
            <Button size="sm" variant="ghost" onClick={() => setOnly(null)}>
              {tr("live.showAll", { n: live.rows.length })}
            </Button>
          )}
        </div>
        <Card pad={false}>
          {rows.length === 0 ? (
            <p className="card-pad muted" style={{ margin: 0 }}>{tr("live.nobody")}</p>
          ) : (
            <Table columns={columns}>
              {rows.map((r) => (
                <tr key={r.student_user_id}>
                  <td className="mono">{r.register_number ?? "-"}</td>
                  <td>{r.name ?? "-"}</td>
                  <td className="mono">{r.state === "not_started" ? "-" : `${r.answered}/${live.total_questions}`}</td>
                  <td>
                    {r.seconds_left === null ? "-" : tr("common.minutes", { n: Math.ceil(r.seconds_left / 60) })}
                    {!!r.extra_minutes && <span className="muted text-sm"> {tr("live.extra", { n: r.extra_minutes })}</span>}
                  </td>
                  {live.admin && <td className="mono">{r.left_exam ? r.left_exam : "-"}</td>}
                  <td>
                    <div className="stack gap-1">
                      <span>
                        <Badge tone={TONE[r.state]} dot>
                          {stateLabel(r.state)}
                        </Badge>
                      </span>
                      {detail(r) && <span className="muted text-sm">{detail(r)}</span>}
                    </div>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
        <p className="muted text-sm" style={{ margin: 0 }}>{tr("live.note")}</p>
      </div>
    </>
  );
}
