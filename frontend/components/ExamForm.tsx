"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "./icons";
import { Alert, Button, Dialog, Field, Input, Select } from "./ui";
import { BLOOM_LEVELS, useOutcomes } from "@/lib/outcomes";

type Rule = {
  count: number;
  type: string;
  difficulty: string;
  topic_id?: number | null;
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

export const EXAM_TYPES = ["CIA-1", "CIA-2", "Mid-semester", "End-semester", "Quiz", "Practical"];

/** The draft fields the form can edit (a subset of the exam API's response). */
export type EditableExam = {
  id: number;
  title: string;
  class_group_id: number | null;
  course_offering_id: number | null;
  exam_type: string | null;
  weightage: number | null;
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
    bloom_level?: string | null;
    co_id?: number | null;
  }[];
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
          bloom_level: r.bloom_level ?? "",
          co_id: r.co_id ?? null,
        }))
      : [{ count: 10, type: "", difficulty: "" }],
  );
  // US-42: rules can ask for a Course Outcome of the offering's course.
  const courseId = offerings.find((o) => String(o.id) === offeringId)?.course_id ?? null;
  const outcomeList = useOutcomes(institutionId, courseId);
  const courseOutcomes = outcomeList.data?.outcomes ?? [];
  useEffect(() => {
    if (!outcomeList.data) return;
    const ids = new Set(outcomeList.data.outcomes.map((o) => o.id));
    setRules((p) => (p.some((r) => r.co_id && !ids.has(r.co_id)) ? p.map((r) => (r.co_id && !ids.has(r.co_id) ? { ...r, co_id: null } : r)) : p));
  }, [outcomeList.data]);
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
        if (active) setError(err instanceof Error ? err.message : "Could not load course offerings.");
      })
      .finally(() => { if (active) setOfferingsLoading(false); });
    return () => { active = false; };
  }, [institutionId]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!offeringId) {
      setError("Select a course offering before saving the exam.");
      return;
    }
    if (!examType) {
      setError("Choose an exam type");
      return;
    }
    const w = Number(weightage);
    if (weightage.trim() === "" || !Number.isFinite(w) || w < 0 || w > 100) {
      setError("Enter a weightage between 0 and 100");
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
        ...(r.bloom_level ? { bloom_level: r.bloom_level } : {}),
        ...(r.co_id ? { co_id: r.co_id } : {}),
      }));
      const exam = await api<ExamOut>(`/institutions/${institutionId}/exams${editing ? `/${initial!.id}` : ""}`, {
        method: editing ? "PUT" : "POST",
        body: {
          title: title.trim(),
          course_offering_id: Number(offeringId),
          exam_type: examType,
          weightage: w,
          duration_minutes: duration,
          attempt_limit: attemptLimit,
          late_entry_minutes: lateEntry,
          randomize,
          negative_marking: negative,
          result_release_rule: release,
          // Omitted on create: the server uses the institution's time zone.
          ...(initial?.timezone ? { timezone: initial.timezone } : {}),
          distribution,
        },
      });
      onCreated(exam);
    } catch (err) {
      setError(err instanceof Error ? err.message : editing ? "Could not save the exam." : "Could not create exam.");
    } finally {
      setBusy(false);
    }
  }

  const totalQuestions = rules.reduce((n, r) => n + (r.count || 0), 0);

  return (
    <Dialog
      open
      onClose={onClose}
      title={editing ? "Edit draft exam" : "Create exam"}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" form="exam-form" loading={busy}>
            {editing ? "Save changes" : "Create draft"}
          </Button>
        </>
      }
    >
      <form id="exam-form" className="stack gap-4" onSubmit={submit}>
        <Field label="Exam title">
          <Input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. CS301 CIA-1" aria-label="Exam title" />
        </Field>
        <Field label="Course offering" hint="All students registered in the offering see the exam. Faculty can choose only offerings they teach.">
          <Select
            required
            value={offeringId}
            onChange={(e) => setOfferingId(e.target.value)}
            aria-label="Course offering"
            disabled={offeringsLoading || offerings.length === 0}
          >
            <option value="">{offeringsLoading ? "Loading offerings…" : "Select a course offering"}</option>
            {offerings.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
                {o.sections.length ? ` · ${o.sections.map((s) => s.label).join(", ")}` : ""}
                {` · ${o.registered_count} student${o.registered_count === 1 ? "" : "s"}`}
              </option>
            ))}
          </Select>
          {!offeringsLoading && offerings.length === 0 && (
            <p className="muted text-sm">No course offerings are available. Ask your Institution Admin to create one under Courses, or to add you as its faculty.</p>
          )}
        </Field>

        <div className="row gap-3 wrap">
          <Field label="Exam type">
            <Select required value={examType} onChange={(e) => setExamType(e.target.value)} aria-label="Exam type" style={{ width: 180 }}>
              <option value="">Select a type</option>
              {EXAM_TYPES.map((t) => (
                <option key={t} value={t}>{t}</option>
              ))}
            </Select>
          </Field>
          <Field label="Weightage (%)" hint="Share of the course's final marks, 0 to 100.">
            <Input
              type="number"
              min={0}
              max={100}
              step={0.01}
              value={weightage}
              onChange={(e) => setWeightage(e.target.value)}
              aria-label="Weightage"
              style={{ width: 120 }}
            />
          </Field>
        </div>

        <div className="row gap-3 wrap">
          <Field label="Duration (min)">
            <Input type="number" min={1} value={duration} onChange={(e) => setDuration(Math.max(1, Number(e.target.value) || 1))} aria-label="Duration minutes" style={{ width: 120 }} />
          </Field>
          <Field label="Attempt limit">
            <Input type="number" min={1} value={attemptLimit} onChange={(e) => setAttemptLimit(Math.max(1, Number(e.target.value) || 1))} aria-label="Attempt limit" style={{ width: 120 }} />
          </Field>
          <Field label="Late entry (min)" hint={lateEntry > 0 ? `Students cannot start more than ${lateEntry} min after the start.` : "0 = students can start any time in the window."}>
            <Input type="number" min={0} max={1440} value={lateEntry} onChange={(e) => setLateEntry(Math.min(1440, Math.max(0, Number(e.target.value) || 0)))} aria-label="Late entry minutes" style={{ width: 120 }} />
          </Field>
          <Field
            label="Result release"
            hint={release === "after_close" ? "Scored and published automatically when the exam closes." : "An Institution Admin publishes results after the exam closes."}
          >
            <Select value={release} onChange={(e) => setRelease(e.target.value)} aria-label="Result release rule">
              <option value="manual">Manual</option>
              <option value="after_close">Automatic, after close</option>
            </Select>
          </Field>
        </div>

        <Field label={`Blueprint — ${totalQuestions} question${totalQuestions === 1 ? "" : "s"}`} hint="Each rule draws approved questions matching its filters.">
          <div className="stack gap-2">
            {rules.map((r, i) => (
              <div key={i} className="row gap-2 wrap">
                <Input
                  type="number"
                  min={1}
                  value={r.count}
                  onChange={(e) => setRules((p) => p.map((x, idx) => (idx === i ? { ...x, count: Math.max(1, Number(e.target.value) || 1) } : x)))}
                  aria-label={`Rule ${i + 1} count`}
                  style={{ width: 80 }}
                />
                <Select
                  value={r.type}
                  onChange={(e) => setRules((p) => p.map((x, idx) => (idx === i ? { ...x, type: e.target.value } : x)))}
                  aria-label={`Rule ${i + 1} type`}
                  style={{ width: 150 }}
                >
                  <option value="">Any type</option>
                  <option value="single_mcq">Single choice</option>
                  <option value="multi_mcq">Multi select</option>
                  <option value="true_false">True / False</option>
                  <option value="numerical">Numerical</option>
                </Select>
                <Select
                  value={r.difficulty}
                  onChange={(e) => setRules((p) => p.map((x, idx) => (idx === i ? { ...x, difficulty: e.target.value } : x)))}
                  aria-label={`Rule ${i + 1} difficulty`}
                  style={{ width: 130 }}
                >
                  <option value="">Any level</option>
                  <option value="easy">Easy</option>
                  <option value="medium">Medium</option>
                  <option value="hard">Hard</option>
                </Select>
                <Select
                  value={r.bloom_level ?? ""}
                  onChange={(e) => setRules((p) => p.map((x, idx) => (idx === i ? { ...x, bloom_level: e.target.value } : x)))}
                  aria-label={`Rule ${i + 1} Bloom's level`}
                  style={{ width: 150 }}
                >
                  <option value="">Any Bloom&apos;s level</option>
                  {BLOOM_LEVELS.map((b) => (
                    <option key={b.value} value={b.value}>
                      {b.label}
                    </option>
                  ))}
                </Select>
                {courseOutcomes.length > 0 && (
                  <Select
                    value={r.co_id ? String(r.co_id) : ""}
                    onChange={(e) => setRules((p) => p.map((x, idx) => (idx === i ? { ...x, co_id: e.target.value ? Number(e.target.value) : null } : x)))}
                    aria-label={`Rule ${i + 1} course outcome`}
                    style={{ width: 130 }}
                  >
                    <option value="">Any outcome</option>
                    {courseOutcomes.map((o) => (
                      <option key={o.id} value={o.id} title={o.description}>
                        {o.code}
                      </option>
                    ))}
                  </Select>
                )}
                {rules.length > 1 && (
                  <Button type="button" variant="ghost" size="sm" className="btn-icon" aria-label="Remove rule" onClick={() => setRules((p) => p.filter((_, idx) => idx !== i))}>
                    <Icon.Close size={16} />
                  </Button>
                )}
              </div>
            ))}
            <div>
              <Button type="button" variant="ghost" size="sm" icon={<Icon.Plus size={16} />} onClick={() => setRules((p) => [...p, { count: 5, type: "", difficulty: "" }])}>
                Add rule
              </Button>
            </div>
          </div>
        </Field>

        <div className="row gap-4 wrap">
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={randomize} onChange={(e) => setRandomize(e.target.checked)} /> Randomize per student
          </label>
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={negative} onChange={(e) => setNegative(e.target.checked)} /> Negative marking
          </label>
        </div>

        {error && <Alert tone="error">{error}</Alert>}
      </form>
    </Dialog>
  );
}
