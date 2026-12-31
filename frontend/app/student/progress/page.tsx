"use client";

/* US-123: a student's published results over time, and what to study next.
   The list under the chart says the same in words. */
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { Icon } from "@/components/icons";
import { StudentPage, topicName } from "@/components/StudentPage";
import { AsyncView, Badge, Card, CardHeader, EmptyState, Field, Select, useAsync } from "@/components/ui";
import "../study.css";

type Line = {
  exam_id: number;
  attempt_id: number;
  title: string;
  exam_type: string | null;
  date: string | null;
  time_zone: string;
  marks: number;
  out_of: number;
  percent: number;
};
type Area = {
  co_id?: number;
  code?: string;
  description?: string;
  name?: string;
  marks: number;
  out_of: number;
  percent: number | null;
  questions: number;
  level: "weak" | "fair" | "strong" | null;
  practice: number;
};
type Course = {
  course_id: number;
  course_code: string;
  course_name: string;
  exams: Line[];
  practice_tests: Line[];
  practice: { answered: number; right: number };
  outcomes: Area[];
  topics: Area[];
};
type Progress = { courses: Course[]; min_questions: number; weak_below: number; strong_from: number };

const LEVEL = {
  weak: { tone: "danger", text: "progress.weak" },
  fair: { tone: "neutral", text: "progress.fair" },
  strong: { tone: "success", text: "progress.strong" },
} as const;

export default function ProgressPage() {
  const { t } = useT();
  return (
    <StudentPage title={t("study.progress")} subtitle={t("progress.subtitle")}>
      {(institutionId) => <Courses institutionId={institutionId} />}
    </StudentPage>
  );
}

function Courses({ institutionId }: { institutionId: number }) {
  const { t } = useT();
  const state = useAsync<Progress>(() => api(`/student/progress?institution_id=${institutionId}`), [institutionId]);
  const [chosen, setChosen] = useState<number | null>(null);
  return (
    <AsyncView state={state}>
      {(data) => {
        // Without a choice, the first course that has a result.
        const course = data.courses.find((c) => c.course_id === chosen) ?? data.courses.find((c) => c.exams.length > 0) ?? data.courses[0];
        if (!course) {
          return <Card><EmptyState icon={<Icon.Chart size={24} />} title={t("progress.noCourses")} /></Card>;
        }
        return (
          <div className="stack gap-6">
            {data.courses.length > 1 && (
              <Field label={t("progress.course")}>
                <Select value={course.course_id} onChange={(e) => setChosen(Number(e.target.value))} aria-label={t("progress.course")}>
                  {data.courses.map((c) => <option key={c.course_id} value={c.course_id}>{c.course_code} {c.course_name}</option>)}
                </Select>
              </Field>
            )}
            <CourseProgress key={course.course_id} course={course} rules={data} />
          </div>
        );
      }}
    </AsyncView>
  );
}

function CourseProgress({ course, rules }: { course: Course; rules: Progress }) {
  const { t } = useT();
  const detail = course.outcomes.length > 0 || course.topics.length > 0;
  return (
    <>
      <section aria-labelledby="progress-results">
        <Card pad={false}>
          <CardHeader title={<span id="progress-results">{t("progress.results")}</span>} />
          {course.exams.length === 0 ? (
            <EmptyState icon={<Icon.Chart size={24} />} title={t("progress.none")}>{t("progress.noneBody")}</EmptyState>
          ) : (
            <>
              {course.exams.length > 1 && <Chart lines={course.exams} />}
              <Lines lines={course.exams} numbered={course.exams.length > 1} />
            </>
          )}
        </Card>
      </section>
      {course.exams.length > 0 && !detail && <p className="muted text-sm" style={{ margin: 0 }}>{t("progress.noDetail")}</p>}
      {course.topics.length > 0 && <Areas id="topics" title={t("progress.topics")} areas={course.topics} course={course} />}
      {course.outcomes.length > 0 && <Areas id="outcomes" title={t("progress.outcomes")} areas={course.outcomes} course={course} />}
      {detail && (
        <p className="muted text-sm" style={{ margin: 0 }}>
          {t("progress.levels", { weak: rules.weak_below, strong: rules.strong_from, n: rules.min_questions })}
        </p>
      )}
      {(course.practice.answered > 0 || course.practice_tests.length > 0) && (
        <section aria-labelledby="progress-practice">
          <Card pad={false}>
            <CardHeader title={<span id="progress-practice">{t("progress.practice")}</span>} />
            {course.practice.answered > 0 && (
              <p className="card-pad" style={{ margin: 0 }}>{t("progress.practiceLine", course.practice)}</p>
            )}
            {course.practice_tests.length > 0 && <Lines lines={course.practice_tests} />}
          </Card>
        </section>
      )}
    </>
  );
}

function Lines({ lines, numbered = false }: { lines: Line[]; numbered?: boolean }) {
  const { t, lang } = useT();
  return (
    <ol className="dash-list">
      {lines.map((e, i) => (
        <li key={e.exam_id}>
          <Link className="dash-row" href={`/student/results/${e.attempt_id}`}>
            <span className="stack" style={{ minWidth: 0 }}>
              <span className="strong">{numbered ? `${i + 1}. ` : ""}{e.title}</span>
              <span className="muted text-sm">
                {[e.exam_type, e.date && new Date(e.date).toLocaleDateString(lang, { dateStyle: "medium", timeZone: e.time_zone }),
                  t("myMarks.marks", { marks: e.marks, out_of: e.out_of })].filter(Boolean).join(" · ")}
              </span>
            </span>
            <span className="strong tabular" style={{ whiteSpace: "nowrap" }}>{e.percent}%</span>
          </Link>
        </li>
      ))}
    </ol>
  );
}

/** Time runs from left to right in every language. The list below says the same. */
function Chart({ lines }: { lines: Line[] }) {
  const x = (i: number) => 4 + (i * 92) / (lines.length - 1);
  const points = lines.map((e, i) => `${x(i)},${100 - e.percent}`).join(" ");
  const last = lines.length - 1;
  return (
    <div className="progress-chart" dir="ltr" aria-hidden="true" data-testid="progress-chart">
      <svg viewBox="0 0 100 100" preserveAspectRatio="none">
        {[0, 50, 100].map((p) => <line key={p} className="grid-line" x1="0" x2="100" y1={p} y2={p} vectorEffect="non-scaling-stroke" />)}
        <polyline className="line" points={points} vectorEffect="non-scaling-stroke" />
      </svg>
      {[0, 50, 100].map((p) => <span key={p} className="progress-tick" style={{ top: `${100 - p}%` }}>{p}%</span>)}
      {lines.map((e, i) => (
        <span key={e.exam_id}>
          <span className="progress-point" style={{ left: `${x(i)}%`, bottom: `${e.percent}%` }}>
            <span className={`progress-value ${lines.length > 6 && i !== last ? "on-hover" : ""}`}>{e.percent}%</span>
          </span>
          {(lines.length <= 12 || i === 0 || i === last) && <span className="progress-number" style={{ left: `${x(i)}%` }}>{i + 1}</span>}
        </span>
      ))}
    </div>
  );
}

function Areas({ id, title, areas, course }: { id: string; title: string; areas: Area[]; course: Course }) {
  const { t } = useT();
  return (
    <section aria-labelledby={`progress-${id}`}>
      <Card pad={false}>
        <CardHeader title={<span id={`progress-${id}`}>{title}</span>} />
        <ul className="dash-list">
          {areas.map((a) => {
            const name = a.name !== undefined ? topicName(a.name) : `${a.code} ${a.description}`;
            const query = new URLSearchParams({ course: String(course.course_id), ...(a.name !== undefined ? { topic: a.name } : { co: String(a.co_id) }) });
            return (
              <li key={a.co_id ?? a.name} className="card-pad area-row">
                <span className="strong" style={{ overflowWrap: "anywhere" }}>{name}</span>
                <Badge tone={a.level ? LEVEL[a.level].tone : "neutral"}>{t(a.level ? LEVEL[a.level].text : "progress.tooFew")}</Badge>
                {a.level && <span className="area-meter" aria-hidden="true"><span style={{ width: `${a.percent}%` }} /></span>}
                <span className="muted text-sm tabular">
                  {t("myMarks.marks", { marks: a.marks, out_of: a.out_of })}{a.level ? ` · ${a.percent}%` : ""}
                </span>
                {a.practice > 0 && (
                  <Link href={`/student/practice?${query}`} className="btn btn-secondary btn-sm" aria-label={`${t("progress.practiseThis")}: ${name}`}>
                    {t("progress.practiseThis")}
                  </Link>
                )}
              </li>
            );
          })}
        </ul>
      </Card>
    </section>
  );
}
