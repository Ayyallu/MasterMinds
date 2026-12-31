"use client";

/* US-124: how much the course's students practise by themselves. Only numbers;
   the server never says who. */
import { api } from "@/lib/api";
import { MathText } from "@/components/MathText";
import { Alert, AsyncView, Card, CardHeader, Stat, useAsync } from "@/components/ui";
import { tr } from "@/lib/i18n";

type Use = {
  available: number;
  students: number;
  answered: number;
  right: number;
  most_wrong: { question_id: number; text: string; answered: number; wrong: number }[];
};

export function PracticeUse({ institutionId, offeringId }: { institutionId: number; offeringId: number }) {
  const path = `/institutions/${institutionId}/offerings/${offeringId}/practice`;
  const use = useAsync<Use>(() => api(path), [path]);
  return (
    <Card pad={false}>
      <CardHeader title={tr("practiceUse.title")} />
      <div className="card-pad">
        <AsyncView state={use}>
          {(d) => (
            <div className="stack gap-4">
              {d.available === 0 && <Alert tone="info">{tr("practiceUse.noQuestions")}</Alert>}
              {d.answered === 0 ? (
                d.available > 0 && <p className="muted text-sm" style={{ margin: 0 }}>{tr("practiceUse.none")}</p>
              ) : (
                <>
                  <div className="grid grid-stats">
                    <Stat label={tr("practiceUse.available")} value={d.available} />
                    <Stat label={tr("practiceUse.students")} value={d.students} />
                    <Stat label={tr("practiceUse.answered")} value={d.answered} />
                    <Stat label={tr("practiceUse.right")} value={`${Math.round((d.right * 100) / d.answered)}%`} />
                  </div>
                  {d.most_wrong.length > 0 && (
                    <section className="stack gap-2" aria-label={tr("practiceUse.mostWrong")}>
                      <h3 className="section-title" style={{ margin: 0 }}>{tr("practiceUse.mostWrong")}</h3>
                      <ol className="dash-list" style={{ margin: 0 }}>
                        {d.most_wrong.map((q) => (
                          <li key={q.question_id} className="dash-row">
                            <span style={{ minWidth: 0, overflowWrap: "anywhere" }}><MathText text={q.text} /></span>
                            <span className="muted text-sm tabular" style={{ whiteSpace: "nowrap" }}>
                              {tr("practiceUse.wrongOf", { wrong: q.wrong, answered: q.answered })}
                            </span>
                          </li>
                        ))}
                      </ol>
                    </section>
                  )}
                  <p className="muted text-sm" style={{ margin: 0 }}>{tr("practiceUse.note")}</p>
                </>
              )}
            </div>
          )}
        </AsyncView>
      </div>
    </Card>
  );
}
