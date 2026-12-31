"use client";

/* Gap #4: item analysis (facility, discrimination, option choices) and
   attainment per Course Outcome / Bloom's level for a held exam. Staff only:
   the option table marks the correct answer. */
import { useEffect, useState } from "react";
import { API_BASE_URL, api, getToken } from "@/lib/api";
import { Alert, Badge, Button, Card, CardHeader, Field, Input, Spinner, Table, useToast } from "./ui";
import { Icon } from "./icons";
import { MathText } from "./MathText";
import { tr, type MessageKey } from "@/lib/i18n";

type Option = { option_id: number; text: string; is_correct: boolean; chosen: number; percent: number };
type Item = {
  no: number; version_id: number; type: string; text: string; marks: number;
  co_code: string | null; bloom_level: string | null; students: number; answered: number;
  correct: number; omitted: number; facility: number | null; discrimination: number | null;
  flags: string[]; options: Option[];
};
type Attainment = {
  questions: number; marks: number; students: number; average_percent: number | null;
  students_at_target: number; attainment_percent: number | null;
};
type CoRow = Attainment & { co_id: number | null; code: string | null; description: string };
type BloomRow = Attainment & { level: string | null; label: string };
type TopicRow = Attainment & { topic: string | null };
export type Analysis = {
  exam_id: number; students: number; target_percent: number; average_percent: number | null;
  discrimination_available: boolean; min_students_for_discrimination: number;
  items: Item[]; by_co: CoRow[]; by_bloom: BloomRow[];
  /** US-10: weakest first; an older API does not send it. */
  by_topic?: TopicRow[];
};

export const ANALYSABLE = ["closed", "results_pending", "published", "archived"];

const FLAG_TONE: Record<string, "warning" | "danger" | "info"> = {
  too_hard: "warning", too_easy: "info", low_discrimination: "warning",
  negative_discrimination: "danger", unused_distractor: "info",
};

function pct(v: number | null) {
  return v === null ? "-" : `${v}%`;
}

function AttainmentTable({ first, rows }: { first: string; rows: Array<CoRow | BloomRow | TopicRow> }) {
  return (
    <Table columns={[first, tr("itemAnalysis.questions"), tr("itemAnalysis.average"), tr("itemAnalysis.reachedTarget"), tr("itemAnalysis.attainment")]}>
      {rows.map((r, i) => {
        const name = "topic" in r ? r.topic : "code" in r ? r.code : r.level ? r.label : null;
        return (
          <tr key={i}>
            <td title={"description" in r ? r.description : undefined}>
              {name ?? <span className="muted">{tr("itemAnalysis.notTagged")}</span>}
            </td>
            <td>{r.questions}</td>
            <td>{pct(r.average_percent)}</td>
            <td>{r.students ? `${r.students_at_target} / ${r.students}` : "-"}</td>
            <td className="strong">{pct(r.attainment_percent)}</td>
          </tr>
        );
      })}
    </Table>
  );
}

export function ItemAnalysis({ base, title }: { base: string; title: string }) {
  const toast = useToast();
  const [target, setTarget] = useState("60");
  const [data, setData] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState<number | null>(null);

  async function load(t = target) {
    const n = Number(t);
    if (!Number.isInteger(n) || n < 1 || n > 100) {
      setError(tr("itemAnalysis.targetRange"));
      return;
    }
    setLoading(true);
    setError(null);
    try {
      setData(await api<Analysis>(`${base}/analysis?target=${n}`));
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("itemAnalysis.loadFailed"));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setData(null);
    void load("60");
    setTarget("60");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [base]);

  async function downloadCsv() {
    try {
      const resp = await fetch(`${API_BASE_URL}${base}/analysis.csv?target=${Number(target)}`, {
        headers: { Authorization: `Bearer ${getToken() ?? ""}` },
      });
      if (!resp.ok) throw new Error(tr("adminResults.exportFailed", { status: resp.status }));
      const url = URL.createObjectURL(await resp.blob());
      const a = document.createElement("a");
      a.href = url;
      const slug = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      a.download = `${slug || "exam"}-item-analysis.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminResults.exportFailed2"), "error");
    }
  }

  return (
    <Card pad={false} style={{ marginTop: "var(--s-6)" }} data-testid="item-analysis">
      <CardHeader
        title={tr("itemAnalysis.title")}
        action={loading ? <Spinner /> : data && (
          <Button type="button" variant="secondary" icon={<Icon.Upload size={16} />} onClick={downloadCsv}>
            {tr("adminResults.exportCsv")}
          </Button>
        )}
      />
      <div className="card-pad stack gap-4">
        <form
          className="row gap-3 items-end wrap"
          onSubmit={(e) => {
            e.preventDefault();
            void load();
          }}
        >
          <Field label={tr("itemAnalysis.targetLabel")} htmlFor="ia-target">
            <Input id="ia-target" type="number" inputMode="numeric" value={target}
              onChange={(e) => setTarget(e.target.value)} style={{ width: 100 }} />
          </Field>
          <Button type="submit" variant="secondary" disabled={loading}>{tr("itemAnalysis.apply")}</Button>
        </form>
        {error && <Alert tone="error">{error}</Alert>}
        {data && data.students === 0 && <p className="muted" style={{ margin: 0 }}>{tr("itemAnalysis.noScores")}</p>}
        {data && data.students > 0 && (
          <>
            <p className="muted text-sm" style={{ margin: 0 }}>
              {tr("itemAnalysis.summary", { students: data.students, average: pct(data.average_percent) })}{" "}
              {data.discrimination_available
                ? tr("itemAnalysis.explain")
                : tr("itemAnalysis.tooFew", { n: data.min_students_for_discrimination })}
            </p>
            <div className="grid gap-4" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 300px), 1fr))" }}>
              <div className="stack gap-2">
                <h3 style={{ margin: 0, fontSize: "0.95rem" }}>{tr("itemAnalysis.byCo", { target: data.target_percent })}</h3>
                <AttainmentTable first={tr("itemAnalysis.outcome")} rows={data.by_co} />
              </div>
              <div className="stack gap-2">
                <h3 style={{ margin: 0, fontSize: "0.95rem" }}>{tr("itemAnalysis.byBloom")}</h3>
                <AttainmentTable first={tr("itemAnalysis.level")} rows={data.by_bloom} />
              </div>
              {(data.by_topic ?? []).some((r) => r.topic) && (
                <div className="stack gap-2">
                  <h3 style={{ margin: 0, fontSize: "0.95rem" }}>{tr("itemAnalysis.byTopic")}</h3>
                  <AttainmentTable first={tr("itemAnalysis.topic")} rows={data.by_topic!} />
                </div>
              )}
            </div>
            <h3 style={{ margin: 0, fontSize: "0.95rem" }}>{tr("itemAnalysis.questionsHeading")}</h3>
            <Table columns={["#", tr("itemAnalysis.question"), tr("itemAnalysis.tags"), tr("itemAnalysis.correct"),
              tr("itemAnalysis.facility"), tr("itemAnalysis.discrimination"), tr("itemAnalysis.notes")]}>
              {data.items.map((it) => (
                <tr key={it.version_id}>
                  <td>{it.no}</td>
                  <td style={{ maxWidth: 360 }}>
                    <div className="stack gap-2">
                      <span><MathText text={it.text.length > 160 ? `${it.text.slice(0, 160)}...` : it.text} /></span>
                      {it.options.length > 0 && (
                        <Button type="button" variant="ghost" size="sm" aria-expanded={open === it.version_id}
                          onClick={() => setOpen(open === it.version_id ? null : it.version_id)}>
                          {open === it.version_id ? tr("itemAnalysis.hideOptions") : tr("itemAnalysis.showOptions")}
                        </Button>
                      )}
                      {open === it.version_id && (
                        <ul className="text-sm" style={{ margin: 0, paddingInlineStart: "1.2em" }}>
                          {it.options.map((o) => (
                            <li key={o.option_id}>
                              <MathText text={o.text} />{" "}
                              {o.is_correct && <Badge tone="success">{tr("itemAnalysis.key")}</Badge>}{" "}
                              <span className="muted">{tr("itemAnalysis.chosen", { n: o.chosen, p: o.percent })}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </td>
                  <td className="text-sm">{[it.co_code, it.bloom_level].filter(Boolean).join(" · ") || "-"}</td>
                  <td>{it.correct} / {it.students}{it.omitted ? <div className="muted text-sm">{tr("itemAnalysis.omitted", { n: it.omitted })}</div> : null}</td>
                  <td>{it.facility ?? "-"}</td>
                  <td>{it.discrimination ?? "-"}</td>
                  <td>
                    <div className="row gap-1 wrap">
                      {it.flags.map((f) => <Badge key={f} tone={FLAG_TONE[f] ?? "neutral"}>{tr(`itemAnalysis.flag.${f}` as MessageKey)}</Badge>)}
                    </div>
                  </td>
                </tr>
              ))}
            </Table>
          </>
        )}
      </div>
    </Card>
  );
}
