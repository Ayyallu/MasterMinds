"use client";

/* US-60, US-65: a student asks about a course, or the college itself, and gets
   answers from the material the college shared, with the page named. An answer
   can be reported to the faculty (US-64). Locked while an exam is open (US-62). */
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
import { Alert, Badge, Button, Card, ConfirmDialog, Dialog, EmptyState, Field, LoadingState, Select, Textarea } from "@/components/ui";
import "./chat.css";

type Course = { id: number; code: string; name: string; locked: boolean; locked_until: string | null };
/** What a chat is about: a course's id, or the college itself. */
type About = number | "college";
type Info = {
  enabled: boolean;
  college?: { locked: boolean; locked_until: string | null } | null;
  courses: Course[];
  daily_limit?: number;
  questions_left?: number;
  resets_at?: string;
  contact?: { name: string; phone: string | null; email: string | null };
};
type Thread = {
  id: number;
  course_id: number | null;
  course_code: string | null;
  title: string;
  last_activity_at: string;
  corrected?: boolean;
};
type Status = "pending" | "answered" | "not_found" | "distress" | "declined" | "personal" | "failed";
type Turn = {
  id?: number;
  client_id: string;
  thread_id?: number;
  question: string;
  status: Status;
  answer: string;
  sources: { title: string; label: string; published?: string }[];
  report?: { correction: string | null } | null;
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
  const [about, setAbout] = useState<About | null>(null);
  const [threadId, setThreadId] = useState<number | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reporting, setReporting] = useState<Turn | null>(null);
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
      .then((now) => setAbout((a) => a ?? firstChoice(now)))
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

  const chosen = (about === "college" ? info?.college : info?.courses.find((c) => c.id === about)) ?? null;
  const locked = chosen?.locked ?? false;

  // Locked: take old answers off the screen as well.
  useEffect(() => {
    if (locked) {
      setTurns([]);
      setThreadId(null);
      setReporting(null);
    }
  }, [locked]);

  useEffect(() => {
    if (turns.length > 0) end.current?.scrollIntoView({ block: "nearest" });
  }, [turns]);

  const when = (iso: string) => new Date(iso).toLocaleString(lang, { dateStyle: "medium", timeStyle: "short" });

  function startNew(next: About | null) {
    setAbout(next);
    setThreadId(null);
    setTurns([]);
    setError(null);
  }

  async function open(thread: Thread) {
    setError(null);
    try {
      const data = await api<{ id: number; course_id: number | null; turns: Turn[] }>(`/student/chat/threads/${thread.id}`);
      setAbout(data.course_id ?? "college");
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
      if (deleting.id === threadId) startNew(about);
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
        body: { institution_id: institutionId, course_id: about === "college" ? null : about, thread_id: threadId, client_id: clientId, question: text },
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
    if (!text || busy || locked || about === null) return;
    setQuestion("");
    void send(text, newId());
  }

  const left = info?.questions_left ?? 0;
  const hasAny = info !== null && (info.courses.length > 0 || Boolean(info.college));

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
      {info && !hasAny && (
        <Card>
          <EmptyState icon={<Icon.Sparkles size={24} />} title={t(info.enabled ? "chat.noCourses" : "chat.off")}>
            {info.enabled ? t("chat.noCoursesBody") : null}
          </EmptyState>
        </Card>
      )}

      {info && hasAny && (
        <div className="chat-grid">
          <Card className="stack gap-4">
            <Field label={t("chat.about")} htmlFor="chat-course">
              <Select id="chat-course" value={about ?? ""} disabled={busy} onChange={(e) => startNew(e.target.value === "college" ? "college" : Number(e.target.value))}>
                {info.courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {`${c.code} ${c.name}`}{c.locked ? ` (${t("chat.lockedShort")})` : ""}
                  </option>
                ))}
                {info.college && (
                  <option value="college">{t("chat.college")}{info.college.locked ? ` (${t("chat.lockedShort")})` : ""}</option>
                )}
              </Select>
            </Field>

            {locked ? (
              <Alert tone="warning">
                {chosen?.locked_until ? t("chat.lockedUntil", { when: when(chosen.locked_until) }) : t("chat.locked")}
              </Alert>
            ) : (
              <>
                <div role="log" aria-label={t("chat.conversation")} aria-busy={busy} className="stack gap-4">
                  {turns.length === 0 && <p className="muted" style={{ margin: 0 }}>{t(about === "college" ? "chat.startCollege" : "chat.start")}</p>}
                  {turns.map((turn) => (
                    <TurnView
                      key={turn.client_id}
                      turn={turn}
                      contact={info.contact}
                      college={about === "college"}
                      onReport={() => setReporting(turn)}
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
                      <Button variant="ghost" disabled={busy} onClick={() => startNew(about)} icon={<Icon.Plus size={16} />}>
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
                        <span className="muted text-sm">{thread.course_code ?? t("chat.college")} · {when(thread.last_activity_at)}</span>
                        {thread.corrected && <span><Badge tone="info">{t("chat.hasCorrection")}</Badge></span>}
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

      {reporting && (
        <ReportDialog
          turn={reporting}
          college={about === "college"}
          onClose={() => setReporting(null)}
          onDone={(saved) => {
            setTurns((all) => all.map((x) => (x.client_id === saved.client_id ? saved : x)));
            setReporting(null);
          }}
        />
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

function firstChoice(info: Info): About | null {
  const open = info.courses.find((c) => !c.locked);
  if (open) return open.id;
  if (info.college && (!info.college.locked || info.courses.length === 0)) return "college";
  return info.courses[0]?.id ?? null;
}

function Contact({ contact }: { contact: Info["contact"] }) {
  if (!contact || !(contact.phone || contact.email)) return null;
  return (
    <p style={{ margin: "var(--s-2) 0 0" }}>
      <strong>{contact.name}</strong>
      {contact.phone && <> · <a href={`tel:${contact.phone.replace(/[^+\d]/g, "")}`}>{contact.phone}</a></>}
      {contact.email && <> · <a href={`mailto:${contact.email}`}>{contact.email}</a></>}
    </p>
  );
}

/** US-64: shows exactly what the faculty (or the college, US-81) will get, and asks why. */
function ReportDialog({ turn, college, onClose, onDone }: { turn: Turn; college: boolean; onClose: () => void; onDone: (saved: Turn) => void }) {
  const { t } = useT();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function send() {
    setBusy(true);
    setError(null);
    try {
      onDone(await api<Turn>(`/student/chat/turns/${turn.id}/report`, { method: "POST", body: { reason } }));
    } catch (err) {
      setError(err instanceof Error ? err.message : t("chat.failed"));
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t("chat.report")}
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>{tr("ui.cancel")}</Button>
          <Button loading={busy} disabled={reason.trim().length < 3} onClick={() => void send()}>{t("chat.reportSend")}</Button>
        </>
      }
    >
      <div className="stack gap-3">
        <p style={{ margin: 0 }}>{t(college ? "chat.reportHelpCollege" : "chat.reportHelp")}</p>
        <div className="chat-copy stack gap-2" tabIndex={0} role="group" aria-label={t("chat.reportCopy")}>
          <p className="strong chat-answer">{turn.question}</p>
          <p className="chat-answer"><MathText text={turn.answer} /></p>
          <p className="text-sm chat-answer">{turn.sources.map((s) => `${s.title}, ${s.label}`).join("; ")}</p>
        </div>
        <Field label={t("chat.reportReason")} htmlFor="chat-report-reason">
          <Textarea id="chat-report-reason" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}

function TurnView({ turn, contact, college, busy, onRetry, onReport }: {
  turn: Turn;
  contact: Info["contact"];
  college: boolean;
  busy: boolean;
  onRetry: () => void;
  onReport: () => void;
}) {
  const { t, lang } = useT();
  const published = (iso?: string) =>
    iso ? `, ${t("chat.published", { date: new Date(iso).toLocaleDateString(lang, { dateStyle: "medium" }) })}` : "";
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
              <li key={i} className="badge badge-neutral">{s.title}, {s.label}{published(s.published)}</li>
            ))}
          </ul>
          {turn.report?.correction && (
            <Alert tone="success">
              <strong>{t(college ? "chat.correctionCollege" : "chat.correction")}</strong>
              <p className="chat-answer"><MathText text={turn.report.correction} /></p>
            </Alert>
          )}
          {turn.report && !turn.report.correction && <span className="muted text-sm">{t("chat.reported")}</span>}
          {!turn.report && turn.id !== undefined && (
            <div>
              <Button size="sm" variant="ghost" disabled={busy} onClick={onReport}>{t("chat.report")}</Button>
            </div>
          )}
        </div>
      )}
      {turn.status === "not_found" && (
        <Alert tone="info">
          <p style={{ margin: 0 }}>{t(college ? "chat.notFoundCollege" : "chat.notFound")}</p>
          {college && <Contact contact={contact} />}
        </Alert>
      )}
      {turn.status === "personal" && (
        <Alert tone="info">
          {t("chat.personal")} <Link href="/student">{t("chat.personalLink")}</Link>
        </Alert>
      )}
      {turn.status === "declined" && <Alert tone="info">{t("chat.declined")}</Alert>}
      {turn.status === "distress" && (
        <Alert tone="info">
          <p style={{ margin: 0 }}>{t("chat.distress")}</p>
          <Contact contact={contact} />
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
