"use client";

/* US-124 and US-125: start a practice, go on with one, or try mistakes again. */
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, examLock } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { Icon } from "@/components/icons";
import { MathText } from "@/components/MathText";
import { StudentPage, topicName } from "@/components/StudentPage";
import { Alert, AsyncView, Badge, Button, Card, CardHeader, EmptyState, Field, Select, useAsync } from "@/components/ui";

type Course = {
  id: number;
  code: string;
  name: string;
  available: number;
  topics: { name: string; count: number }[];
  outcomes: { id: number; code: string; description: string; count: number }[];
  mistakes: number;
  locked: boolean;
  locked_until: string | null;
};
type Session = {
  id: number;
  course_id: number;
  course_code: string;
  mistakes: boolean;
  topic: string | null;
  co_code: string | null;
  created_at: string;
  finished: boolean;
  total: number;
  answered: number;
  right: number;
};
type Overview = { courses: Course[]; sessions: Session[]; left_today: number };
type Mistake = { question_id: number; text: string; added_at: string; right_once: boolean };

const COUNTS = [5, 10, 15, 20];

export default function PracticePage() {
  const { t } = useT();
  return (
    <StudentPage title={t("practice.title")} subtitle={t("practice.subtitle")}>
      {(institutionId) => <Practice institutionId={institutionId} />}
    </StudentPage>
  );
}

function Practice({ institutionId }: { institutionId: number }) {
  const { t } = useT();
  const state = useAsync<Overview>(() => api(`/student/practice?institution_id=${institutionId}`), [institutionId]);
  return (
    <AsyncView state={state}>
      {(data) =>
        data.courses.every((c) => c.available === 0) && data.sessions.length === 0 ? (
          <Card>
            <EmptyState icon={<Icon.Pencil size={24} />} title={t("practice.none")}>{t("practice.noneBody")}</EmptyState>
          </Card>
        ) : (
          <Choices institutionId={institutionId} data={data} reload={state.reload} />
        )
      }
    </AsyncView>
  );
}

function Choices({ institutionId, data, reload }: { institutionId: number; data: Overview; reload: () => void }) {
  const { t, lang } = useT();
  const router = useRouter();
  const [asked] = useState(() => new URLSearchParams(window.location.search)); // from My progress
  const [courseId, setCourseId] = useState(() => {
    const wanted = data.courses.find((c) => c.id === Number(asked.get("course")));
    return (wanted ?? data.courses.find((c) => c.available > 0 && !c.locked) ?? data.courses[0])?.id ?? 0;
  });
  const [area, setArea] = useState(() => (asked.get("topic") ? `t:${asked.get("topic")}` : asked.get("co") ? `o:${asked.get("co")}` : ""));
  const [count, setCount] = useState(10);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Kept until the server has answered, so that pressing Start again after a
  // lost connection never makes a second practice.
  const request = useRef<{ key: string; id: string } | null>(null);

  const course = data.courses.find((c) => c.id === courseId);
  const topic = course?.topics.find((x) => `t:${x.name}` === area);
  const outcome = course?.outcomes.find((x) => `o:${x.id}` === area);
  const fits = topic?.count ?? outcome?.count ?? course?.available ?? 0;

  async function start(mistakes: boolean) {
    if (!course) return;
    const choice = { course_id: course.id, count: mistakes ? 20 : count, mistakes, topic: mistakes ? null : topic?.name ?? null, co_id: mistakes ? null : outcome?.id ?? null };
    const key = JSON.stringify(choice);
    if (request.current?.key !== key) request.current = { key, id: crypto.randomUUID() };
    setBusy(true);
    setError(null);
    try {
      const made = await api<{ id: number }>("/student/practice/sessions", {
        method: "POST",
        body: { institution_id: institutionId, client_id: request.current.id, ...choice },
      });
      router.push(`/student/practice/${made.id}`);
    } catch (err) {
      setBusy(false);
      if (examLock(err)) reload();
      else setError(err instanceof Error ? err.message : t("practice.loadFailed"));
    }
  }

  const when = (iso: string) => new Date(iso).toLocaleString(lang, { dateStyle: "medium", timeStyle: "short" });
  const locked = (c: { locked_until: string | null }) =>
    c.locked_until ? t("practice.lockedUntil", { when: when(c.locked_until) }) : t("practice.locked");
  const unfinished = data.sessions.some((s) => s.course_id === courseId && !s.finished);

  return (
    <div className="stack gap-6">
      <section aria-labelledby="practice-new">
        <Card pad={false}>
          <CardHeader
            title={<span id="practice-new">{t("practice.new")}</span>}
            action={<span className="muted text-sm">{t("practice.leftToday", { n: data.left_today })}</span>}
          />
          <form
            className="card-pad stack gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              void start(false);
            }}
          >
            {error && <Alert tone="error">{error}</Alert>}
            <Field label={t("progress.course")}>
              <Select value={courseId} aria-label={t("progress.course")} onChange={(e) => { setCourseId(Number(e.target.value)); setArea(""); }}>
                {data.courses.map((c) => <option key={c.id} value={c.id}>{c.code} {c.name}</option>)}
              </Select>
            </Field>
            {course?.locked ? (
              <Alert tone="info">{locked(course)}</Alert>
            ) : course && course.available === 0 ? (
              <Alert tone="info">{t("practice.noneHere")}</Alert>
            ) : course ? (
              <>
                {(course.topics.length > 0 || course.outcomes.length > 0) && (
                  <Field label={t("practice.about")}>
                    <Select value={topic || outcome ? area : ""} onChange={(e) => setArea(e.target.value)} aria-label={t("practice.about")}>
                      <option value="">{t("practice.allTopics")} ({course.available})</option>
                      {course.topics.length > 0 && (
                        <optgroup label={t("progress.topics")}>
                          {course.topics.map((x) => <option key={x.name} value={`t:${x.name}`}>{topicName(x.name)} ({x.count})</option>)}
                        </optgroup>
                      )}
                      {course.outcomes.length > 0 && (
                        <optgroup label={t("progress.outcomes")}>
                          {course.outcomes.map((x) => <option key={x.id} value={`o:${x.id}`}>{x.code} {x.description} ({x.count})</option>)}
                        </optgroup>
                      )}
                    </Select>
                  </Field>
                )}
                <Field label={t("practice.count")}>
                  <Select value={count} onChange={(e) => setCount(Number(e.target.value))} aria-label={t("practice.count")}>
                    {COUNTS.map((n) => <option key={n} value={n}>{n}</option>)}
                  </Select>
                </Field>
                {fits < count && <p className="muted text-sm" style={{ margin: 0 }} aria-live="polite">{t("practice.fewer", { n: fits })}</p>}
                {unfinished && <p className="muted text-sm" style={{ margin: 0 }}>{t("practice.endsOld")}</p>}
                <div><Button type="submit" loading={busy} disabled={data.left_today === 0}>{t("practice.start")}</Button></div>
              </>
            ) : null}
          </form>
        </Card>
      </section>

      {course && !course.locked && (
        <Mistakes key={course.id} institutionId={institutionId} course={course} busy={busy || data.left_today === 0} onStart={() => void start(true)} />
      )}

      {data.sessions.length > 0 && (
        <section aria-labelledby="practice-latest">
          <Card pad={false}>
            <CardHeader title={<span id="practice-latest">{t("practice.latest")}</span>} />
            <ul className="dash-list">
              {data.sessions.map((s) => {
                const closed = data.courses.find((c) => c.id === s.course_id)?.locked;
                const about = s.mistakes ? t("practice.mistakes") : s.topic ? topicName(s.topic) : s.co_code ?? t("practice.allTopics");
                return (
                  <li key={s.id} className="dash-row">
                    <span className="stack" style={{ minWidth: 0 }}>
                      <span className="strong">{s.course_code} · {about}</span>
                      <span className="muted text-sm">
                        {when(s.created_at)} · {s.finished
                          ? t("practice.rightOf", { right: s.right, total: s.total })
                          : t("practice.sofar", { answered: s.answered, total: s.total })}
                      </span>
                    </span>
                    {closed ? (
                      <Badge tone="neutral">{t("chat.lockedShort")}</Badge>
                    ) : (
                      <Link href={`/student/practice/${s.id}`} className={`btn btn-sm ${s.finished ? "btn-secondary" : "btn-primary"}`} style={{ whiteSpace: "nowrap" }}>
                        {t(s.finished ? "practice.look" : "practice.goOn")}
                      </Link>
                    )}
                  </li>
                );
              })}
            </ul>
          </Card>
        </section>
      )}
    </div>
  );
}

function Mistakes({ institutionId, course, busy, onStart }: { institutionId: number; course: Course; busy: boolean; onStart: () => void }) {
  const { t } = useT();
  const [open, setOpen] = useState(false);
  return (
    <section aria-labelledby="practice-mistakes">
      <Card pad={false}>
        <CardHeader title={<span id="practice-mistakes">{t("practice.mistakes")}</span>} />
        <div className="card-pad stack gap-3">
          <p className="muted text-sm" style={{ margin: 0 }}>
            {course.mistakes ? t("practice.mistakesCount", { n: course.mistakes }) : t("practice.mistakesNone")}
          </p>
          {course.mistakes > 0 && (
            <div className="row gap-2 wrap">
              <Button onClick={onStart} disabled={busy}>{t("practice.mistakesStart")}</Button>
              {!open && <Button variant="secondary" onClick={() => setOpen(true)}>{t("practice.mistakesShow")}</Button>}
            </div>
          )}
        </div>
        {open && <MistakeList institutionId={institutionId} courseId={course.id} />}
      </Card>
    </section>
  );
}

function MistakeList({ institutionId, courseId }: { institutionId: number; courseId: number }) {
  const { t } = useT();
  const path = `/student/practice/mistakes?institution_id=${institutionId}&course_id=${courseId}`;
  const list = useAsync<{ questions: Mistake[] }>(() => api(path), [path]);
  const shown = useRef<HTMLDivElement>(null);
  useEffect(() => shown.current?.focus(), []);
  return (
    <div ref={shown} tabIndex={-1}>
      <AsyncView state={list}>
        {(d) => (
          <ol className="dash-list">
            {d.questions.map((q) => (
              <li key={q.question_id} className="dash-row">
                <span style={{ minWidth: 0, overflowWrap: "anywhere" }}><MathText text={q.text} /></span>
                {q.right_once && <Badge tone="success">{t("practice.rightOnce")}</Badge>}
              </li>
            ))}
          </ol>
        )}
      </AsyncView>
    </div>
  );
}
