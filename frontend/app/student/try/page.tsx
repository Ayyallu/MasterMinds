"use client";

/* US-127: the real exam screen with five easy questions. No attempt, no saved
   answer and no tab-leaving event: only who is signed in is asked. */
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, getToken } from "@/lib/api";
import { DEMO_SECONDS, demoQuestions, rememberDemo } from "@/lib/demo";
import { redirectToLogin } from "@/lib/loginRedirect";
import { tr, useT } from "@/lib/i18n";
import { type Answer, ExamScreen, isValidNumber } from "@/components/ExamScreen";
import { Icon } from "@/components/icons";
import { Button, Card, LoadingState } from "@/components/ui";

export default function TryExamPage() {
  const { t } = useT();
  const [userId, setUserId] = useState<number | null>(null);
  const [round, setRound] = useState(0);
  const [ended, setEnded] = useState<"submitted" | "time" | null>(null);

  useEffect(() => {
    if (!getToken()) return redirectToLogin();
    api<{ id: number }>("/auth/me").then((me) => setUserId(me.id)).catch(() => setUserId(0));
  }, []);

  const finish = useCallback(
    (how: "submitted" | "time") => {
      if (userId) rememberDemo(userId);
      setEnded(how);
    },
    [userId],
  );

  if (userId === null) {
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
        <LoadingState label={t("exam.loading")} />
      </div>
    );
  }
  if (!ended) return <Demo key={round} onEnd={finish} />;
  return (
    <main style={{ maxWidth: 560, margin: "8vh auto", padding: "0 var(--s-4)" }}>
      <Card className="stack gap-4">
        <span className="state-icon" style={{ margin: "0 auto", background: "var(--success-50)", color: "var(--success-500)", width: 56, height: 56 }}>
          <Icon.CheckCircle size={28} />
        </span>
        <h1 style={{ textAlign: "center" }}>{t("demo.done")}</h1>
        <p className="muted" style={{ textAlign: "center", margin: 0 }}>{t(ended === "time" ? "demo.doneTime" : "demo.doneBody")}</p>
        <h2 className="card-title" style={{ margin: 0 }}>{t("demo.after")}</h2>
        <ul className="stack gap-2" style={{ margin: 0, paddingInlineStart: "var(--s-5)" }}>
          <li>{t("demo.after1")}</li>
          <li>{t("demo.after2")}</li>
          <li>{t("demo.after3")}</li>
        </ul>
        <div className="row gap-2 wrap" style={{ justifyContent: "center" }}>
          <Link href="/student" className="btn btn-primary">{t("common.backToDashboard")}</Link>
          <Button
            variant="secondary"
            onClick={() => {
              setEnded(null);
              setRound((n) => n + 1);
            }}
          >
            {t("demo.again")}
          </Button>
        </div>
      </Card>
    </main>
  );
}

function Demo({ onEnd }: { onEnd: (how: "submitted" | "time") => void }) {
  const { t } = useT();
  const questions = demoQuestions(t);
  const [answers, setAnswers] = useState<Record<number, Answer>>({});
  const [flags, setFlags] = useState<number[]>([]);
  const [current, setCurrent] = useState(0);
  const [remaining, setRemaining] = useState(DEMO_SECONDS);
  const [error, setError] = useState<string | null>(null);
  const endsAt = useRef(0);

  useEffect(() => {
    endsAt.current = performance.now() + DEMO_SECONDS * 1000;
    const timer = window.setInterval(() => {
      const seconds = Math.max(0, Math.ceil((endsAt.current - performance.now()) / 1000));
      setRemaining(seconds);
      if (seconds === 0) onEnd("time");
    }, 1000);
    return () => window.clearInterval(timer);
  }, [onEnd]);

  function submit() {
    // As in a real exam: a half-typed number would be lost without a word.
    const wrong = questions.findIndex((q) => {
      const typed = answers[q.question_version_id]?.numerical_value?.trim();
      return !!typed && !isValidNumber(typed);
    });
    if (wrong < 0) return onEnd("submitted");
    setCurrent(wrong);
    setError(tr("exam.correctFirst", { questions: String(wrong + 1) }));
  }

  return (
    <ExamScreen
      heading={t("demo.heading")}
      subheading={t("demo.title")}
      status={
        <span className="row gap-1" style={{ color: "var(--warning-700)", fontWeight: 650 }}>
          <Icon.Info size={14} /> {t("demo.status")}
        </span>
      }
      note={t("demo.note")}
      remaining={remaining}
      error={error}
      questions={questions}
      answers={answers}
      onAnswer={(id, answer) => {
        setAnswers((all) => ({ ...all, [id]: answer }));
        setError(null);
      }}
      flags={flags}
      onToggleFlag={(id) => setFlags((all) => (all.includes(id) ? all.filter((x) => x !== id) : [...all, id]))}
      current={current}
      setCurrent={setCurrent}
      onSubmit={submit}
    />
  );
}
