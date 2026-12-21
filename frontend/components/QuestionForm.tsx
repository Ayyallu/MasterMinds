"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "./icons";
import { Alert, Button, Dialog, Field, Input, Select, Textarea } from "./ui";
import type { QuestionVersion } from "./QuestionView";
import { BLOOM_LEVELS, useCourseOptions, useOutcomes } from "@/lib/outcomes";

type Opt = { text: string; is_correct: boolean };
type QType = "single_mcq" | "multi_mcq" | "true_false" | "numerical";

/** Authoring dialog for a new question (or a new version of an existing one). */
export function QuestionForm({
  institutionId,
  questionId,
  initial,
  onClose,
  oncreated,
}: {
  institutionId: number;
  questionId?: number;
  /** Version to edit: the form starts from its content and saves a new version. */
  initial?: QuestionVersion;
  onClose: () => void;
  oncreated: () => void;
}) {
  const editId = questionId ?? initial?.question_id;
  const [type, setType] = useState<QType>((initial?.type as QType) ?? "single_mcq");
  const [text, setText] = useState(initial?.text ?? "");
  const [explanation, setExplanation] = useState(initial?.explanation ?? "");
  const [difficulty, setDifficulty] = useState(initial?.difficulty ?? "medium");
  const [marks, setMarks] = useState(initial?.marks ?? 1);
  const [options, setOptions] = useState<Opt[]>(
    initial && (initial.type === "single_mcq" || initial.type === "multi_mcq") && initial.options.length
      ? initial.options.map((o) => ({ text: o.text, is_correct: Boolean(o.is_correct) }))
      : [
          { text: "", is_correct: true },
          { text: "", is_correct: false },
        ],
  );
  const [tfCorrect, setTfCorrect] = useState<"True" | "False">(
    initial?.type === "true_false" && initial.options.find((o) => o.is_correct)?.text === "False" ? "False" : "True",
  );
  const [numAnswer, setNumAnswer] = useState(initial?.numerical_answer ?? "");
  const [numTolerance, setNumTolerance] = useState(initial?.numerical_tolerance ?? "");
  // US-42: course, topic, Course Outcome and Bloom's level.
  const courses = useCourseOptions(institutionId);
  const [courseId, setCourseId] = useState<string>(initial?.course_id ? String(initial.course_id) : "");
  const [topic, setTopic] = useState(initial?.topics?.join(", ") ?? "");
  const [coId, setCoId] = useState<string>(initial?.co_id ? String(initial.co_id) : "");
  const [bloom, setBloom] = useState(initial?.bloom_level ?? "");
  const outcomes = useOutcomes(institutionId, courseId ? Number(courseId) : null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function changeType(t: QType) {
    setType(t);
    setError(null);
    if (t === "single_mcq" || t === "multi_mcq") {
      setOptions([
        { text: "", is_correct: t === "single_mcq" },
        { text: "", is_correct: false },
      ]);
    }
  }

  function setCorrect(i: number) {
    if (type === "single_mcq") {
      setOptions((o) => o.map((opt, idx) => ({ ...opt, is_correct: idx === i })));
    } else {
      setOptions((o) => o.map((opt, idx) => (idx === i ? { ...opt, is_correct: !opt.is_correct } : opt)));
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);

    let body: Record<string, unknown> = {
      type,
      text: text.trim(),
      explanation: explanation.trim() || null,
      difficulty,
      marks,
      // Keep the library classification of the version being edited.
      ...(initial?.subject ? { subject: initial.subject } : {}),
      ...(initial?.grade ? { grade: initial.grade } : {}),
      course_id: courseId ? Number(courseId) : null,
      co_id: coId ? Number(coId) : null,
      bloom_level: bloom || null,
      topics: topic
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean),
    };

    if (type === "numerical") {
      body = { ...body, options: [], numerical_answer: numAnswer.trim(), numerical_tolerance: numTolerance.trim() || null };
    } else if (type === "true_false") {
      body = {
        ...body,
        options: [
          { text: "True", is_correct: tfCorrect === "True" },
          { text: "False", is_correct: tfCorrect === "False" },
        ],
      };
    } else {
      body = { ...body, options: options.map((o) => ({ text: o.text.trim(), is_correct: o.is_correct })) };
    }

    const path = editId
      ? `/institutions/${institutionId}/questions/${editId}/versions`
      : `/institutions/${institutionId}/questions`;

    try {
      await api(path, { method: "POST", body });
      oncreated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save question.");
    } finally {
      setBusy(false);
    }
  }

  const isChoice = type === "single_mcq" || type === "multi_mcq";

  return (
    <Dialog
      open
      onClose={onClose}
      title={editId ? "Edit question (saves a new version)" : "New question"}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={submit} loading={busy} form="question-form" type="submit">
            {questionId ? "Save version" : "Create question"}
          </Button>
        </>
      }
    >
      <form id="question-form" className="stack gap-4" onSubmit={submit}>
        <div className="row gap-3 wrap">
          <Field label="Type">
            <Select value={type} onChange={(e) => changeType(e.target.value as QType)} aria-label="Question type">
              <option value="single_mcq">Single choice</option>
              <option value="multi_mcq">Multi select</option>
              <option value="true_false">True / False</option>
              <option value="numerical">Numerical</option>
            </Select>
          </Field>
          <Field label="Difficulty">
            <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label="Difficulty">
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </Select>
          </Field>
          <Field label="Marks">
            <Input
              type="number"
              min={1}
              value={marks}
              onChange={(e) => setMarks(Math.max(1, Number(e.target.value) || 1))}
              aria-label="Marks"
              style={{ width: 90 }}
            />
          </Field>
        </div>

        <div className="row gap-3 wrap">
          <Field label="Course">
            <Select
              value={courseId}
              onChange={(e) => {
                setCourseId(e.target.value);
                setCoId("");
              }}
              aria-label="Course"
            >
              <option value="">No course</option>
              {courseId && !courses.some((c) => String(c.id) === courseId) && (
                <option value={courseId}>Current course</option>
              )}
              {courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Course outcome" hint={courseId && outcomes.data?.outcomes.length === 0 ? "This course has no outcomes yet." : undefined}>
            <Select value={coId} onChange={(e) => setCoId(e.target.value)} aria-label="Course outcome" disabled={!courseId}>
              <option value="">{courseId ? "Not tagged" : "Choose a course first"}</option>
              {(outcomes.data?.outcomes ?? []).map((o) => (
                <option key={o.id} value={o.id} title={o.description}>
                  {o.code}: {o.description.length > 60 ? `${o.description.slice(0, 60)}...` : o.description}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Bloom's level">
            <Select value={bloom} onChange={(e) => setBloom(e.target.value)} aria-label="Bloom's level">
              <option value="">Not tagged</option>
              {BLOOM_LEVELS.map((b) => (
                <option key={b.value} value={b.value}>
                  {b.label}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Topic (optional)" hint="Separate several topics with commas.">
          <Input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. CPU scheduling" aria-label="Topic" />
        </Field>

        <Field label="Question text">
          <Textarea required value={text} onChange={(e) => setText(e.target.value)} placeholder="Enter the question prompt…" aria-label="Question text" />
        </Field>

        {isChoice && (
          <Field label="Options" hint={type === "single_mcq" ? "Mark exactly one correct answer." : "Mark one or more correct answers."}>
            <div className="stack gap-2">
              {options.map((o, i) => (
                <div key={i} className="row gap-2">
                  <input
                    type={type === "single_mcq" ? "radio" : "checkbox"}
                    name="correct-option"
                    checked={o.is_correct}
                    onChange={() => setCorrect(i)}
                    aria-label={`Mark option ${i + 1} correct`}
                  />
                  <Input
                    value={o.text}
                    onChange={(e) => setOptions((prev) => prev.map((p, idx) => (idx === i ? { ...p, text: e.target.value } : p)))}
                    placeholder={`Option ${i + 1}`}
                    aria-label={`Option ${i + 1} text`}
                  />
                  {options.length > 2 && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="btn-icon"
                      aria-label="Remove option"
                      onClick={() => setOptions((prev) => prev.filter((_, idx) => idx !== i))}
                    >
                      <Icon.Close size={16} />
                    </Button>
                  )}
                </div>
              ))}
              <div>
                <Button type="button" variant="ghost" size="sm" icon={<Icon.Plus size={16} />} onClick={() => setOptions((o) => [...o, { text: "", is_correct: false }])}>
                  Add option
                </Button>
              </div>
            </div>
          </Field>
        )}

        {type === "true_false" && (
          <Field label="Correct answer">
            <Select value={tfCorrect} onChange={(e) => setTfCorrect(e.target.value as "True" | "False")} aria-label="Correct answer">
              <option value="True">True</option>
              <option value="False">False</option>
            </Select>
          </Field>
        )}

        {type === "numerical" && (
          <div className="row gap-3 wrap">
            <Field label="Correct value">
              <Input value={numAnswer} onChange={(e) => setNumAnswer(e.target.value)} placeholder="e.g. 42" inputMode="decimal" aria-label="Correct value" required />
            </Field>
            <Field label="Tolerance (±)" hint="Optional absolute tolerance.">
              <Input value={numTolerance} onChange={(e) => setNumTolerance(e.target.value)} placeholder="e.g. 0.5" inputMode="decimal" aria-label="Tolerance" />
            </Field>
          </div>
        )}

        <Field label="Explanation (optional)" hint="Shown to staff only — never exposed to students.">
          <Textarea value={explanation} onChange={(e) => setExplanation(e.target.value)} aria-label="Explanation" />
        </Field>

        {error && <Alert tone="error">{error}</Alert>}
      </form>
    </Dialog>
  );
}
