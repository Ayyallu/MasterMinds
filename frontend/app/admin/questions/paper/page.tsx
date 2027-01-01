"use client";

/* US-111: read a question paper (Word or PDF) with AI and check what it found
   beside the paper's own text. Nothing reaches the question bank until "Save". */
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, apiUpload } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { MathText } from "@/components/MathText";
import {
  Alert, Badge, Button, Card, CardHeader, ConfirmDialog, Dialog, EmptyState, Field, Input, LoadingState, PageHeader, Select,
  Spinner, Textarea, useToast,
} from "@/components/ui";
import { useCourseOptions } from "@/lib/outcomes";
import { QUESTION_TYPES, questionTypeLabel } from "@/lib/questionTypes";
import { tr, useT } from "@/lib/i18n";

type Option = { text: string; is_correct: boolean };
type Found = {
  no: number;
  original: string;
  type: string;
  text: string;
  marks: number;
  difficulty: string;
  options: Option[];
  numerical_answer: string | null;
  numerical_tolerance: string | null;
  model_answer: string | null;
  answer_from: "paper" | "ai" | "person" | "none";
  confirmed: boolean;
  wording_differs: boolean;
  needs_picture: boolean;
  saved: boolean;
  problem: string | null;
};
type Head = {
  id: number;
  filename: string;
  course: string;
  status: "reading" | "ready" | "failed";
  error: string | null;
  found: number;
  saved: number;
  expires_at: string;
};
type Paper = Head & { questions: Found[] };

const MAX_FILE_BYTES = 10 * 1024 * 1024;
const LOOK_AGAIN_MS = 3000;
const WRITTEN = ["short_answer", "essay"];

const message = (err: unknown) => (err instanceof Error ? err.message : tr("paper.failed"));

export default function PaperPage() {
  const me = useMe();
  const base = `/institutions/${me.active_institution_id}/paper-imports`;
  const [open, setOpen] = useState<number | null | undefined>(undefined);

  useEffect(() => {
    const read = () => {
      const raw = new URLSearchParams(window.location.search).get("paper");
      setOpen(raw && /^\d+$/.test(raw) ? Number(raw) : null);
    };
    read();
    window.addEventListener("popstate", read);
    return () => window.removeEventListener("popstate", read);
  }, []);

  function show(id: number | null) {
    window.history.pushState(null, "", id ? `/admin/questions/paper?paper=${id}` : "/admin/questions/paper");
    window.scrollTo(0, 0);
    setOpen(id);
  }

  if (open === undefined) return <LoadingState />;
  return open === null ? <Papers base={base} onOpen={show} /> : <Check key={open} base={base} id={open} onBack={() => show(null)} />;
}

/* ------------------------------------------------------------- upload, list */
function Papers({ base, onOpen }: { base: string; onOpen: (id: number) => void }) {
  const me = useMe();
  const { lang } = useT();
  const toast = useToast();
  const courses = useCourseOptions(me.active_institution_id ?? undefined);
  const [courseId, setCourseId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [papers, setPapers] = useState<Head[] | null>(null);
  const [deleting, setDeleting] = useState<Head | null>(null);

  const load = useCallback(async () => {
    try {
      setPapers(await api<Head[]>(base));
    } catch (err) {
      setError(message(err));
    }
  }, [base]);

  useEffect(() => {
    void load();
  }, [load]);

  const reading = papers?.some((p) => p.status === "reading");
  useEffect(() => {
    if (!reading) return;
    const timer = setInterval(() => void load(), LOOK_AGAIN_MS);
    return () => clearInterval(timer);
  }, [reading, load]);

  async function upload() {
    if (!file) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("course_id", courseId);
    try {
      onOpen((await apiUpload<{ id: number }>(base, form, "POST")).id);
    } catch (err) {
      setError(err instanceof TypeError ? tr("questionImport.sendFailed") : message(err));
      setBusy(false);
    }
  }

  async function remove() {
    if (!deleting) return;
    setBusy(true);
    try {
      await api(`${base}/${deleting.id}`, { method: "DELETE" });
      toast.push(tr("paper.deleted"), "success");
      await load();
    } catch (err) {
      toast.push(message(err), "error");
    } finally {
      setBusy(false);
      setDeleting(null);
    }
  }

  return (
    <>
      <PageHeader
        title={tr("paper.title")}
        subtitle={tr("paper.subtitle")}
        actions={<Link href="/admin/questions" className="btn btn-secondary">{tr("questionImport.back")}</Link>}
      />
      <div className="stack gap-6">
        <Card pad={false}>
          <CardHeader title={tr("paper.upload")} />
          <div className="card-pad stack gap-4">
            <Field label={tr("questionImport.course")} htmlFor="paper-course">
              <Select id="paper-course" value={courseId} disabled={busy} onChange={(e) => setCourseId(e.target.value)}>
                <option value="">{tr("questionImport.chooseCourse")}</option>
                {courses.map((c) => (
                  <option key={c.id} value={c.id}>{c.label}</option>
                ))}
              </Select>
            </Field>
            <Field label={tr("paper.file")} htmlFor="paper-file" hint={tr("paper.fileHint")}>
              <input
                id="paper-file"
                type="file"
                accept=".docx,.pdf,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                disabled={busy}
                onClick={(e) => {
                  e.currentTarget.value = "";
                }}
                onChange={(e) => {
                  const next = e.target.files?.[0] ?? null;
                  const tooLarge = !!next && next.size > MAX_FILE_BYTES;
                  setError(tooLarge ? tr("questionImport.tooLarge") : null);
                  setFile(tooLarge ? null : next);
                }}
              />
            </Field>
            <Alert tone="info">{tr("paper.sentToAi")}</Alert>
            {error && <Alert tone="error">{error}</Alert>}
            <div>
              <Button icon={<Icon.Sparkles size={16} />} loading={busy && !deleting} disabled={!file || !courseId || busy} onClick={() => void upload()}>
                {tr("paper.read")}
              </Button>
            </div>
          </div>
        </Card>

        <Card pad={false}>
          <CardHeader title={tr("paper.yours")} />
          {papers?.length ? (
            <ul className="dash-list">
              {papers.map((p) => (
                <li key={p.id} className="dash-row">
                  <div className="stack gap-1" style={{ minWidth: 0 }}>
                    <span className="strong" style={{ overflowWrap: "anywhere" }}>{p.filename}</span>
                    <span className="muted text-sm">{p.course}</span>
                    <span className="muted text-sm">
                      {p.status === "reading"
                        ? tr("paper.reading")
                        : p.status === "failed"
                          ? p.error
                          : tr("paper.savedOf", { saved: p.saved, found: p.found })}
                      {" · "}
                      {tr("paper.keptUntil", { date: new Date(p.expires_at).toLocaleDateString(lang, { dateStyle: "medium" }) })}
                    </span>
                  </div>
                  <div className="row gap-2">
                    {p.status !== "failed" && (
                      <Button size="sm" variant="secondary" aria-label={tr("paper.openNamed", { name: p.filename })} onClick={() => onOpen(p.id)}>
                        {tr("paper.open")}
                      </Button>
                    )}
                    <Button size="sm" variant="ghost" aria-label={tr("paper.deleteNamed", { name: p.filename })} onClick={() => setDeleting(p)}>
                      {tr("paper.delete")}
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="card-pad muted" style={{ margin: 0 }}>{papers ? tr("paper.none") : tr("ui.loading")}</p>
          )}
        </Card>
      </div>
      <ConfirmDialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        onConfirm={() => void remove()}
        title={tr("paper.deleteTitle")}
        message={tr("paper.deleteMessage", { name: deleting?.filename ?? "" })}
        confirmLabel={tr("paper.delete")}
        tone="danger"
        loading={busy}
      />
    </>
  );
}

/* ------------------------------------------------------------- check screen */
function Check({ base, id, onBack }: { base: string; id: number; onBack: () => void }) {
  const toast = useToast();
  const [paper, setPaper] = useState<Paper | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [unticked, setUnticked] = useState<Set<number>>(new Set());
  const [refused, setRefused] = useState<{ no: number; reason: string }[]>([]);
  const [editing, setEditing] = useState<Found | null>(null);
  const [forPractice, setForPractice] = useState(false); // US-132
  const [busy, setBusy] = useState<number | "save" | null>(null);

  const load = useCallback(async () => {
    try {
      setPaper(await api<Paper>(`${base}/${id}`));
      setError(null);
    } catch (err) {
      setError(message(err));
    }
  }, [base, id]);

  useEffect(() => {
    void load();
  }, [load]);

  const reading = paper?.status === "reading";
  useEffect(() => {
    if (!reading) return;
    const timer = setInterval(() => void load(), LOOK_AGAIN_MS);
    return () => clearInterval(timer);
  }, [reading, load]);

  const header = (
    <PageHeader
      title={tr("paper.checkTitle")}
      subtitle={paper ? `${paper.filename} · ${paper.course}` : undefined}
      actions={<Button variant="secondary" onClick={onBack}>{tr("paper.back")}</Button>}
    />
  );
  if (!paper) return <>{header}{error ? <Alert tone="error">{error}</Alert> : <LoadingState />}</>;
  if (reading) {
    return (
      <>
        {header}
        <Card><EmptyState icon={<Spinner />} title={tr("paper.reading")}>{tr("paper.readingNote")}</EmptyState></Card>
      </>
    );
  }
  if (paper.status === "failed") return <>{header}<Alert tone="error">{paper.error ?? tr("paper.failed")}</Alert></>;

  const left = paper.questions.filter((q) => !q.saved);
  const ready = left.filter((q) => !q.problem);
  const ticked = ready.filter((q) => !unticked.has(q.no));
  const toCheck = left.filter((q) => !q.confirmed).length;

  function replace(q: Found) {
    setPaper((p) => p && { ...p, questions: p.questions.map((x) => (x.no === q.no ? q : x)) });
  }

  async function change(q: Found, confirmed: boolean): Promise<string | null> {
    setBusy(q.no);
    try {
      replace(await api<Found>(`${base}/${id}/questions/${q.no}`, { method: "PUT", body: { ...q, confirmed } }));
      return null;
    } catch (err) {
      return message(err);
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    setBusy("save");
    try {
      const res = await api<{ saved: number[]; refused: { no: number; reason: string }[] }>(`${base}/${id}/save`, {
        method: "POST",
        body: { numbers: ticked.map((q) => q.no), ...(forPractice ? { for_practice: true } : {}) },
      });
      setRefused(res.refused);
      if (res.saved.length) toast.push(tr("questionImport.saved", { n: res.saved.length }), "success");
      await load();
    } catch (err) {
      toast.push(message(err), "error");
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      {header}
      <div className="stack gap-4">
        {paper.error && <Alert tone="warning">{paper.error}</Alert>}
        {toCheck > 0 && <Alert tone="warning">{tr("paper.aiAnswers", { n: toCheck })}</Alert>}
        {refused.map((r) => (
          <Alert key={r.no} tone="error">{tr("paper.refused", { no: r.no, reason: r.reason })}</Alert>
        ))}
        {left.length > 0 ? (
          <div className="many-bar">
            <Card className="row between gap-3 wrap">
              <span aria-live="polite">{tr("paper.progress", { ticked: ticked.length, left: left.length })}</span>
              <label className="row gap-2 text-sm" title={tr("practice.keepHint")}>
                <input type="checkbox" checked={forPractice} onChange={(e) => setForPractice(e.target.checked)} /> {tr("practice.keep")}
              </label>
              <Button loading={busy === "save"} disabled={!ticked.length || busy !== null} onClick={() => void save()}>
                {tr("paper.saveN", { n: ticked.length })}
              </Button>
            </Card>
          </div>
        ) : (
          <Alert tone="success">
            {tr("paper.allSaved")} <Link href="/admin/questions?status=draft">{tr("questionImport.openDrafts")}</Link>
          </Alert>
        )}
        {paper.questions.map((q) => (
          <Card key={q.no} className="stack gap-3">
            <div className="row between gap-3 wrap">
              <div className="row gap-2 wrap">
                {!q.saved && (
                  <input
                    type="checkbox"
                    aria-label={tr("paper.tick", { no: q.no })}
                    checked={!q.problem && !unticked.has(q.no)}
                    disabled={!!q.problem}
                    onChange={() =>
                      setUnticked((cur) => {
                        const next = new Set(cur);
                        if (!next.delete(q.no)) next.add(q.no);
                        return next;
                      })
                    }
                  />
                )}
                <h2 className="strong" style={{ margin: 0, fontSize: "var(--text-base)" }}>{tr("paper.question", { no: q.no })}</h2>
                <Badge>{questionTypeLabel(q.type)}</Badge>
                <Badge>{tr("marking.outOf", { marks: q.marks })}</Badge>
                {q.saved && <Badge tone="success">{tr("paper.saved")}</Badge>}
                {q.answer_from === "paper" && <Badge tone="success">{tr("paper.answerPaper")}</Badge>}
                {q.answer_from === "ai" && <Badge tone={q.confirmed ? "neutral" : "warning"}>{tr("paper.answerAi")}</Badge>}
                {q.wording_differs && <Badge tone="warning">{tr("paper.wordingDiffers")}</Badge>}
                {q.needs_picture && <Badge tone="warning">{tr("paper.needsPicture")}</Badge>}
              </div>
              {!q.saved && (
                <div className="row gap-2">
                  {!q.confirmed && (
                    <Button
                      size="sm"
                      variant="success"
                      loading={busy === q.no}
                      disabled={busy !== null}
                      aria-label={`${tr("paper.confirm")}, ${tr("paper.question", { no: q.no })}`}
                      onClick={async () => {
                        const failed = await change(q, true);
                        if (failed) toast.push(failed, "error");
                      }}
                    >
                      {tr("paper.confirm")}
                    </Button>
                  )}
                  <Button size="sm" variant="secondary" disabled={busy !== null} aria-label={tr("paper.editNamed", { no: q.no })} onClick={() => setEditing(q)}>
                    {tr("paper.edit")}
                  </Button>
                </div>
              )}
            </div>
            <div className="paper-pair">
              <section aria-label={tr("paper.original")}>
                <span className="muted text-sm">{tr("paper.original")}</span>
                <p className="paper-original">{q.original || tr("paper.notFound")}</p>
              </section>
              <section aria-label={tr("paper.found")} className="stack gap-2">
                <span className="muted text-sm">{tr("paper.found")}</span>
                <p style={{ margin: 0, whiteSpace: "pre-wrap", lineHeight: 1.6 }}><MathText text={q.text} /></p>
                {q.options.length > 0 && (
                  <ul className="paper-options">
                    {q.options.map((o, i) => (
                      <li key={i} className={o.is_correct ? "strong" : undefined}>
                        {o.is_correct ? <Icon.CheckCircle size={16} /> : <span aria-hidden="true" className="paper-dot" />}
                        <span><MathText text={o.text} /></span>
                        {o.is_correct && <span className="sr-only">{tr("paper.correct")}</span>}
                      </li>
                    ))}
                  </ul>
                )}
                {q.numerical_answer && <span className="strong">{tr("paper.answer", { answer: q.numerical_answer })}</span>}
                {q.model_answer && <p className="muted" style={{ margin: 0, whiteSpace: "pre-wrap" }}>{q.model_answer}</p>}
              </section>
            </div>
            {!q.saved && q.problem && <p className="text-sm" style={{ margin: 0, color: "var(--danger-700)" }}>{q.problem}</p>}
            {!q.saved && q.needs_picture && <p className="muted text-sm" style={{ margin: 0 }}>{tr("paper.pictureNote")}</p>}
          </Card>
        ))}
      </div>
      {editing && (
        <EditQuestion
          question={editing}
          onClose={() => setEditing(null)}
          onSave={async (q) => {
            const failed = await change(q, q.confirmed);
            if (!failed) setEditing(null);
            return failed;
          }}
        />
      )}
    </>
  );
}

function EditQuestion({ question, onClose, onSave }: { question: Found; onClose: () => void; onSave: (q: Found) => Promise<string | null> }) {
  const [q, setQ] = useState(question);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (part: Partial<Found>) => setQ((cur) => ({ ...cur, ...part }));
  const choices = q.type === "single_mcq" || q.type === "multi_mcq";
  const marksOk = Number.isInteger(q.marks) && q.marks >= 1 && q.marks <= 1000;

  function changeType(type: string) {
    const hadChoices = choices && q.options.length;
    if (type === "true_false") {
      // Stored in English in every language, as in the question form.
      set({ type, options: [{ text: "True", is_correct: true }, { text: "False", is_correct: false }], numerical_answer: null, numerical_tolerance: null, model_answer: null });
    } else if (type === "single_mcq" || type === "multi_mcq") {
      const options = hadChoices ? q.options : [{ text: "", is_correct: true }, { text: "", is_correct: false }];
      const first = options.findIndex((o) => o.is_correct);
      set({
        type,
        options: type === "single_mcq" ? options.map((o, i) => ({ ...o, is_correct: i === Math.max(first, 0) })) : options,
        numerical_answer: null, numerical_tolerance: null, model_answer: null,
      });
    } else {
      set({ type, options: [], ...(type === "numerical" ? { model_answer: null } : { numerical_answer: null, numerical_tolerance: null }) });
    }
  }

  function tick(at: number) {
    set({
      options: q.options.map((o, i) =>
        q.type === "multi_mcq" ? (i === at ? { ...o, is_correct: !o.is_correct } : o) : { ...o, is_correct: i === at },
      ),
    });
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("paper.editTitle", { no: q.no })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose}>{tr("ui.cancel")}</Button>
          <Button
            loading={busy}
            disabled={!q.text.trim() || !marksOk}
            onClick={async () => {
              setBusy(true);
              setError(await onSave(q));
              setBusy(false);
            }}
          >
            {tr("paper.keep")}
          </Button>
        </>
      }
    >
      <div className="stack gap-4">
        {q.original && (
          <details>
            <summary className="strong">{tr("paper.original")}</summary>
            <p className="paper-original">{q.original}</p>
          </details>
        )}
        <div className="row gap-3 wrap">
          <Field label={tr("adminQuestions.type")} htmlFor="paper-type">
            <Select id="paper-type" value={q.type} onChange={(e) => changeType(e.target.value)}>
              {QUESTION_TYPES.map((x) => (
                <option key={x} value={x}>{questionTypeLabel(x)}</option>
              ))}
            </Select>
          </Field>
          <Field label={tr("questionImport.marks")} htmlFor="paper-marks">
            <Input id="paper-marks" type="number" min={1} max={1000} step={1} value={Number.isNaN(q.marks) ? "" : q.marks} style={{ width: 110 }} onChange={(e) => set({ marks: e.target.valueAsNumber })} />
          </Field>
        </div>
        <Field label={tr("questionImport.question")} htmlFor="paper-text">
          <Textarea id="paper-text" rows={4} maxLength={4000} value={q.text} onChange={(e) => set({ text: e.target.value })} />
        </Field>
        {q.options.length > 0 && (
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="label">{tr("paper.tickCorrect")}</legend>
            {q.options.map((o, i) => (
              <div key={i} className="row gap-2">
                <input
                  type={q.type === "multi_mcq" ? "checkbox" : "radio"}
                  name="paper-correct"
                  aria-label={tr("paper.optionCorrect", { n: i + 1 })}
                  checked={o.is_correct}
                  onChange={() => tick(i)}
                />
                {choices ? (
                  <>
                    <Input
                      aria-label={tr("paper.option", { n: i + 1 })}
                      maxLength={2000}
                      value={o.text}
                      onChange={(e) => set({ options: q.options.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })}
                    />
                    <Button size="sm" variant="ghost" aria-label={tr("paper.removeOption", { n: i + 1 })} disabled={q.options.length <= 2} onClick={() => set({ options: q.options.filter((_, j) => j !== i) })}>
                      <Icon.Close size={16} />
                    </Button>
                  </>
                ) : (
                  <span>{o.text}</span>
                )}
              </div>
            ))}
            {choices && q.options.length < 10 && (
              <div>
                <Button size="sm" variant="secondary" onClick={() => set({ options: [...q.options, { text: "", is_correct: false }] })}>{tr("paper.addOption")}</Button>
              </div>
            )}
          </fieldset>
        )}
        {q.type === "numerical" && (
          <div className="row gap-3 wrap">
            <Field label={tr("questionImport.answer")} htmlFor="paper-number">
              <Input id="paper-number" maxLength={64} value={q.numerical_answer ?? ""} onChange={(e) => set({ numerical_answer: e.target.value || null })} />
            </Field>
            <Field label={tr("paper.tolerance")} htmlFor="paper-tolerance">
              <Input id="paper-tolerance" maxLength={64} value={q.numerical_tolerance ?? ""} onChange={(e) => set({ numerical_tolerance: e.target.value || null })} />
            </Field>
          </div>
        )}
        {WRITTEN.includes(q.type) && (
          <Field label={tr("marking.modelAnswer")} htmlFor="paper-model">
            <Textarea id="paper-model" rows={4} maxLength={10000} value={q.model_answer ?? ""} onChange={(e) => set({ model_answer: e.target.value || null })} />
          </Field>
        )}
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
