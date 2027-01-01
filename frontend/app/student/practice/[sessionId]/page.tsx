"use client";

/* US-124: one question at a time. The server gives the answer only after the
   student's own answer is final, and closes the page while they have an exam. */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, examLock } from "@/lib/api";
import { tr, useT } from "@/lib/i18n";
import { AnsweredQuestion, type AnsweredQuestionData } from "@/components/AnsweredQuestion";
import { MathText } from "@/components/MathText";
import { QuestionImage, type QuestionImageRef } from "@/components/QuestionImage";
import { StudentPage, topicName } from "@/components/StudentPage";
import { Alert, Button, Card, LoadingState } from "@/components/ui";
import "../../exam.css";

type Question = {
  item_id: number;
  number: number;
  type: string;
  text: string;
  image?: QuestionImageRef;
  options: { id: number; text: string; image?: QuestionImageRef }[];
};
type Checked = AnsweredQuestionData & { item_id: number; number: number };
type State = { total: number; answered: number; right: number; finished: boolean; question: Question | null };
type Session = State & {
  id: number;
  course_id: number;
  course_code: string;
  course_name: string;
  mistakes: boolean;
  topic: string | null;
  co_code: string | null;
  questions: Checked[];
};

const CHECK_EVERY_MS = 60_000;

export default function PracticeSessionPage() {
  const { t } = useT();
  const { sessionId } = useParams<{ sessionId: string }>();
  return (
    <StudentPage title={t("practice.title")} back="/student/practice" backLabel={t("practice.title")}>
      {() => <Session key={sessionId} path={`/student/practice/sessions/${sessionId}`} />}
    </StudentPage>
  );
}

function Session({ path }: { path: string }) {
  const { t, lang } = useT();
  const [session, setSession] = useState<Session | null>(null);
  const [checked, setChecked] = useState<Checked | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lock, setLock] = useState<{ until: string | null } | null>(null);
  const top = useRef<HTMLDivElement>(null);

  // An exam takes the question and its answer off the screen.
  const fail = useCallback((err: unknown) => {
    const closed = examLock(err);
    if (closed) {
      setSession(null);
      setChecked(null);
    }
    setLock(closed);
    setError(closed ? null : err instanceof Error ? err.message : tr("practice.loadFailed"));
  }, []);

  const load = useCallback(async () => {
    try {
      const data = await api<Session>(path);
      setSession(data);
      setChecked(null);
      setLock(null);
      setError(null);
    } catch (err) {
      fail(err);
    }
  }, [path, fail]);

  useEffect(() => {
    void load();
  }, [load]);

  // An exam can start while this page is open.
  useEffect(() => {
    const look = () => {
      if (document.visibilityState !== "visible") return;
      api(path).then(() => lock && load(), (err) => examLock(err) && fail(err));
    };
    const timer = window.setInterval(look, CHECK_EVERY_MS);
    document.addEventListener("visibilitychange", look);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [path, lock, load, fail]);

  if (lock) {
    const when = lock.until && new Date(lock.until).toLocaleString(lang, { dateStyle: "medium", timeStyle: "short" });
    return <Alert tone="info">{when ? t("practice.lockedUntil", { when }) : t("practice.locked")}</Alert>;
  }
  if (!session) {
    return error ? (
      <div className="stack gap-3">
        <Alert tone="error">{error}</Alert>
        <div><Button variant="secondary" onClick={() => void load()}>{t("ui.tryAgain")}</Button></div>
      </div>
    ) : (
      <LoadingState label={t("common.loading")} />
    );
  }

  const q = session.question;
  const numerical = q?.type === "numerical";
  const ready = numerical ? value.trim() !== "" : selected.length > 0;

  async function check() {
    if (!q || !ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      const { checked: done, ...state } = await api<State & { checked: Checked }>(`${path}/answers`, {
        method: "POST",
        body: { item_id: q.item_id, ...(numerical ? { numerical_value: value.trim() } : { selected_option_ids: selected }) },
      });
      setSession((s) => s && { ...s, ...state });
      setChecked(done);
      setSelected([]);
      setValue("");
      top.current?.focus();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  }

  function next() {
    setChecked(null);
    if (session?.finished) void load();
    window.scrollTo({ top: 0 });
    top.current?.focus();
  }

  const about = session.mistakes ? t("practice.mistakes") : session.topic ? topicName(session.topic) : session.co_code ?? t("practice.allTopics");
  const heading = `${session.course_code} ${session.course_name} · ${about}`;

  if (!checked && session.finished) {
    if (session.total === 0) return <Alert tone="info">{t("practice.gone")}</Alert>;
    const wrong = session.questions.filter((x) => !x.correct);
    const right = session.questions.filter((x) => x.correct);
    return (
      <div className="stack gap-6">
        <Card className="stack gap-2">
          <span className="muted text-sm">{heading}</span>
          <h2 style={{ margin: 0 }}>{t("practice.done")}</h2>
          <p style={{ margin: 0, fontSize: "var(--text-xl)", fontWeight: 600 }}>{t("practice.rightOf", { right: session.right, total: session.total })}</p>
          {wrong.length === 0 && <p style={{ margin: 0 }}>{t("practice.allRight")}</p>}
          <div className="row gap-2 wrap">
            <Link href={`/student/practice?course=${session.course_id}`} className="btn btn-primary">{t("practice.new")}</Link>
            <Link href="/student/progress" className="btn btn-secondary">{t("study.progress")}</Link>
          </div>
        </Card>
        {([["practice.wrongOnes", wrong], ["practice.rightOnes", right]] as const).map(([title, list]) => list.length > 0 && (
          <section key={title} className="stack gap-4" aria-label={t(title)}>
            <h2 className="card-title" style={{ margin: 0 }}>{t(title)}</h2>
            {list.map((x) => <AnsweredQuestion key={x.item_id} question={x} number={x.number} withKey showMarks={false} source={{ practice_id: session.id }} />)}
          </section>
        ))}
      </div>
    );
  }

  return (
    <div className="stack gap-4" ref={top} tabIndex={-1} style={{ outline: "none" }}>
      <div className="row between wrap gap-2">
        <span className="muted text-sm">{heading}</span>
        <span className="text-sm tabular">{t("practice.question", { n: checked?.number ?? q?.number ?? session.total, total: session.total })}</span>
      </div>
      {error && <Alert tone="error">{error}</Alert>}
      {checked ? (
        <>
          <div aria-live="polite">
            <Alert tone={checked.correct ? "success" : "error"}>{t(checked.correct ? "practice.isRight" : "practice.isWrong")}</Alert>
          </div>
          <AnsweredQuestion key={checked.item_id} question={checked} number={checked.number} withKey showMarks={false} source={{ practice_id: session.id }} />
          <div><Button onClick={next}>{t(session.finished ? "practice.finish" : "practice.next")}</Button></div>
        </>
      ) : q ? (
        <form
          className="stack gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            void check();
          }}
        >
          <Card className="stack gap-4">
            <p id="practice-text" style={{ whiteSpace: "pre-wrap", lineHeight: 1.65, fontSize: "var(--text-md)", margin: 0, overflowWrap: "anywhere" }}>
              <MathText text={q.text} />
            </p>
            <QuestionImage image={q.image} />
            {numerical ? (
              <div className="field" style={{ maxWidth: 320 }}>
                <label className="label" htmlFor="practice-number">{t("exam.numericalLabel")}</label>
                <input id="practice-number" className="input" inputMode="decimal" maxLength={40} value={value} onChange={(e) => setValue(e.target.value)} />
              </div>
            ) : (
              <div className="stack gap-2" role={q.type === "multi_mcq" ? "group" : "radiogroup"} aria-labelledby="practice-text">
                {q.options.map((o) => {
                  const on = selected.includes(o.id);
                  const multi = q.type === "multi_mcq";
                  return (
                    <label key={o.id} className={`exam-option ${on ? "selected" : ""}`}>
                      <input
                        type={multi ? "checkbox" : "radio"}
                        name={`item-${q.item_id}`}
                        checked={on}
                        onChange={() => setSelected(!multi ? [o.id] : on ? selected.filter((x) => x !== o.id) : [...selected, o.id])}
                      />
                      <span className="stack gap-2">
                        <MathText text={o.text} />
                        <QuestionImage image={o.image} maxHeight={240} />
                      </span>
                    </label>
                  );
                })}
              </div>
            )}
          </Card>
          <div className="row gap-3 wrap" style={{ alignItems: "center" }}>
            <Button type="submit" loading={busy} disabled={!ready}>{t("practice.check")}</Button>
            <span className="muted text-sm">{t("practice.final")}</span>
          </div>
        </form>
      ) : null}
    </div>
  );
}
