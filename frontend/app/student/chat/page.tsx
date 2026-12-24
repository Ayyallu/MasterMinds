"use client";

/* US-60: a student asks about a course and gets answers from the material the
   college shared, with the page named. Locked while an exam is open (US-62). */
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, getToken, isAuthFailure, signOutSession } from "@/lib/api";
import { newId } from "@/lib/integrity";
import { redirectToLogin, signOutToLogin } from "@/lib/loginRedirect";
import { type Me, rolesIn, scopeMe } from "@/lib/session";
import { tr, useT } from "@/lib/i18n";
import { CollegeSwitcher } from "@/components/CollegeSwitcher";
import { Icon } from "@/components/icons";
import { LanguagePicker } from "@/components/LanguagePicker";
import { MathText } from "@/components/MathText";
import { StudentShell } from "@/components/StudentShell";
import { Alert, Button, Card, ConfirmDialog, EmptyState, Field, LoadingState, Select, Textarea } from "@/components/ui";
import "./chat.css";

type Course = { id: number; code: string; name: string; locked: boolean; locked_until: string | null };
type Info = {
  enabled: boolean;
  courses: Course[];
  daily_limit?: number;
  questions_left?: number;
  resets_at?: string;
  contact?: { name: string; phone: string | null; email: string | null };
};
type Thread = { id: number; course_id: number; course_code: string; course_name: string; title: string; last_activity_at: string };
type Status = "pending" | "answered" | "not_found" | "distress" | "declined" | "failed";
type Turn = {
  client_id: string;
  thread_id?: number;
  question: string;
  status: Status;
  answer: string;
  sources: { title: string; label: string }[];
  error?: string;
};

const MAX_QUESTION = 1000;
/** How often an open chat checks whether an exam has locked it. */
const CHECK_EVERY_MS = 60_000;

export default function StudentChatPage() {
  const { t } = useT();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!getToken()) return redirectToLogin();
    api<Me>("/auth/me")
      .then((raw) => {
        const user = scopeMe(raw, (m, id) => rolesIn(m, id).includes("student"));
        // The dashboard explains itself to staff and asks for a new password.
        if (!user.roles.includes("student") || raw.must_change_password) window.location.replace("/student");
        else setMe(user);
      })
      .catch((err) => (isAuthFailure(err) ? redirectToLogin() : setError(err instanceof Error ? err.message : String(err))));
  }, []);

  if (me?.active_institution_id !== undefined) return <Chat me={me} institutionId={me.active_institution_id} />;
  return (
    <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
      {error ? <Alert tone="error">{error}</Alert> : <LoadingState label={t("common.loading")} />}
    </div>
  );
}

function Chat({ me, institutionId }: { me: Me; institutionId: number }) {
  const { t, lang } = useT();
  const [info, setInfo] = useState<Info | null>(null);
  const [threads, setThreads] = useState<Thread[]>([]);
  const [courseId, setCourseId] = useState<number | null>(null);
  const [threadId, setThreadId] = useState<number | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState<Thread | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const refresh = useCallback(async () => {
    const now = await api<Info>(`/student/chat?institution_id=${institutionId}`);
    const chats = now.enabled ? await api<Thread[]>(`/student/chat/threads?institution_id=${institutionId}`) : [];
    setInfo(now);
    setThreads(chats);
    return now;
  }, [institutionId]);

  // tr, not t: t changes on every render and would load the page again and again.
  const fail = useCallback((err: unknown) => setError(err instanceof Error ? err.message : tr("chat.failed")), []);

  useEffect(() => {
    refresh()
      .then((now) => setCourseId((c) => c ?? (now.courses.find((x) => !x.locked) ?? now.courses[0])?.id ?? null))
      .catch(fail);
  }, [refresh, fail]);

  // An exam can start while this page is open: check when the student comes
  // back to it, and once a minute.
  useEffect(() => {
    const check = () => {
      if (document.visibilityState === "visible") refresh().catch(() => undefined);
    };
    const timer = window.setInterval(check, CHECK_EVERY_MS);
    document.addEventListener("visibilitychange", check);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [refresh]);

  const course = info?.courses.find((c) => c.id === courseId) ?? null;
  const locked = course?.locked ?? false;

  // Locked: take old answers off the screen as well.
  useEffect(() => {
    if (locked) {
      setTurns([]);
      setThreadId(null);
    }
  }, [locked]);

  useEffect(() => {
    if (turns.length > 0) end.current?.scrollIntoView({ block: "nearest" });
  }, [turns]);

  const when = (iso: string) => new Date(iso).toLocaleString(lang, { dateStyle: "medium", timeStyle: "short" });

  function startNew(course: number | null) {
    setCourseId(course);
    setThreadId(null);
    setTurns([]);
    setError(null);
  }

  async function open(thread: Thread) {
    setError(null);
    try {
      const data = await api<{ id: number; course_id: number; turns: Turn[] }>(`/student/chat/threads/${thread.id}`);
      setCourseId(data.course_id);
      setThreadId(data.id);
      setTurns(data.turns);
    } catch (err) {
      fail(err);
      refresh().catch(() => undefined);
    }
  }

  async function remove() {
    if (!deleting) return;
    setBusy(true);
    try {
      await api(`/student/chat/threads/${deleting.id}`, { method: "DELETE" });
      if (deleting.id === threadId) startNew(courseId);
      await refresh();
    } catch (err) {
      fail(err);
    } finally {
      setDeleting(null);
      setBusy(false);
    }
  }

  async function send(text: string, clientId: string) {
    const waiting: Turn = { client_id: clientId, question: text, status: "pending", answer: "", sources: [] };
    const replace = (turn: Turn) => setTurns((all) => [...all.filter((x) => x.client_id !== clientId), turn]);
    setBusy(true);
    setError(null);
    replace(waiting);
    try {
      const turn = await api<Turn>("/student/chat/ask", {
        method: "POST",
        body: { institution_id: institutionId, course_id: courseId, thread_id: threadId, client_id: clientId, question: text },
      });
      setThreadId(turn.thread_id ?? null);
      replace(turn);
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      const message = err instanceof Error ? err.message : t("chat.failed");
      if (status === 0 || status >= 500 || status === 409) {
        // Same id again: the server answers it once, however often it is sent.
        replace({ ...waiting, status: "failed", error: message });
      } else {
        // Refused (limit, turned off): give the text back.
        setTurns((all) => all.filter((x) => x.client_id !== clientId));
        setQuestion((q) => q || text);
        setError(message);
      }
    } finally {
      setBusy(false);
      refresh().catch(() => undefined);
    }
  }

  function submit() {
    const text = question.trim();
    if (!text || busy || locked || courseId === null) return;
    setQuestion("");
    void send(text, newId());
  }

  const left = info?.questions_left ?? 0;

  return (
    <StudentShell
      userName={me.full_name}
      institutionId={institutionId}
      onSignOut={() => void signOutToLogin(signOutSession)}
      switcher={<CollegeSwitcher me={me} />}
      language={<LanguagePicker userLanguage={me.language} institutionId={institutionId} />}
    >
      <div className="page-header">
        <div>
          <Link href="/student" className="text-sm">{t("common.backToDashboard")}</Link>
          <h1 className="page-title" style={{ marginTop: "var(--s-2)" }}>{t("chat.title")}</h1>
          <p className="page-subtitle">{t("chat.subtitle")}</p>
        </div>
      </div>

      {!info && !error && <LoadingState label={t("common.loading")} />}
      {!info && error && <Alert tone="error">{error}</Alert>}
      {info && info.courses.length === 0 && (
        <Card>
          <EmptyState icon={<Icon.Sparkles size={24} />} title={t(info.enabled ? "chat.noCourses" : "chat.off")}>
            {info.enabled ? t("chat.noCoursesBody") : null}
          </EmptyState>
        </Card>
      )}

      {info && info.courses.length > 0 && (
        <div className="chat-grid">
          <Card className="stack gap-4">
            <Field label={t("chat.course")} htmlFor="chat-course">
              <Select id="chat-course" value={courseId ?? ""} disabled={busy} onChange={(e) => startNew(Number(e.target.value))}>
                {info.courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {`${c.code} ${c.name}`}{c.locked ? ` (${t("chat.lockedShort")})` : ""}
                  </option>
                ))}
              </Select>
            </Field>

            {locked ? (
              <Alert tone="warning">
                {course?.locked_until ? t("chat.lockedUntil", { when: when(course.locked_until) }) : t("chat.locked")}
              </Alert>
            ) : (
              <>
                <div role="log" aria-label={t("chat.conversation")} aria-busy={busy} className="stack gap-4">
                  {turns.length === 0 && <p className="muted" style={{ margin: 0 }}>{t("chat.start")}</p>}
                  {turns.map((turn) => (
                    <TurnView
                      key={turn.client_id}
                      turn={turn}
                      contact={info.contact}
                      busy={busy}
                      onRetry={() => void send(turn.question, turn.client_id)}
                    />
                  ))}
                  <div ref={end} />
                </div>

                {error && <Alert tone="error">{error}</Alert>}
                <form
                  className="stack gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    submit();
                  }}
                >
                  <Field
                    label={t("chat.question")}
                    htmlFor="chat-question"
                    hint={left > 0 ? t("chat.left", { n: left }) : t("chat.noneLeft", { when: when(info.resets_at ?? "") })}
                  >
                    <Textarea
                      id="chat-question"
                      rows={2}
                      maxLength={MAX_QUESTION}
                      value={question}
                      onChange={(e) => setQuestion(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                          e.preventDefault();
                          submit();
                        }
                      }}
                    />
                  </Field>
                  <div className="row between wrap gap-2">
                    <Button type="submit" loading={busy} disabled={!question.trim() || left <= 0}>{t("chat.ask")}</Button>
                    {turns.length > 0 && (
                      <Button variant="ghost" disabled={busy} onClick={() => startNew(courseId)} icon={<Icon.Plus size={16} />}>
                        {t("chat.new")}
                      </Button>
                    )}
                  </div>
                </form>
              </>
            )}
            <p className="muted text-sm" style={{ margin: 0 }}>{t("chat.notice")}</p>
          </Card>

          <section className="stack gap-3" aria-labelledby="chats-h">
            <h2 id="chats-h" className="dash-h">{t("chat.previous")}</h2>
            <Card pad={false}>
              {threads.length === 0 ? (
                <p className="muted card-pad" style={{ margin: 0 }}>{t("chat.nonePrevious")}</p>
              ) : (
                <ul className="dash-list">
                  {threads.map((thread) => (
                    <li key={thread.id} className="dash-row">
                      <button
                        type="button"
                        className="chat-open"
                        disabled={busy}
                        aria-current={thread.id === threadId ? "true" : undefined}
                        onClick={() => void open(thread)}
                      >
                        <span className="strong">{thread.title}</span>
                        <span className="muted text-sm">{thread.course_code} · {when(thread.last_activity_at)}</span>
                      </button>
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={busy}
                        aria-label={t("chat.deleteNamed", { title: thread.title })}
                        icon={<Icon.Trash size={16} />}
                        onClick={() => setDeleting(thread)}
                      />
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </section>
        </div>
      )}

      <ConfirmDialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        onConfirm={() => void remove()}
        title={t("chat.deleteTitle")}
        message={t("chat.deleteBody")}
        confirmLabel={t("chat.delete")}
        tone="danger"
        loading={busy}
      />
    </StudentShell>
  );
}

function TurnView({ turn, contact, busy, onRetry }: { turn: Turn; contact: Info["contact"]; busy: boolean; onRetry: () => void }) {
  const { t } = useT();
  return (
    <div className="stack gap-2">
      <p className="chat-question">
        <span className="sr-only">{t("chat.you")} </span>
        {turn.question}
      </p>
      {turn.status === "pending" && <p className="muted" style={{ margin: 0 }}>{t("chat.reading")}</p>}
      {turn.status === "answered" && (
        <div className="stack gap-2">
          <p className="chat-answer"><MathText text={turn.answer} /></p>
          <ul className="chat-sources" aria-label={t("chat.sources")}>
            {turn.sources.map((s, i) => (
              <li key={i} className="badge badge-neutral">{s.title}, {s.label}</li>
            ))}
          </ul>
        </div>
      )}
      {turn.status === "not_found" && <Alert tone="info">{t("chat.notFound")}</Alert>}
      {turn.status === "declined" && <Alert tone="info">{t("chat.declined")}</Alert>}
      {turn.status === "distress" && (
        <Alert tone="info">
          <p style={{ margin: 0 }}>{t("chat.distress")}</p>
          {contact && (contact.phone || contact.email) && (
            <p style={{ margin: "var(--s-2) 0 0" }}>
              <strong>{contact.name}</strong>
              {contact.phone && <> · <a href={`tel:${contact.phone.replace(/[^+\d]/g, "")}`}>{contact.phone}</a></>}
              {contact.email && <> · <a href={`mailto:${contact.email}`}>{contact.email}</a></>}
            </p>
          )}
          <p style={{ margin: "var(--s-2) 0 0" }}>{t("chat.distressUrgent")}</p>
        </Alert>
      )}
      {turn.status === "failed" && (
        <Alert tone="warning">
          <p style={{ margin: 0 }}>{turn.error ?? t("chat.notAnswered")}</p>
          <Button size="sm" variant="secondary" disabled={busy} onClick={onRetry} style={{ marginTop: "var(--s-2)" }}>
            {t("chat.retry")}
          </Button>
        </Alert>
      )}
    </div>
  );
}
