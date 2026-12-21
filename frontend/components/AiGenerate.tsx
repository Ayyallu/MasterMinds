"use client";

import type { SyllabusList } from "@/lib/syllabus";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { BLOOM_LEVELS, type Outcome, type OutcomeList } from "@/lib/outcomes";
import { Icon } from "./icons";
import { MathText } from "./MathText";
import {
  Alert,
  Button,
  Card,
  CardHeader,
  Field,
  Input,
  Select,
  Stat,
  StatusBadge,
  Textarea,
  useToast,
} from "./ui";

type AiStatus = { provider: string; model: string; configured: boolean };

/** Max pool size per request — mirrors the backend's AI_MAX_POOL_SIZE default. */
const MAX_COUNT = 50;

export type Job = {
  id: number;
  status: string;
  provider: string;
  model: string | null;
  is_global: boolean;
  requested_count: number;
  stored_count: number;
  rejected_count: number;
  duplicate_count: number;
  error: string | null;
  usage: Record<string, unknown> | null;
  breakdown?: {
    by_type: Record<string, number>;
    by_difficulty: Record<string, number>;
    by_bloom?: Record<string, number>;
    by_co?: Record<string, number>;
    by_source?: Record<string, number>;
  } | null;
};

const TYPE_OPTIONS: { value: string; label: string }[] = [
  { value: "single_mcq", label: "Single choice" },
  { value: "multi_mcq", label: "Multi select" },
  { value: "true_false", label: "True / False" },
  { value: "numerical", label: "Numerical" },
];
const DIFFICULTIES = ["easy", "medium", "hard"] as const;
type Difficulty = (typeof DIFFICULTIES)[number];
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

type LibraryOffer = {
  available: number;
  already_adopted: number;
  ai_needed: number;
  questions: { version_id: number; text: string }[];
};

/** Reusable AI generation form (private or global).
 *
 * With `libraryBase` set (institution generation), the shared global library is
 * checked first: approved questions for the same subject can be adopted instead
 * of generated, so only the shortfall is sent to the AI provider. */
const MAX_INSTRUCTIONS = 500;

export function GenerateForm({
  endpoint,
  global,
  onJob,
  libraryBase,
  onReused,
  offeringsPath,
}: {
  endpoint: string;
  global?: boolean;
  onJob: (job: Job) => void;
  libraryBase?: string;
  onReused?: (count: number) => void;
  /** US-39: offerings endpoint for the optional course picker (college generation only). */
  offeringsPath?: string;
}) {
  const toast = useToast();
  const [questionType, setQuestionType] = useState("single_mcq");
  const [count, setCount] = useState(5);
  const [difficulty, setDifficulty] = useState("medium");
  const [subject, setSubject] = useState("");
  const [grade, setGrade] = useState("");
  const [topics, setTopics] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [offer, setOffer] = useState<LibraryOffer | null>(null);
  const [courseId, setCourseId] = useState("");
  const [instructions, setInstructions] = useState("");
  // US-42: the chosen course's outcomes; questions are tagged with one of the ticked ones.
  const [outcomes, setOutcomes] = useState<Outcome[]>([]);
  const [coIds, setCoIds] = useState<number[]>([]);
  useEffect(() => {
    setOutcomes([]);
    setCoIds([]);
    if (!offeringsPath || !courseId) return;
    let live = true;
    api<OutcomeList>(offeringsPath.replace(/\/offerings$/, `/courses/${courseId}/outcomes`))
      .then((d) => {
        if (!live) return;
        setOutcomes(d.outcomes);
        setCoIds(d.outcomes.map((o) => o.id));
      })
      .catch(() => live && setOutcomes([]));
    return () => {
      live = false;
    };
  }, [offeringsPath, courseId]);
  // US-43: ground the questions in an uploaded syllabus of the chosen course.
  const [syllabi, setSyllabi] = useState<SyllabusList | null>(null);
  const [docId, setDocId] = useState("");
  const [sectionIds, setSectionIds] = useState<number[]>([]);
  useEffect(() => {
    setSyllabi(null);
    setDocId("");
    setSectionIds([]);
    if (!offeringsPath || !courseId) return;
    let live = true;
    api<SyllabusList>(offeringsPath.replace(/\/offerings$/, `/courses/${courseId}/syllabus`))
      .then((d) => live && setSyllabi(Array.isArray(d?.documents) ? d : null))
      .catch(() => live && setSyllabi(null));
    return () => {
      live = false;
    };
  }, [offeringsPath, courseId]);
  const readySyllabi = syllabi?.documents.filter((d) => d.text_status === "ready") ?? [];
  const doc = readySyllabi.find((d) => String(d.id) === docId) ?? null;
  const maxChars = syllabi?.max_chars ?? 0;
  const chosenChars = doc ? doc.sections.filter((s) => sectionIds.includes(s.id)).reduce((a, s) => a + s.char_count, 0) : 0;
  function chooseDoc(id: string) {
    setDocId(id);
    const d = readySyllabi.find((x) => String(x.id) === id);
    // Short documents are used whole; long ones need pages or sections picked.
    setSectionIds(d && d.total_chars <= maxChars ? d.sections.map((s) => s.id) : []);
  }
  // US-41: several types in one request, and an easy/medium/hard split.
  const [mixed, setMixed] = useState(false);
  const [mixCounts, setMixCounts] = useState<Record<string, string>>({
    single_mcq: "10",
    multi_mcq: "0",
    true_false: "0",
    numerical: "5",
  });
  const [useSplit, setUseSplit] = useState(false);
  const [split, setSplit] = useState<Record<Difficulty, string>>({ easy: "40", medium: "40", hard: "20" });

  const mixParts = TYPE_OPTIONS.map((t) => ({ question_type: t.value, count: Math.max(0, Math.floor(Number(mixCounts[t.value]) || 0)) })).filter(
    (p) => p.count > 0,
  );
  const mixTotal = mixParts.reduce((a, p) => a + p.count, 0);
  const splitTotal = DIFFICULTIES.reduce((a, d) => a + (Number(split[d]) || 0), 0);

  function requestProblem(): string | null {
    if (mixed && mixTotal === 0) return "Choose a question type and how many questions";
    if (mixed && mixTotal > MAX_COUNT) return `A request can have up to ${MAX_COUNT} questions`;
    if (useSplit) {
      const bad = DIFFICULTIES.some((d) => !/^\d{1,3}$/.test(split[d].trim()) || Number(split[d]) > 100);
      if (bad || splitTotal !== 100) return "The difficulty split must add up to 100%";
    }
    if (outcomes.length > 0 && coIds.length === 0) return "Tick at least one course outcome";
    if (doc && sectionIds.length === 0) return "Tick the pages or sections to generate from";
    if (doc && chosenChars > maxChars)
      return `Choose pages or sections that add up to ${maxChars.toLocaleString("en-IN")} characters or less`;
    return null;
  }
  const [courseOptions, setCourseOptions] = useState<{ id: number; label: string }[]>([]);

  useEffect(() => {
    if (!offeringsPath) return;
    api<{ course_id: number; course_code: string | null; course_name: string | null }[]>(offeringsPath)
      .then((rows) => {
        const seen = new Map<number, string>();
        for (const o of rows) {
          if (!seen.has(o.course_id)) {
            seen.set(o.course_id, [o.course_code, o.course_name].filter(Boolean).join(" - "));
          }
        }
        setCourseOptions(
          [...seen].map(([id, label]) => ({ id, label })).sort((a, b) => a.label.localeCompare(b.label)),
        );
      })
      .catch(() => setCourseOptions([]));
  }, [offeringsPath]);

  useEffect(() => {
    api<AiStatus>("/ai/status").then(setStatus).catch(() => setStatus(null));
  }, []);

  function topicList(): string[] {
    return topics.split(",").map((t) => t.trim()).filter(Boolean);
  }

  async function generate(n: number) {
    const body = {
      ...(mixed ? { mix: mixParts } : { question_type: questionType, count: n }),
      ...(useSplit ? { difficulty_split: Object.fromEntries(DIFFICULTIES.map((d) => [d, Number(split[d])])) } : {}),
      difficulty,
      subject: subject.trim() || null,
      grade: grade.trim() || null,
      topics: topicList(),
      ...(courseId ? { course_id: Number(courseId) } : {}),
      ...(courseId && outcomes.length > 0 && coIds.length < outcomes.length ? { co_ids: coIds } : {}),
      instructions: instructions.trim() || null,
      ...(doc
        ? { document_id: doc.id, ...(sectionIds.length < doc.sections.length ? { section_ids: sectionIds } : {}) }
        : {}),
      idempotency_key: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    };
    const job = await api<Job>(endpoint, { method: "POST", body });
    onJob(job);
    if (job.status === "failed") {
      setError(job.error ?? "Generation failed.");
      toast.push("AI generation failed.", "error");
    } else if (job.stored_count === 0) {
      toast.push("No usable questions were produced — see the job details.", "info");
    } else {
      toast.push(`Generated ${job.stored_count} candidate${job.stored_count === 1 ? "" : "s"}.`, "success");
    }
  }

  async function run(task: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await task();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Generation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setOffer(null);
    const problem = requestProblem();
    if (problem) {
      setError(problem);
      return;
    }
    await run(async () => {
      if (libraryBase && subject.trim() && !mixed && !doc) {
        // Library first: reuse approved shared questions before calling the AI.
        const found = await api<LibraryOffer>(`${libraryBase}/matches`, {
          method: "POST",
          body: {
            subject: subject.trim(),
            question_type: questionType,
            difficulty,
            grade: grade.trim() || null,
            topics: topicList(),
            count,
          },
        });
        if (found.available > 0) {
          setOffer(found);
          return;
        }
      }
      await generate(count);
    });
  }

  async function useLibrary(generateRest: boolean) {
    if (!offer || !libraryBase) return;
    const picked = offer.questions;
    const rest = Math.max(0, count - picked.length);
    await run(async () => {
      const res = await api<{ adopted: number; already_adopted: number }>(`${libraryBase}/adopt`, {
        method: "POST",
        body: { version_ids: picked.map((q) => q.version_id) },
      });
      onReused?.(res.adopted);
      toast.push(`Added ${picked.length} question${picked.length === 1 ? "" : "s"} from the shared library — no AI used.`, "success");
      setOffer(null);
      if (generateRest && rest > 0) await generate(rest);
    });
  }

  async function generateAllAnyway() {
    setOffer(null);
    await run(() => generate(count));
  }

  return (
    <Card pad={false}>
      <CardHeader title={global ? "Generate global candidates" : "Generate candidates"} action={<Icon.Sparkles size={18} />} />
      <form className="card-pad stack gap-4" onSubmit={submit}>
        <div className="row gap-4 wrap">
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={mixed} onChange={(e) => setMixed(e.target.checked)} /> Mix several question types
          </label>
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={useSplit} onChange={(e) => setUseSplit(e.target.checked)} /> Split by difficulty
          </label>
        </div>
        {mixed ? (
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="text-sm strong">How many of each type</legend>
            <div className="row gap-3 wrap">
              {TYPE_OPTIONS.map((t) => (
                <Field key={t.value} label={t.label} htmlFor={`mix-${t.value}`}>
                  <Input
                    id={`mix-${t.value}`}
                    type="number"
                    min={0}
                    max={MAX_COUNT}
                    value={mixCounts[t.value]}
                    onChange={(e) => setMixCounts({ ...mixCounts, [t.value]: e.target.value })}
                    style={{ width: 100 }}
                  />
                </Field>
              ))}
            </div>
            <span className="muted text-sm" data-testid="mix-total">
              Total: {mixTotal} of up to {MAX_COUNT} questions
            </span>
          </fieldset>
        ) : (
          <div className="row gap-3 wrap">
            <Field label="Question type">
              <Select value={questionType} onChange={(e) => setQuestionType(e.target.value)} aria-label="Question type">
                {TYPE_OPTIONS.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Count" hint={`1–${MAX_COUNT}`}>
              <Input type="number" min={1} max={MAX_COUNT} value={count} onChange={(e) => setCount(Math.min(MAX_COUNT, Math.max(1, Number(e.target.value) || 1)))} aria-label="Count" style={{ width: 100 }} />
            </Field>
            {!useSplit && (
              <Field label="Difficulty">
                <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label="Difficulty">
                  <option value="easy">Easy</option>
                  <option value="medium">Medium</option>
                  <option value="hard">Hard</option>
                </Select>
              </Field>
            )}
          </div>
        )}
        {useSplit && (
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="text-sm strong">Difficulty split (%)</legend>
            <div className="row gap-3 wrap">
              {DIFFICULTIES.map((d) => (
                <Field key={d} label={`${cap(d)} %`} htmlFor={`split-${d}`}>
                  <Input
                    id={`split-${d}`}
                    inputMode="numeric"
                    value={split[d]}
                    onChange={(e) => setSplit({ ...split, [d]: e.target.value })}
                    style={{ width: 90 }}
                  />
                </Field>
              ))}
            </div>
            <span className="muted text-sm">Total: {splitTotal}% (must be 100%)</span>
          </fieldset>
        )}
        {mixed && !useSplit && (
          <Field label="Difficulty">
            <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label="Difficulty">
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </Select>
          </Field>
        )}
        <div className="row gap-3 wrap">
          <Field label="Subject (optional)">
            <Input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="e.g. Physics" aria-label="Subject" />
          </Field>
          <Field label="Level (optional)">
            <Input value={grade} onChange={(e) => setGrade(e.target.value)} placeholder="e.g. 2nd year UG" aria-label="Level" />
          </Field>
        </div>
        {courseOptions.length > 0 && (
          <Field label="Course (optional)" hint="Questions are tagged with this course. Leave the subject empty to use the course name.">
            <Select value={courseId} onChange={(e) => setCourseId(e.target.value)} aria-label="Course">
              <option value="">No course</option>
              {courseOptions.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          </Field>
        )}
        {outcomes.length > 0 && (
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="text-sm strong">Course outcomes</legend>
            <p className="muted text-sm" style={{ margin: 0 }}>
              Each question gets one of the ticked outcomes and a Bloom&apos;s level. Reviewers can change either.
            </p>
            {outcomes.map((o) => (
              <label key={o.id} className="row gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={coIds.includes(o.id)}
                  onChange={() => setCoIds((ids) => (ids.includes(o.id) ? ids.filter((i) => i !== o.id) : [...ids, o.id]))}
                />
                {o.code}: {o.description}
              </label>
            ))}
          </fieldset>
        )}
        {courseId && readySyllabi.length > 0 && (
          <Field label="Syllabus (optional)" hint="Questions are written only from the chosen pages or sections, and each notes which one it came from.">
            <Select value={docId} onChange={(e) => chooseDoc(e.target.value)} aria-label="Syllabus">
              <option value="">Do not use a syllabus</option>
              {readySyllabi.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                </option>
              ))}
            </Select>
          </Field>
        )}
        {doc && (
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="text-sm strong">Pages and sections</legend>
            {doc.total_chars > maxChars && (
              <p className="muted text-sm" style={{ margin: 0 }}>
                This syllabus is too long to send at once. Tick pages or sections that add up to {maxChars.toLocaleString("en-IN")} characters or less.
              </p>
            )}
            <div className="stack gap-1" style={{ maxHeight: 260, overflowY: "auto" }}>
              {doc.sections.map((s) => (
                <label key={s.id} className="row gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={sectionIds.includes(s.id)}
                    onChange={() => setSectionIds((ids) => (ids.includes(s.id) ? ids.filter((i) => i !== s.id) : [...ids, s.id]))}
                  />
                  <span>
                    {s.label} <span className="muted">({s.char_count.toLocaleString("en-IN")} characters)</span>
                  </span>
                </label>
              ))}
            </div>
            <p className={chosenChars > maxChars ? "text-sm" : "muted text-sm"} style={{ margin: 0, ...(chosenChars > maxChars ? { color: "var(--danger-700)" } : {}) }} data-testid="syllabus-chars" aria-live="polite">
              Selected: {chosenChars.toLocaleString("en-IN")} of {maxChars.toLocaleString("en-IN")} characters
            </p>
          </fieldset>
        )}
        <Field label="Topics (optional)" hint="Comma-separated.">
          <Input value={topics} onChange={(e) => setTopics(e.target.value)} placeholder="Kinematics, Newton's laws" aria-label="Topics" />
        </Field>
        <Field
          label="Instructions (optional)"
          htmlFor="ai-instructions"
          hint={`${instructions.length}/${MAX_INSTRUCTIONS} characters. Style and focus only; never include student names or roll numbers.`}
        >
          <Textarea
            id="ai-instructions"
            rows={3}
            maxLength={MAX_INSTRUCTIONS}
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            placeholder="e.g. application-based, with short scenarios"
          />
        </Field>
        {status && status.provider === "mock" && (
          <Alert tone="warning">
            Demo mode: the built-in <strong>mock</strong> generator is active, so questions are placeholders. Set{" "}
            <code>AI_PROVIDER=nvidia</code> and <code>NVIDIA_API_KEY</code> in <code>backend/.env</code> and restart the backend to use real AI.
          </Alert>
        )}
        {status && status.provider !== "mock" && !status.configured && (
          <Alert tone="error">
            The AI provider is <strong>{status.provider}</strong> but no API key is configured on the server.
          </Alert>
        )}
        {status && status.provider !== "mock" && status.configured && (
          <p className="muted text-sm row gap-2">
            <Icon.Sparkles size={14} /> Using <strong className="strong">{status.provider}</strong> · <span className="mono">{status.model}</span>
            {count > 10 && <> — large pools take a minute or more.</>}
          </p>
        )}
        <Alert tone="info">
          Candidates are validated, de-duplicated and stored as <strong>in&nbsp;review</strong>. No student
          data is sent to the provider. Nothing is generated during a live exam.
        </Alert>
        {libraryBase && !subject.trim() && (
          <p className="muted text-sm">
            Tip: enter a subject to check the shared library first — reusing approved questions saves AI usage.
          </p>
        )}
        {offer && (
          <LibraryOfferPanel
            offer={offer}
            count={count}
            busy={busy}
            onUse={useLibrary}
            onGenerateAll={generateAllAnyway}
          />
        )}
        {error && <Alert tone="error">{error}</Alert>}
        {!offer && (
          <div>
            <Button type="submit" icon={<Icon.Sparkles size={16} />} loading={busy}>
              {libraryBase && subject.trim() && !mixed && !doc ? "Check library & generate" : "Generate"}
            </Button>
          </div>
        )}
      </form>
    </Card>
  );
}

function LibraryOfferPanel({
  offer,
  count,
  busy,
  onUse,
  onGenerateAll,
}: {
  offer: LibraryOffer;
  count: number;
  busy: boolean;
  onUse: (generateRest: boolean) => void;
  onGenerateAll: () => void;
}) {
  const k = offer.questions.length;
  const rest = Math.max(0, count - k);
  return (
    <div className="stack gap-3" role="region" aria-label="Shared library matches">
      <Alert tone="success">
        <strong>{offer.available}</strong> approved question{offer.available === 1 ? "" : "s"} for this subject already
        exist in the shared library.{" "}
        {rest === 0
          ? `All ${count} can come from the library — no AI generation needed.`
          : `Use ${k} from the library and generate only ${rest} with AI.`}
        {offer.already_adopted > 0 && ` (${offer.already_adopted} matching question${offer.already_adopted === 1 ? " is" : "s are"} already in your pool.)`}
      </Alert>
      <ul className="text-sm muted" style={{ margin: 0, paddingLeft: "1.2em" }}>
        {offer.questions.slice(0, 5).map((q) => (
          <li key={q.version_id}><MathText text={q.text} /></li>
        ))}
        {k > 5 && <li>…and {k - 5} more</li>}
      </ul>
      <div className="row gap-2 wrap">
        <Button type="button" icon={<Icon.Layers size={16} />} loading={busy} onClick={() => onUse(true)}>
          {rest === 0 ? `Use ${k} from library` : `Use ${k} + generate ${rest}`}
        </Button>
        {rest > 0 && (
          <Button type="button" variant="secondary" disabled={busy} onClick={() => onUse(false)}>
            Use {k} only
          </Button>
        )}
        <Button type="button" variant="ghost" disabled={busy} onClick={onGenerateAll}>
          Generate all {count} with AI
        </Button>
      </div>
    </div>
  );
}

export function JobResult({ job, reviewHref }: { job: Job; reviewHref: string }) {
  return (
    <Card pad={false}>
      <CardHeader title={`Generation job #${job.id}`} action={<StatusBadge status={job.status} />} />
      <div className="card-pad stack gap-4">
        <div className="grid grid-stats">
          <Stat label="Stored" value={job.stored_count} icon={<Icon.CheckCircle size={18} />} />
          <Stat label="Duplicates" value={job.duplicate_count} icon={<Icon.Layers size={18} />} />
          <Stat label="Rejected" value={job.rejected_count} icon={<Icon.AlertCircle size={18} />} />
          <Stat label="Requested" value={job.requested_count} icon={<Icon.Sparkles size={18} />} />
        </div>
        {job.breakdown && (Object.keys(job.breakdown.by_type).length > 1 || Object.keys(job.breakdown.by_difficulty).length > 1) && (
          <p className="text-sm" data-testid="job-breakdown">
            By type:{" "}
            {Object.entries(job.breakdown.by_type)
              .map(([t, n]) => `${n} ${TYPE_OPTIONS.find((o) => o.value === t)?.label.toLowerCase() ?? t}`)
              .join(", ")}
            {" · "}By difficulty:{" "}
            {DIFFICULTIES.filter((d) => job.breakdown?.by_difficulty[d])
              .map((d) => `${job.breakdown?.by_difficulty[d]} ${d}`)
              .join(", ")}
          </p>
        )}
        {job.breakdown && (Object.keys(job.breakdown.by_co ?? {}).length > 0 || Object.keys(job.breakdown.by_bloom ?? {}).length > 0) && (
          <p className="text-sm" data-testid="job-tags">
            {Object.keys(job.breakdown.by_co ?? {}).length > 0 && (
              <>
                By outcome:{" "}
                {Object.entries(job.breakdown.by_co ?? {})
                  .sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }))
                  .map(([code, n]) => `${n} ${code}`)
                  .join(", ")}
                {" · "}
              </>
            )}
            By Bloom&apos;s level:{" "}
            {BLOOM_LEVELS.filter((b) => job.breakdown?.by_bloom?.[b.value])
              .map((b) => `${job.breakdown?.by_bloom?.[b.value]} ${b.label}`)
              .join(", ")}
          </p>
        )}
        {job.breakdown && Object.keys(job.breakdown.by_source ?? {}).length > 0 && (
          <p className="text-sm" data-testid="job-sources">
            By syllabus section:{" "}
            {Object.entries(job.breakdown.by_source ?? {})
              .map(([label, n]) => `${n} from ${label}`)
              .join(", ")}
          </p>
        )}
        <p className="muted text-sm">
          Provider: <strong className="strong">{job.provider}</strong>
          {job.model ? ` · ${job.model}` : ""}
        </p>
        {job.error && <Alert tone="error">{job.error}</Alert>}
        {job.stored_count > 0 && reviewHref !== "#" && (
          <div>
            <Link href={reviewHref} className="btn btn-secondary btn-sm">
              Review new candidates <Icon.ArrowRight size={16} />
            </Link>
          </div>
        )}
      </div>
    </Card>
  );
}
