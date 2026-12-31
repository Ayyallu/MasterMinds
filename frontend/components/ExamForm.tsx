"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { getAll } from "@/lib/paging";
import { Icon } from "./icons";
import { Alert, Badge, Button, Dialog, Field, Input, Select } from "./ui";
import { BLOOM_LEVELS, useOutcomes } from "@/lib/outcomes";
import { ExamQuestionPicker, type ChosenQuestion } from "./ExamQuestionPicker";
import { MathText } from "./MathText";
import { tr } from "@/lib/i18n";

type Rule = {
  count: number;
  type: string;
  difficulty: string;
  topic_id?: number | null;
  /** US-15: as written on the questions. */
  topic?: string;
  bloom_level?: string;
  co_id?: number | null;
};
type ExamOut = { id: number; title: string; status: string };
type Offering = {
  id: number;
  name: string;
  course_id?: number | null;
  course_code: string | null;
  term_name: string | null;
  registered_count: number;
  sections: { label: string }[];
};

export const EXAM_TYPES = ["CIA-1", "CIA-2", "Mid-semester", "End-semester", "Quiz", "Practical", "Practice", "Supplementary", "Skill test"];
/** US-106: practice tests never count, so their weightage is always 0. */
export const PRACTICE = "Practice";
/** US-130: gives a certificate to who passes, and never counts. */
const SKILL_TEST = "Skill test";
/** US-108: for students absent from, or below the pass mark in, a held exam. */
export const SUPPLEMENTARY = "Supplementary";
const HELD = ["closed", "results_pending", "published", "archived"];
type ExamRow = {
  id: number;
  title: string;
  status: string;
  exam_type: string | null;
  course_offering_id: number | null;
  original_exam_id: number | null;
  total_marks: number | null;
};

/** The draft fields the form can edit (a subset of the exam API's response). */
export type EditableExam = {
  id: number;
  title: string;
  class_group_id: number | null;
  course_offering_id: number | null;
  exam_type: string | null;
  weightage: number | null;
  original_exam_id?: number | null;
  pass_mark?: number | null;
  /** US-130: only for a skill test. */
  skill_name?: string | null;
  pass_percent?: number | null;
  duration_minutes: number;
  attempt_limit: number;
  late_entry_minutes?: number;
  randomize: boolean;
  negative_marking: boolean;
  result_release_rule: string;
  timezone: string;
  distribution: {
    count: number;
    type?: string | null;
    difficulty?: string | null;
    topic_id?: number | null;
    topic?: string | null;
    bloom_level?: string | null;
    co_id?: number | null;
    /** The outcome's code, kept with the rule by the server. */
    co_code?: string | null;
  }[];
  chosen_question_ids?: number[];
};

/** Create-exam dialog, or edit a draft when `initial` is given. */
export function ExamForm({
  institutionId,
  initial,
  onClose,
  onCreated,
}: {
  institutionId: number;
  initial?: EditableExam;
  onClose: () => void;
  onCreated: (exam: ExamOut) => void;
}) {
  const editing = Boolean(initial);
  const [title, setTitle] = useState(initial?.title ?? "");
  const [offerings, setOfferings] = useState<Offering[]>([]);
  const [offeringId, setOfferingId] = useState(initial?.course_offering_id ? String(initial.course_offering_id) : "");
  const [offeringsLoading, setOfferingsLoading] = useState(true);
  const [examType, setExamType] = useState(initial?.exam_type ?? "");
  const [weightage, setWeightage] = useState(initial?.weightage != null ? String(initial.weightage) : "");
  const [originalId, setOriginalId] = useState(initial?.original_exam_id ? String(initial.original_exam_id) : "");
  const [passMark, setPassMark] = useState(initial?.pass_mark != null ? String(initial.pass_mark) : "");
  const [skill, setSkill] = useState(initial?.skill_name ?? "");
  const [passPercent, setPassPercent] = useState(initial?.pass_percent != null ? String(initial.pass_percent) : "");
  const skillTest = examType === SKILL_TEST;
  const neverCounts = examType === PRACTICE || skillTest;
  const [exams, setExams] = useState<ExamRow[] | null>(null);
  const supplementary = examType === SUPPLEMENTARY;
  const [duration, setDuration] = useState(initial?.duration_minutes ?? 60);
  const [attemptLimit, setAttemptLimit] = useState(initial?.attempt_limit ?? 1);
  const [lateEntry, setLateEntry] = useState(initial?.late_entry_minutes ?? 0);
  const [randomize, setRandomize] = useState(initial?.randomize ?? true);
  const [negative, setNegative] = useState(initial?.negative_marking ?? false);
  const [release, setRelease] = useState(initial?.result_release_rule ?? "manual");
  const [rules, setRules] = useState<Rule[]>(
    initial?.distribution?.length
      ? initial.distribution.map((r) => ({
          count: r.count,
          type: r.type ?? "",
          difficulty: r.difficulty ?? "",
          topic_id: r.topic_id ?? null,
          topic: r.topic ?? "",
          bloom_level: r.bloom_level ?? "",
          co_id: r.co_id ?? null,
        }))
      : initial?.chosen_question_ids?.length
        ? []
        : [{ count: 10, type: "", difficulty: "" }],
  );
  const [rulesTouched, setRulesTouched] = useState(editing);
  // US-115: questions chosen by hand; null while (or when) they could not be loaded.
  const chosenBefore = initial?.chosen_question_ids?.length ?? 0;
  const [chosen, setChosen] = useState<ChosenQuestion[] | null>(chosenBefore ? null : []);
  const [picking, setPicking] = useState(false);
  // US-42: rules can ask for a Course Outcome of the offering's course.
  const courseId = offerings.find((o) => String(o.id) === offeringId)?.course_id ?? null;
  const outcomeList = useOutcomes(institutionId, courseId);
  const courseOutcomes = outcomeList.data?.outcomes ?? [];
  useEffect(() => {
    if (!outcomeList.data) return;
    const ids = new Set(outcomeList.data.outcomes.map((o) => o.id));
    setRules((p) => (p.some((r) => r.co_id && !ids.has(r.co_id)) ? p.map((r) => (r.co_id && !ids.has(r.co_id) ? { ...r, co_id: null } : r)) : p));
  }, [outcomeList.data]);
  // US-15: only suggestions, so the form works without them.
  const [topics, setTopics] = useState<{ name: string; questions: number }[]>([]);
  const forPractice = examType === PRACTICE;
  useEffect(() => {
    setTopics([]);
    if (!offeringId) return;
    let active = true;
    api<{ name: string; questions: number }[]>(`/institutions/${institutionId}/exams/topics?course_offering_id=${offeringId}&practice=${forPractice}`)
      .then((rows) => { if (active && Array.isArray(rows)) setTopics(rows); })
      .catch(() => undefined);
    return () => { active = false; };
  }, [institutionId, offeringId, forPractice]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    // Faculty get only the offerings they teach; admins get all.
    api<Offering[]>(`/institutions/${institutionId}/offerings`)
      .then((rows) => {
        if (!active) return;
        setOfferings(rows);
        if (rows.length === 1) setOfferingId((cur) => cur || String(rows[0].id));
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : tr("examForm.couldNotLoadCourseOfferings"));
      })
      .finally(() => { if (active) setOfferingsLoading(false); });
    return () => { active = false; };
  }, [institutionId]);

  const examId = initial?.id;
  useEffect(() => {
    if (!examId || !chosenBefore) return;
    let active = true;
    api<ChosenQuestion[]>(`/institutions/${institutionId}/exams/${examId}/preview`)
      .then((rows) => { if (active) setChosen(rows); })
      .catch((err) => { if (active) setError(err instanceof Error ? err.message : tr("examChoice.couldNotLoad")); });
    return () => { active = false; };
  }, [institutionId, examId, chosenBefore]);

  function changeRules(change: (p: Rule[]) => Rule[]) {
    setRulesTouched(true);
    setRules(change);
  }

  function chooseOffering(id: string) {
    const course = offerings.find((o) => String(o.id) === id)?.course_id ?? null;
    // Questions belong to one course.
    if (course !== courseId) setChosen([]);
    setOfferingId(id);
  }

  function takeChosen(list: ChosenQuestion[]) {
    setChosen(list);
    setPicking(false);
    // The rule that a new exam starts with was not asked for.
    if (list.length && !rulesTouched) setRules([]);
  }

  // US-108: the held, regular exams of the chosen offering can be supplemented
  // (never a practice test, US-106).
  useEffect(() => {
    if (!supplementary || exams) return;
    let active = true;
    getAll<ExamRow>(`/institutions/${institutionId}/exams`)
      .then((rows) => { if (active) setExams(rows); })
      .catch((err) => { if (active) setError(err instanceof Error ? err.message : tr("examForm.couldNotSaveTheExam")); });
    return () => { active = false; };
  }, [supplementary, exams, institutionId]);
  const originals = (exams ?? []).filter(
    (x) =>
      String(x.course_offering_id) === offeringId &&
      HELD.includes(x.status) &&
      x.exam_type !== SUPPLEMENTARY &&
      x.exam_type !== PRACTICE &&
      x.exam_type !== SKILL_TEST &&
      x.original_exam_id == null,
  );
  const original = originals.find((x) => String(x.id) === originalId);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!offeringId) {
      setError(tr("examForm.selectACourseOfferingBefore"));
      return;
    }
    if (!examType) {
      setError(tr("examForm.chooseAnExamType"));
      return;
    }
    const w = neverCounts ? 0 : Number(weightage);
    const pm = Number(passMark);
    if (supplementary) {
      if (!original) {
        setError(tr("examForm.chooseTheOriginalExam"));
        return;
      }
      const total = original.total_marks ?? 0;
      if (passMark.trim() === "" || !Number.isFinite(pm) || pm < 0 || pm > total) {
        setError(tr("examForm.enterAPassMarkBetween", { total }));
        return;
      }
    } else if ((!neverCounts && weightage.trim() === "") || !Number.isFinite(w) || w < 0 || w > 100) {
      setError(tr("examForm.enterAWeightageBetween0"));
      return;
    }
    const pp = Number(passPercent);
    if (skillTest && !skill.trim()) {
      setError(tr("examForm.nameTheSkill"));
      return;
    }
    if (skillTest && (passPercent.trim() === "" || !Number.isInteger(pp) || pp < 1 || pp > 100)) {
      setError(tr("examForm.enterAPassPercent"));
      return;
    }
    if (rules.length === 0 && chosen?.length === 0) {
      setError(tr("examChoice.chooseOrAddRule"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const distribution = rules.map((r) => ({
        count: r.count,
        ...(r.type ? { type: r.type } : {}),
        ...(r.difficulty ? { difficulty: r.difficulty } : {}),
        ...(r.topic_id ? { topic_id: r.topic_id } : {}),
        ...(r.topic?.trim() ? { topic: r.topic.trim() } : {}),
        ...(r.bloom_level ? { bloom_level: r.bloom_level } : {}),
        ...(r.co_id ? { co_id: r.co_id } : {}),
      }));
      const exam = await api<ExamOut>(`/institutions/${institutionId}/exams${editing ? `/${initial!.id}` : ""}`, {
        method: editing ? "PUT" : "POST",
        body: {
          title: title.trim(),
          course_offering_id: Number(offeringId),
          exam_type: examType,
          weightage: supplementary ? null : w,
          ...(supplementary ? { original_exam_id: Number(originalId), pass_mark: pm } : {}),
          ...(skillTest ? { skill_name: skill.trim(), pass_percent: pp } : {}),
          duration_minutes: duration,
          attempt_limit: attemptLimit,
          late_entry_minutes: lateEntry,
          randomize,
          negative_marking: negative,
          result_release_rule: release,
          // Omitted on create: the server uses the institution's time zone.
          ...(initial?.timezone ? { timezone: initial.timezone } : {}),
          distribution,
          // Left out when they could not be loaded: the server keeps them.
          ...(chosen && (editing || chosen.length) ? { chosen_question_ids: chosen.map((q) => q.question_id) } : {}),
        },
      });
      onCreated(exam);
    } catch (err) {
      setError(err instanceof Error ? err.message : editing ? tr("examForm.couldNotSaveTheExam") : tr("examForm.couldNotCreateExam"));
    } finally {
      setBusy(false);
    }
  }

  const byRule = rules.reduce((n, r) => n + (r.count || 0), 0);
  const chosenCount = chosen ? chosen.length : chosenBefore;
  const practised = (chosen ?? []).filter((q) => q.allowed_in_practice).length; // US-132
  const totalQuestions = byRule + chosenCount;
  const practice = examType === PRACTICE;

  // In place of the form, which keeps its entries, so that Escape closes only this.
  if (picking) {
    return (
      <ExamQuestionPicker
        institutionId={institutionId}
        offeringId={Number(offeringId)}
        examId={initial?.id}
        practice={practice}
        outcomes={courseOutcomes}
        chosen={chosen ?? []}
        onClose={() => setPicking(false)}
        onDone={takeChosen}
      />
    );
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={editing ? tr("examForm.editDraftExam") : tr("examForm.createExam")}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            {tr("examForm.cancel")}
          </Button>
          <Button type="submit" form="exam-form" loading={busy}>
            {editing ? tr("examForm.saveChanges") : tr("examForm.createDraft")}
          </Button>
        </>
      }
    >
      <form id="exam-form" className="stack gap-4" onSubmit={submit}>
        <Field label={tr("examForm.examTitle")}>
          <Input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder={tr("examForm.eGCs301Cia1")} aria-label={tr("examForm.examTitle")} />
        </Field>
        <Field label={tr("examForm.courseOffering")} hint={tr("examForm.allStudentsRegisteredInThe")}>
          <Select
            required
            value={offeringId}
            onChange={(e) => chooseOffering(e.target.value)}
            aria-label={tr("examForm.courseOffering")}
            disabled={offeringsLoading || offerings.length === 0}
          >
            <option value="">{offeringsLoading ? tr("examForm.loadingOfferings") : tr("examForm.selectACourseOffering")}</option>
            {offerings.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
                {o.sections.length ? ` · ${o.sections.map((s) => s.label).join(", ")}` : ""}
                {tr("examForm.student", { registered_count: o.registered_count })}
              </option>
            ))}
          </Select>
          {!offeringsLoading && offerings.length === 0 && (
            <p className="muted text-sm">{tr("examForm.noCourseOfferingsAreAvailable")}</p>
          )}
        </Field>

        <div className="row gap-3 wrap">
          <Field label={tr("examForm.examType")}>
            <Select
              required
              value={examType}
              onChange={(e) => {
                setExamType(e.target.value);
                if (e.target.value === PRACTICE) {
                  setWeightage("0");
                  // US-11 and US-133: practice tests use only the four objective types, never hard ones.
                  setRules((p) =>
                    p.map((r) => ({
                      ...r,
                      type: r.type === "short_answer" || r.type === "essay" ? "" : r.type,
                      difficulty: r.difficulty === "hard" ? "" : r.difficulty,
                    })),
                  );
                }
              }}
              aria-label={tr("examForm.examType")}
              style={{ width: 180 }}
            >
              <option value="">{tr("examForm.selectAType")}</option>
              {EXAM_TYPES.map((t) => (
                <option key={t} value={t}>{t}</option>
              ))}
            </Select>
          </Field>
          {!supplementary && (
            <Field label={tr("examForm.weightage")} hint={practice ? tr("examForm.practiceNeverCounts") : skillTest ? tr("examForm.skillNeverCounts") : tr("examForm.shareOfTheCoursesFinal")}>
              <Input
                type="number"
                min={0}
                max={100}
                step={0.01}
                value={neverCounts ? "0" : weightage}
                disabled={neverCounts}
                onChange={(e) => setWeightage(e.target.value)}
                aria-label={tr("examForm.weightage2")}
                style={{ width: 120 }}
              />
            </Field>
          )}
        </div>

        {skillTest && (
          <div className="row gap-3 wrap">
            <Field label={tr("examForm.skillName")} hint={tr("examForm.skillHint")}>
              <Input required maxLength={120} value={skill} onChange={(e) => setSkill(e.target.value)} aria-label={tr("examForm.skillName")} />
            </Field>
            <Field label={tr("examForm.passPercent")}>
              <Input type="number" min={1} max={100} step={1} value={passPercent} onChange={(e) => setPassPercent(e.target.value)} aria-label={tr("examForm.passPercent")} style={{ width: 120 }} />
            </Field>
          </div>
        )}

        {supplementary && (
          <div className="row gap-3 wrap">
            <Field label={tr("examForm.originalExam")} hint={tr("examForm.onlyStudentsAbsentOrBelow")}>
              <Select
                required
                value={originalId}
                onChange={(e) => setOriginalId(e.target.value)}
                aria-label={tr("examForm.originalExam")}
                disabled={!exams || originals.length === 0}
              >
                <option value="">{exams ? tr("examForm.selectAHeldExam") : tr("common.loading")}</option>
                {originals.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.exam_type ? `${x.exam_type} ` : ""}
                    {x.title}
                  </option>
                ))}
              </Select>
              {exams && originals.length === 0 && <p className="muted text-sm">{tr("examForm.noHeldExamToSupplement")}</p>}
            </Field>
            <Field label={tr("examForm.passMark")} hint={original ? tr("examForm.inMarksOfTheOriginal", { total: original.total_marks ?? 0 }) : undefined}>
              <Input
                type="number"
                min={0}
                max={original?.total_marks ?? undefined}
                step={0.01}
                value={passMark}
                onChange={(e) => setPassMark(e.target.value)}
                aria-label={tr("examForm.passMark")}
                style={{ width: 120 }}
              />
            </Field>
          </div>
        )}

        <div className="row gap-3 wrap">
          <Field label={tr("examForm.durationMin")}>
            <Input type="number" min={1} value={duration} onChange={(e) => setDuration(Math.max(1, Number(e.target.value) || 1))} aria-label={tr("examForm.durationMinutes")} style={{ width: 120 }} />
          </Field>
          {!practice && (
            <Field label={tr("examForm.attemptLimit")}>
              <Input type="number" min={1} value={attemptLimit} onChange={(e) => setAttemptLimit(Math.max(1, Number(e.target.value) || 1))} aria-label={tr("examForm.attemptLimit")} style={{ width: 120 }} />
            </Field>
          )}
          <Field label={tr("examForm.lateEntryMin")} hint={lateEntry > 0 ? tr("examForm.studentsCannotStartMoreThan", { lateEntry }) : tr("examForm.n0StudentsCanStartAny")}>
            <Input type="number" min={0} max={1440} value={lateEntry} onChange={(e) => setLateEntry(Math.min(1440, Math.max(0, Number(e.target.value) || 0)))} aria-label={tr("examForm.lateEntryMinutes")} style={{ width: 120 }} />
          </Field>
          <Field
            label={tr("examForm.resultRelease")}
            hint={release === "after_close" ? tr("examForm.scoredAndPublishedAutomaticallyWhen") : tr("examForm.anInstitutionAdminPublishesResults")}
          >
            <Select value={release} onChange={(e) => setRelease(e.target.value)} aria-label={tr("examForm.resultReleaseRule")}>
              <option value="manual">{tr("examForm.manual")}</option>
              <option value="after_close">{tr("examForm.automaticAfterClose")}</option>
            </Select>
          </Field>
        </div>

        <Field
          label={chosenCount ? tr("examChoice.chosenCount", { n: chosenCount }) : tr("examChoice.title")}
          hint={tr("examChoice.hint")}
        >
          <div className="stack gap-2">
            {chosen === null ? (
              <p className="muted text-sm" style={{ margin: 0 }}>{tr("common.loading")}</p>
            ) : (
              <>
                {chosen.length > 0 && (
                  <ol className="chosen-list" aria-label={tr("examChoice.title")}>
                    {chosen.map((q, i) => (
                      <li key={q.question_id}>
                        <span className="muted text-sm">{i + 1}</span>
                        <span className="chosen-text text-sm" title={q.text}><MathText text={q.text} /></span>
                        {!practice && q.allowed_in_practice ? (
                          <Badge tone="danger">{tr("practice.allowedInPractice")}</Badge>
                        ) : (
                          q.unavailable && <Badge tone="warning">{tr("examChoice.unavailable")}</Badge>
                        )}
                        <span className="muted text-sm">{tr("questionView.mark", { marks: q.marks })}</span>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="btn-icon"
                          aria-label={tr("examChoice.removeN", { n: i + 1 })}
                          onClick={() => setChosen(chosen.filter((x) => x.question_id !== q.question_id))}
                        >
                          <Icon.Close size={16} />
                        </Button>
                      </li>
                    ))}
                  </ol>
                )}
                <div>
                  <Button type="button" variant="secondary" size="sm" icon={<Icon.Search size={16} />} disabled={!offeringId} onClick={() => setPicking(true)}>
                    {chosen.length ? tr("examChoice.change") : tr("examChoice.choose")}
                  </Button>
                  {!offeringId && <span className="muted text-sm" style={{ marginInlineStart: "var(--s-3)" }}>{tr("examChoice.offeringFirst")}</span>}
                </div>
              </>
            )}
          </div>
        </Field>

        <Field label={tr("examForm.blueprintQuestion", { totalQuestions: byRule })} hint={tr("examForm.eachRuleDrawsApprovedQuestions")}>
          <div className="stack gap-2">
            <datalist id="exam-topics">
              {topics.map((x) => (
                <option key={x.name} value={x.name}>{tr("examForm.topicQuestions", { n: x.questions })}</option>
              ))}
            </datalist>
            {rules.map((r, i) => (
              <div key={i} className="row gap-2 wrap">
                <Input
                  type="number"
                  min={1}
                  value={r.count}
                  onChange={(e) => changeRules((p) => p.map((x, idx) => (idx === i ? { ...x, count: Math.max(1, Number(e.target.value) || 1) } : x)))}
                  aria-label={tr("examForm.ruleCount", { v: i + 1 })}
                  style={{ width: 80 }}
                />
                <Select
                  value={r.type}
                  onChange={(e) => changeRules((p) => p.map((x, idx) => (idx === i ? { ...x, type: e.target.value } : x)))}
                  aria-label={tr("examForm.ruleType", { v: i + 1 })}
                  style={{ width: 150 }}
                >
                  <option value="">{tr("examForm.anyType")}</option>
                  <option value="single_mcq">{tr("examForm.singleChoice")}</option>
                  <option value="multi_mcq">{tr("examForm.multiSelect")}</option>
                  <option value="true_false">{tr("examForm.trueFalse")}</option>
                  <option value="numerical">{tr("examForm.numerical")}</option>
                  {!practice && <option value="short_answer">{tr("descriptive.shortAnswer")}</option>}
                  {!practice && <option value="essay">{tr("descriptive.essay")}</option>}
                </Select>
                <Select
                  value={r.difficulty}
                  onChange={(e) => changeRules((p) => p.map((x, idx) => (idx === i ? { ...x, difficulty: e.target.value } : x)))}
                  aria-label={tr("examForm.ruleDifficulty", { v: i + 1 })}
                  style={{ width: 130 }}
                >
                  <option value="">{tr("examForm.anyLevel")}</option>
                  <option value="easy">{tr("examForm.easy")}</option>
                  <option value="medium">{tr("examForm.medium")}</option>
                  {!practice && <option value="hard">{tr("examForm.hard")}</option>}
                </Select>
                <Input
                  value={r.topic ?? ""}
                  maxLength={120}
                  list="exam-topics"
                  placeholder={tr("examForm.anyTopic")}
                  onChange={(e) => changeRules((p) => p.map((x, idx) => (idx === i ? { ...x, topic: e.target.value } : x)))}
                  aria-label={tr("examForm.ruleTopic", { v: i + 1 })}
                  style={{ width: 170 }}
                />
                <Select
                  value={r.bloom_level ?? ""}
                  onChange={(e) => changeRules((p) => p.map((x, idx) => (idx === i ? { ...x, bloom_level: e.target.value } : x)))}
                  aria-label={tr("examForm.ruleBloomsLevel", { v: i + 1 })}
                  style={{ width: 150 }}
                >
                  <option value="">{tr("examForm.anyBloomsLevel")}</option>
                  {BLOOM_LEVELS.map((b) => (
                    <option key={b.value} value={b.value}>
                      {b.label}
                    </option>
                  ))}
                </Select>
                {courseOutcomes.length > 0 && (
                  <Select
                    value={r.co_id ? String(r.co_id) : ""}
                    onChange={(e) => changeRules((p) => p.map((x, idx) => (idx === i ? { ...x, co_id: e.target.value ? Number(e.target.value) : null } : x)))}
                    aria-label={tr("examForm.ruleCourseOutcome", { v: i + 1 })}
                    style={{ width: 130 }}
                  >
                    <option value="">{tr("examForm.anyOutcome")}</option>
                    {courseOutcomes.map((o) => (
                      <option key={o.id} value={o.id} title={o.description}>
                        {o.code}
                      </option>
                    ))}
                  </Select>
                )}
                {(rules.length > 1 || chosenCount > 0) && (
                  <Button type="button" variant="ghost" size="sm" className="btn-icon" aria-label={tr("examForm.removeRule")} onClick={() => changeRules((p) => p.filter((_, idx) => idx !== i))}>
                    <Icon.Close size={16} />
                  </Button>
                )}
              </div>
            ))}
            <div>
              <Button type="button" variant="ghost" size="sm" icon={<Icon.Plus size={16} />} onClick={() => changeRules((p) => [...p, { count: 5, type: "", difficulty: "" }])}>
                {tr("examForm.addRule")}
              </Button>
            </div>
          </div>
        </Field>
        {!practice && practised > 0 && <Alert tone="error">{tr("examChoice.practiceWarning", { n: practised })}</Alert>}
        {chosenCount > 0 && byRule > 0 && (
          <p className="text-sm" style={{ margin: 0 }} aria-live="polite">
            {tr("examChoice.total", { total: totalQuestions, chosen: chosenCount, rules: byRule })}
          </p>
        )}

        <div className="row gap-4 wrap">
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={randomize} onChange={(e) => setRandomize(e.target.checked)} />{" "}{tr("examForm.randomizePerStudent")}
          </label>
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={negative} onChange={(e) => setNegative(e.target.checked)} />{" "}{tr("examForm.negativeMarking")}
          </label>
        </div>

        {practice && <Alert tone="info">{tr("examForm.practiceNote")}</Alert>}

        {error && <Alert tone="error">{error}</Alert>}
      </form>
    </Dialog>
  );
}
