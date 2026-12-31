"use client";

import type { SyllabusList } from "@/lib/syllabus";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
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
  Textarea,
  useToast,
} from "./ui";
import { tr } from "@/lib/i18n";

type AiStatus = { provider: string; model: string; configured: boolean; source?: "college" | "platform" | "server"; };

/** Max pool size per request — mirrors the backend's AI_MAX_POOL_SIZE default. */
const MAX_COUNT = 50;
/** US-136: for whole chapters, which are sent part by part. */
const MAX_CHAPTER_COUNT = 200;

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
  /** US-119: where the request is. `ahead` only while it waits. */
  done_count?: number;
  ahead?: number | null;
  partial?: boolean;
  /** US-136: a request for whole chapters; its finished parts are kept. */
  parts_done?: number | null;
  parts_total?: number | null;
  cancelling?: boolean;
  can_cancel?: boolean;
  can_retry?: boolean;
  subject?: string | null;
  for_practice?: boolean;
  mine?: boolean;
  requested_by_name?: string | null;
  created_at?: string | null;
};

const TYPE_OPTIONS: { value: string; label: string }[] = [
  { value: "single_mcq", get label() {
    return tr("aiGenerate.singleChoice");
  } },
  { value: "multi_mcq", get label() {
    return tr("aiGenerate.multiSelect");
  } },
  { value: "true_false", get label() {
    return tr("aiGenerate.trueFalse");
  } },
  { value: "numerical", get label() {
    return tr("aiGenerate.numerical");
  } },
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
  onTried,
  offeringsPath,
  institutionId,
}: {
  endpoint: string;
  global?: boolean;
  onJob: (job: Job) => void;
  libraryBase?: string;
  onReused?: (count: number) => void;
  /** After every attempt to send a request, also a failed one. */
  onTried?: () => void;
  /** US-39: offerings endpoint for the optional course picker (college generation only). */
  offeringsPath?: string;
  /** US-59: the college whose AI key applies; omit for the global library. */
  institutionId?: number | null;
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
    setChapterIds(null);
    setCount((n) => Math.min(MAX_COUNT, n));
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
  // US-136: whole chapters instead of chosen pages; null = off.
  const [chapterIds, setChapterIds] = useState<number[] | null>(null);
  const maxCount = chapterIds ? MAX_CHAPTER_COUNT : MAX_COUNT;
  const partlyRead = readySyllabi.filter((d) => chapterIds?.includes(d.id) && (d.unread_pages?.length ?? 0) > 0);
  function toggleChapters(on: boolean) {
    setDocId("");
    setSectionIds([]);
    setChapterIds(on ? [] : null);
    setCount((n) => (on ? 100 : Math.min(MAX_COUNT, n)));
  }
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
  // US-133: kept for practice, so never hard.
  const [forPractice, setForPractice] = useState(false);
  const levels = DIFFICULTIES.filter((d) => !forPractice || d !== "hard");
  function changePractice(on: boolean) {
    setForPractice(on);
    if (!on) return;
    if (difficulty === "hard") setDifficulty("medium");
    if (Number(split.hard) !== 0) setSplit({ easy: "50", medium: "50", hard: "0" });
  }

  const mixParts = TYPE_OPTIONS.map((t) => ({ question_type: t.value, count: Math.max(0, Math.floor(Number(mixCounts[t.value]) || 0)) })).filter(
    (p) => p.count > 0,
  );
  const mixTotal = mixParts.reduce((a, p) => a + p.count, 0);
  const splitTotal = levels.reduce((a, d) => a + (Number(split[d]) || 0), 0);

  function requestProblem(): string | null {
    if (mixed && mixTotal === 0) return tr("aiGenerate.chooseAQuestionTypeAnd");
    if (mixed && mixTotal > maxCount) return tr("chapterAi.tooMany", { n: maxCount });
    if (useSplit) {
      const bad = levels.some((d) => !/^\d{1,3}$/.test(split[d].trim()) || Number(split[d]) > 100);
      if (bad || splitTotal !== 100) return tr("aiGenerate.theDifficultySplitMustAdd");
    }
    if (outcomes.length > 0 && coIds.length === 0) return tr("aiGenerate.tickAtLeastOneCourse");
    if (chapterIds?.length === 0) return tr("chapterAi.tickOne");
    if (doc && sectionIds.length === 0) return tr("aiGenerate.tickThePagesOrSections");
    if (doc && chosenChars > maxChars)
      return tr("aiGenerate.choosePagesOrSectionsThat", { v: maxChars.toLocaleString("en-IN") });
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
    api<AiStatus>(institutionId ? `/ai/status?institution_id=${institutionId}` : "/ai/status")
      .then(setStatus)
      .catch(() => setStatus(null));
  }, [institutionId]);

  // The library knows subjects, not mixes, pages or practice questions.
  const libraryFirst = !!libraryBase && !!subject.trim() && !mixed && !doc && !chapterIds && !forPractice;

  const unanswered = useRef<{ asked: string; key: string } | null>(null);

  function topicList(): string[] {
    return topics.split(",").map((t) => t.trim()).filter(Boolean);
  }

  async function generate(n: number) {
    const body = {
      ...(mixed ? { mix: mixParts } : { question_type: questionType, count: n }),
      ...(useSplit ? { difficulty_split: Object.fromEntries(DIFFICULTIES.map((d) => [d, levels.includes(d) ? Number(split[d]) : 0])) } : {}),
      ...(forPractice ? { for_practice: true } : {}),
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
      ...(chapterIds ? { document_ids: chapterIds } : {}),
    };
    // Whether a request arrived is unknown after a lost connection. The same
    // request then keeps its key, so the server makes and charges it once.
    const asked = JSON.stringify(body);
    if (unanswered.current?.asked !== asked)
      unanswered.current = { asked, key: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}` };
    let job: Job;
    try {
      job = await api<Job>(endpoint, { method: "POST", body: { ...body, idempotency_key: unanswered.current.key } });
    } catch (err) {
      if (err instanceof ApiError && err.status >= 400 && err.status < 500) unanswered.current = null; // refused
      throw err;
    }
    unanswered.current = null;
    onJob(job);
    toast.push(tr("aiJobs.inQueue"), "success");
  }

  async function run(task: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await task();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("aiGenerate.generationFailed"));
    } finally {
      setBusy(false);
      onTried?.(); // also after a lost connection: the request may have arrived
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
      if (libraryFirst) {
        // Reuse approved shared questions before calling the AI.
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
        body: { version_ids: picked.map((q) => q.version_id), ...(courseId ? { course_id: Number(courseId) } : {}) },
      });
      onReused?.(res.adopted);
      toast.push(tr("aiGenerate.addedQuestionFromTheShared", { length: picked.length }), "success");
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
      <CardHeader title={global ? tr("aiGenerate.generateGlobalCandidates") : tr("aiGenerate.generateCandidates")} action={<Icon.Sparkles size={18} />} />
      <form className="card-pad stack gap-4" onSubmit={submit}>
        <div className="row gap-4 wrap">
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={mixed} onChange={(e) => setMixed(e.target.checked)} />{" "}{tr("aiGenerate.mixSeveralQuestionTypes")}
          </label>
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={useSplit} onChange={(e) => setUseSplit(e.target.checked)} />{" "}{tr("aiGenerate.splitByDifficulty")}
          </label>
          {!global && (
            <label className="row gap-2 text-sm">
              <input type="checkbox" checked={forPractice} onChange={(e) => changePractice(e.target.checked)} />{" "}{tr("practice.keep")}
            </label>
          )}
        </div>
        {forPractice && <Alert tone="info">{tr("practice.keepHint")}</Alert>}
        {mixed ? (
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="text-sm strong">{tr("aiGenerate.howManyOfEachType")}</legend>
            <div className="row gap-3 wrap">
              {TYPE_OPTIONS.map((t) => (
                <Field key={t.value} label={t.label} htmlFor={`mix-${t.value}`}>
                  <Input
                    id={`mix-${t.value}`}
                    type="number"
                    min={0}
                    max={maxCount}
                    value={mixCounts[t.value]}
                    onChange={(e) => setMixCounts({ ...mixCounts, [t.value]: e.target.value })}
                    style={{ width: 100 }}
                  />
                </Field>
              ))}
            </div>
            <span className="muted text-sm" data-testid="mix-total">
              {tr("aiGenerate.totalOfUpToQuestions", { mixTotal, MAX_COUNT: maxCount })}
            </span>
          </fieldset>
        ) : (
          <div className="row gap-3 wrap">
            <Field label={tr("aiGenerate.questionType")}>
              <Select value={questionType} onChange={(e) => setQuestionType(e.target.value)} aria-label={tr("aiGenerate.questionType")}>
                {TYPE_OPTIONS.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={tr("aiGenerate.count")} hint={`1–${maxCount}`}>
              <Input type="number" min={1} max={maxCount} value={count} onChange={(e) => setCount(Math.min(maxCount, Math.max(1, Number(e.target.value) || 1)))} aria-label={tr("aiGenerate.count")} style={{ width: 100 }} />
            </Field>
            {!useSplit && (
              <Field label={tr("aiGenerate.difficulty")}>
                <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label={tr("aiGenerate.difficulty")}>
                  <option value="easy">{tr("aiGenerate.easy")}</option>
                  <option value="medium">{tr("aiGenerate.medium")}</option>
                  {!forPractice && <option value="hard">{tr("aiGenerate.hard")}</option>}
                </Select>
              </Field>
            )}
          </div>
        )}
        {useSplit && (
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="text-sm strong">{tr("aiGenerate.difficultySplit")}</legend>
            <div className="row gap-3 wrap">
              {levels.map((d) => (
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
            <span className="muted text-sm">{tr("aiGenerate.totalMustBe100", { splitTotal })}</span>
          </fieldset>
        )}
        {mixed && !useSplit && (
          <Field label={tr("aiGenerate.difficulty")}>
            <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label={tr("aiGenerate.difficulty")}>
              <option value="easy">{tr("aiGenerate.easy")}</option>
              <option value="medium">{tr("aiGenerate.medium")}</option>
              {!forPractice && <option value="hard">{tr("aiGenerate.hard")}</option>}
            </Select>
          </Field>
        )}
        <div className="row gap-3 wrap">
          <Field label={tr("aiGenerate.subjectOptional")}>
            <Input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder={tr("aiGenerate.eGPhysics")} aria-label={tr("aiGenerate.subject")} />
          </Field>
          <Field label={tr("aiGenerate.levelOptional")}>
            <Input value={grade} onChange={(e) => setGrade(e.target.value)} placeholder={tr("aiGenerate.eG2ndYearUg")} aria-label={tr("aiGenerate.level")} />
          </Field>
        </div>
        {courseOptions.length > 0 && (
          <Field label={tr("aiGenerate.courseOptional")} hint={tr("aiGenerate.questionsAreTaggedWithThis")}>
            <Select value={courseId} onChange={(e) => setCourseId(e.target.value)} aria-label={tr("aiGenerate.course")}>
              <option value="">{tr("aiGenerate.noCourse")}</option>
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
            <legend className="text-sm strong">{tr("aiGenerate.courseOutcomes")}</legend>
            <p className="muted text-sm" style={{ margin: 0 }}>
              {tr("aiGenerate.eachQuestionGetsOneOf")}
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
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={chapterIds !== null} onChange={(e) => toggleChapters(e.target.checked)} />{" "}{tr("chapterAi.use")}
          </label>
        )}
        {chapterIds && (
          <fieldset className="stack gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="text-sm strong">{tr("chapterAi.chapters")}</legend>
            <p className="muted text-sm" style={{ margin: 0 }}>{tr("chapterAi.hint", { n: MAX_CHAPTER_COUNT })}</p>
            {readySyllabi.map((d) => (
              <label key={d.id} className="row gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={chapterIds.includes(d.id)}
                  onChange={() => setChapterIds((ids) => (ids?.includes(d.id) ? ids.filter((i) => i !== d.id) : [...(ids ?? []), d.id]))}
                />
                <span className="break-any">{d.title}</span>
              </label>
            ))}
            {partlyRead.length > 0 && (
              <Alert tone="warning">{tr("chapterAi.unread", { titles: partlyRead.map((d) => d.title).join(", ") })}</Alert>
            )}
          </fieldset>
        )}
        {courseId && readySyllabi.length > 0 && !chapterIds && (
          <Field label={tr("aiGenerate.syllabusOptional")} hint={tr("aiGenerate.questionsAreWrittenOnlyFrom")}>
            <Select value={docId} onChange={(e) => chooseDoc(e.target.value)} aria-label={tr("aiGenerate.syllabus")}>
              <option value="">{tr("aiGenerate.doNotUseASyllabus")}</option>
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
            <legend className="text-sm strong">{tr("aiGenerate.pagesAndSections")}</legend>
            {doc.total_chars > maxChars && (
              <p className="muted text-sm" style={{ margin: 0 }}>
                {tr("aiGenerate.thisSyllabusIsTooLong", { maxChars: maxChars.toLocaleString("en-IN") })}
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
                    {s.label} <span className="muted">{tr("aiGenerate.characters", { char_count: s.char_count.toLocaleString("en-IN") })}</span>
                  </span>
                </label>
              ))}
            </div>
            <p className={chosenChars > maxChars ? "text-sm" : "muted text-sm"} style={{ margin: 0, ...(chosenChars > maxChars ? { color: "var(--danger-700)" } : {}) }} data-testid="syllabus-chars" aria-live="polite">
              {tr("aiGenerate.selectedOfCharacters", { chosenChars: chosenChars.toLocaleString("en-IN"), maxChars: maxChars.toLocaleString("en-IN") })}
            </p>
          </fieldset>
        )}
        <Field label={tr("aiGenerate.topicsOptional")} hint={tr("aiGenerate.commaSeparated")}>
          <Input value={topics} onChange={(e) => setTopics(e.target.value)} placeholder={tr("aiGenerate.kinematicsNewtonsLaws")} aria-label={tr("aiGenerate.topics")} />
        </Field>
        <Field
          label={tr("aiGenerate.instructionsOptional")}
          htmlFor="ai-instructions"
          hint={tr("aiGenerate.charactersStyleAndFocusOnly", { length: instructions.length, MAX_INSTRUCTIONS })}
        >
          <Textarea
            id="ai-instructions"
            rows={3}
            maxLength={MAX_INSTRUCTIONS}
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            placeholder={tr("aiGenerate.eGApplicationBasedWith")}
          />
        </Field>
        {status && status.provider === "mock" && (
          <Alert tone="warning">
            {tr("aiGenerate.demoModeTheBuiltIn")}{" "}<strong>{tr("aiGenerate.mock")}</strong>{" "}{tr("aiGenerate.generatorIsActiveSoQuestions")}
          </Alert>
        )}
        {status && status.provider !== "mock" && !status.configured && (
          <Alert tone="error">
            {tr("aiGenerate.theAiProviderIs")}{" "}<strong>{status.provider}</strong>{" "}{tr("aiGenerate.butNoApiKeyIs")}
          </Alert>
        )}
        {status && status.provider !== "mock" && status.configured && (
          <p className="muted text-sm row gap-2">
            <Icon.Sparkles size={14} />{" "}{tr("aiGenerate.using")}{" "}<strong className="strong">{status.provider}</strong> · <span className="mono">{status.model}</span>
            {status.source === "college" && <> · {tr("aiGenerate.collegeKey")}</>}
            {count > 10 && <>{" "}{tr("aiGenerate.largePoolsTakeAMinute")}</>}
          </p>
        )}
        <Alert tone="info">
          {tr("aiGenerate.candidatesAreValidatedDeDuplicated")}{" "}<strong>{tr("aiGenerate.inReview")}</strong>{tr("aiGenerate.noStudentDataIsSent")}
        </Alert>
        {libraryBase && !subject.trim() && (
          <p className="muted text-sm">
            {tr("aiGenerate.tipEnterASubjectTo")}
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
              {libraryFirst ? tr("aiGenerate.checkLibraryGenerate") : tr("aiGenerate.generate")}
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
    <div className="stack gap-3" role="region" aria-label={tr("aiGenerate.sharedLibraryMatches")}>
      <Alert tone="success">
        {tr("aiGenerate.approvedQuestionForThisSubject", { n: offer.available })}{" "}
        {rest === 0
          ? tr("aiGenerate.allCanComeFromThe", { count })
          : tr("aiGenerate.useFromTheLibraryAnd", { k, rest })}
        {offer.already_adopted > 0 && tr("aiGenerate.matchingQuestionAlreadyInYour", { already_adopted: offer.already_adopted })}
      </Alert>
      <ul className="text-sm muted" style={{ margin: 0, paddingLeft: "1.2em" }}>
        {offer.questions.slice(0, 5).map((q) => (
          <li key={q.version_id}><MathText text={q.text} /></li>
        ))}
        {k > 5 && <li>{tr("aiGenerate.andMore", { v: k - 5 })}</li>}
      </ul>
      <div className="row gap-2 wrap">
        <Button type="button" icon={<Icon.Layers size={16} />} loading={busy} onClick={() => onUse(true)}>
          {rest === 0 ? tr("aiGenerate.useFromLibrary", { k }) : tr("aiGenerate.useGenerate", { k, rest })}
        </Button>
        {rest > 0 && (
          <Button type="button" variant="secondary" disabled={busy} onClick={() => onUse(false)}>
            {tr("aiGenerate.useOnly", { k })}
          </Button>
        )}
        <Button type="button" variant="ghost" disabled={busy} onClick={onGenerateAll}>
          {tr("aiGenerate.generateAllWithAi", { count })}
        </Button>
      </div>
    </div>
  );
}

/** What a finished request left, for the list of requests (AiJobs). */
export function JobDetails({ job }: { job: Job }) {
  return (
      <div className="stack gap-4" style={{ paddingTop: "var(--s-3)" }}>
        <div className="grid grid-stats">
          <Stat label={tr("aiGenerate.stored")} value={job.stored_count} icon={<Icon.CheckCircle size={18} />} />
          <Stat label={tr("aiGenerate.duplicates")} value={job.duplicate_count} icon={<Icon.Layers size={18} />} />
          <Stat label={tr("aiGenerate.rejected")} value={job.rejected_count} icon={<Icon.AlertCircle size={18} />} />
          <Stat label={tr("aiGenerate.requested")} value={job.requested_count} icon={<Icon.Sparkles size={18} />} />
        </div>
        {job.breakdown && (Object.keys(job.breakdown.by_type).length > 1 || Object.keys(job.breakdown.by_difficulty).length > 1) && (
          <p className="text-sm" data-testid="job-breakdown">
            {tr("aiGenerate.byTypeByDifficulty", { v: Object.entries(job.breakdown.by_type)
              .map(([t, n]) => `${n} ${TYPE_OPTIONS.find((o) => o.value === t)?.label.toLowerCase() ?? t}`)
              .join(", "), v2: DIFFICULTIES.filter((d) => job.breakdown?.by_difficulty[d])
              .map((d) => `${job.breakdown?.by_difficulty[d]} ${d}`)
              .join(", ") })}
          </p>
        )}
        {job.breakdown && (Object.keys(job.breakdown.by_co ?? {}).length > 0 || Object.keys(job.breakdown.by_bloom ?? {}).length > 0) && (
          <p className="text-sm" data-testid="job-tags">
            {Object.keys(job.breakdown.by_co ?? {}).length > 0 && (
              <>
                {tr("aiGenerate.byOutcome", { v: Object.entries(job.breakdown.by_co ?? {})
                  .sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }))
                  .map(([code, n]) => `${n} ${code}`)
                  .join(", ") })}{" "}
              </>
            )}
            {tr("aiGenerate.byBloomsLevel", { v: BLOOM_LEVELS.filter((b) => job.breakdown?.by_bloom?.[b.value])
              .map((b) => `${job.breakdown?.by_bloom?.[b.value]} ${b.label}`)
              .join(", ") })}
          </p>
        )}
        {job.breakdown && Object.keys(job.breakdown.by_source ?? {}).length > 0 && (
          <p className="text-sm" data-testid="job-sources">
            {tr("aiGenerate.bySyllabusSection", { v: Object.entries(job.breakdown.by_source ?? {})
              .map(([label, n]) => `${n} from ${label}`)
              .join(", ") })}
          </p>
        )}
        <p className="muted text-sm">
          {tr("aiGenerate.provider")}{" "}<strong className="strong">{job.provider}</strong>
          {job.model ? ` · ${job.model}` : ""}
        </p>
      </div>
  );
}
