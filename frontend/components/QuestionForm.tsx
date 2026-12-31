"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "./icons";
import { Alert, Button, Dialog, Field, Input, Select, Textarea } from "./ui";
import type { QuestionVersion } from "./QuestionView";
import { ALT_MAX, QuestionImagePicker, type QuestionImageRef } from "./QuestionImage";
import { BLOOM_LEVELS, useCourseOptions, useOutcomes } from "@/lib/outcomes";
import { tr } from "@/lib/i18n";

type Opt = { text: string; is_correct: boolean; image: QuestionImageRef | null };
type QType = "single_mcq" | "multi_mcq" | "true_false" | "numerical" | "short_answer" | "essay";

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
      ? initial.options.map((o) => ({ text: o.text, is_correct: Boolean(o.is_correct), image: o.image ?? null }))
      : [
          { text: "", is_correct: true, image: null },
          { text: "", is_correct: false, image: null },
        ],
  );
  // US-12: the question's image; saving a new version keeps, replaces or removes it.
  const [image, setImage] = useState<QuestionImageRef | null>(initial?.image ?? null);
  const [tfCorrect, setTfCorrect] = useState<"True" | "False">(
    initial?.type === "true_false" && initial.options.find((o) => o.is_correct)?.text === "False" ? "False" : "True",
  );
  const [numAnswer, setNumAnswer] = useState(initial?.numerical_answer ?? "");
  const [numTolerance, setNumTolerance] = useState(initial?.numerical_tolerance ?? "");
  // US-11: staff-only model answer of a short-answer or essay question.
  const [modelAnswer, setModelAnswer] = useState(initial?.model_answer ?? "");
  // US-42: course, topic, Course Outcome and Bloom's level.
  const courses = useCourseOptions(institutionId);
  const [courseId, setCourseId] = useState<string>(initial?.course_id ? String(initial.course_id) : "");
  const [topic, setTopic] = useState(initial?.topics?.join(", ") ?? "");
  const [coId, setCoId] = useState<string>(initial?.co_id ? String(initial.co_id) : "");
  const [bloom, setBloom] = useState(initial?.bloom_level ?? "");
  const outcomes = useOutcomes(institutionId, courseId ? Number(courseId) : null);
  // US-132: only for a new question; later the question bank changes it.
  const [forPractice, setForPractice] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function changeType(t: QType) {
    setType(t);
    setError(null);
    if (t === "single_mcq" || t === "multi_mcq") {
      setOptions([
        { text: "", is_correct: t === "single_mcq", image: null },
        { text: "", is_correct: false, image: null },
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

  const isWritten = type === "short_answer" || type === "essay";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const isChoiceType = type === "single_mcq" || type === "multi_mcq";
    const images = [image, ...(isChoiceType ? options.map((o) => o.image) : [])];
    if (images.some((img) => img && (!img.alt.trim() || img.alt.trim().length > ALT_MAX))) {
      setError(tr("questionImage.altRequired"));
      return;
    }
    setBusy(true);
    const ref = (img: QuestionImageRef | null) => (img ? { id: img.id, alt: img.alt.trim() } : null);

    let body: Record<string, unknown> = {
      type,
      text: text.trim(),
      explanation: explanation.trim() || null,
      image: ref(image),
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
      ...(forPractice && !isWritten ? { for_practice: true } : {}),
    };

    if (isWritten) {
      body = { ...body, options: [], model_answer: modelAnswer.trim() || null };
    } else if (type === "numerical") {
      body = { ...body, options: [], numerical_answer: numAnswer.trim(), numerical_tolerance: numTolerance.trim() || null };
    } else if (type === "true_false") {
      body = {
        ...body,
        options: [
          // Stored question content: keep the English option text.
          { text: "True", is_correct: tfCorrect === "True" },
          { text: "False", is_correct: tfCorrect === "False" },
        ],
      };
    } else {
      body = {
        ...body,
        options: options.map((o) => ({ text: o.text.trim(), is_correct: o.is_correct, image: ref(o.image) })),
      };
    }

    const path = editId
      ? `/institutions/${institutionId}/questions/${editId}/versions`
      : `/institutions/${institutionId}/questions`;

    try {
      await api(path, { method: "POST", body });
      oncreated();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("questionForm.couldNotSaveQuestion"));
    } finally {
      setBusy(false);
    }
  }

  const isChoice = type === "single_mcq" || type === "multi_mcq";

  return (
    <Dialog
      open
      onClose={onClose}
      title={editId ? tr("questionForm.editQuestionSavesANew") : tr("questionForm.newQuestion")}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            {tr("questionForm.cancel")}
          </Button>
          <Button onClick={submit} loading={busy} form="question-form" type="submit">
            {questionId ? tr("questionForm.saveVersion") : tr("questionForm.createQuestion")}
          </Button>
        </>
      }
    >
      <form id="question-form" className="stack gap-4" onSubmit={submit}>
        <div className="row gap-3 wrap">
          <Field label={tr("questionForm.type")}>
            <Select value={type} onChange={(e) => changeType(e.target.value as QType)} aria-label={tr("questionForm.questionType")}>
              <option value="single_mcq">{tr("questionForm.singleChoice")}</option>
              <option value="multi_mcq">{tr("questionForm.multiSelect")}</option>
              <option value="true_false">{tr("questionForm.trueFalse")}</option>
              <option value="numerical">{tr("questionForm.numerical")}</option>
              <option value="short_answer">{tr("descriptive.shortAnswer")}</option>
              <option value="essay">{tr("descriptive.essay")}</option>
            </Select>
          </Field>
          <Field label={tr("questionForm.difficulty")}>
            <Select value={difficulty} onChange={(e) => {
                setDifficulty(e.target.value);
                if (e.target.value === "hard") setForPractice(false);
              }} aria-label={tr("questionForm.difficulty")}>
              <option value="easy">{tr("questionForm.easy")}</option>
              <option value="medium">{tr("questionForm.medium")}</option>
              {!((forPractice && !isWritten) || initial?.allowed_in_practice) && <option value="hard">{tr("questionForm.hard")}</option>}
            </Select>
          </Field>
          <Field label={tr("questionForm.marks")}>
            <Input
              type="number"
              min={1}
              value={marks}
              onChange={(e) => setMarks(Math.max(1, Number(e.target.value) || 1))}
              aria-label={tr("questionForm.marks")}
              style={{ width: 90 }}
            />
          </Field>
        </div>

        <div className="row gap-3 wrap">
          <Field label={tr("questionForm.course")}>
            <Select
              value={courseId}
              onChange={(e) => {
                setCourseId(e.target.value);
                setCoId("");
              }}
              aria-label={tr("questionForm.course")}
            >
              <option value="">{tr("questionForm.noCourse")}</option>
              {courseId && !courses.some((c) => String(c.id) === courseId) && (
                <option value={courseId}>{tr("questionForm.currentCourse")}</option>
              )}
              {courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("questionForm.courseOutcome")} hint={courseId && outcomes.data?.outcomes.length === 0 ? tr("questionForm.thisCourseHasNoOutcomes") : undefined}>
            <Select value={coId} onChange={(e) => setCoId(e.target.value)} aria-label={tr("questionForm.courseOutcome")} disabled={!courseId}>
              <option value="">{courseId ? tr("questionForm.notTagged") : tr("questionForm.chooseACourseFirst")}</option>
              {(outcomes.data?.outcomes ?? []).map((o) => (
                <option key={o.id} value={o.id} title={o.description}>
                  {o.code}: {o.description.length > 60 ? `${o.description.slice(0, 60)}...` : o.description}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("questionForm.bloomsLevel")}>
            <Select value={bloom} onChange={(e) => setBloom(e.target.value)} aria-label={tr("questionForm.bloomsLevel")}>
              <option value="">{tr("questionForm.notTagged")}</option>
              {BLOOM_LEVELS.map((b) => (
                <option key={b.value} value={b.value}>
                  {b.label}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label={tr("questionForm.topicOptional")} hint={tr("questionForm.separateSeveralTopicsWithCommas")}>
          <Input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder={tr("questionForm.eGCpuScheduling")} aria-label={tr("questionForm.topic")} />
        </Field>

        <Field label={tr("questionForm.questionText")}>
          <Textarea required value={text} onChange={(e) => setText(e.target.value)} placeholder={tr("questionForm.enterTheQuestionPrompt")} aria-label={tr("questionForm.questionText")} />
        </Field>
        <Field label={tr("questionImage.questionImage")} hint={tr("questionImage.hint")}>
          <QuestionImagePicker institutionId={institutionId} value={image} onChange={setImage} label={tr("questionImage.questionImage")} />
        </Field>

        {isChoice && (
          <Field label={tr("questionForm.options")} hint={type === "single_mcq" ? tr("questionForm.markExactlyOneCorrectAnswer") : tr("questionForm.markOneOrMoreCorrect")}>
            <div className="stack gap-2">
              {options.map((o, i) => (
                <div key={i} className="stack gap-2">
                  <div className="row gap-2">
                    <input
                      type={type === "single_mcq" ? "radio" : "checkbox"}
                      name="correct-option"
                      checked={o.is_correct}
                      onChange={() => setCorrect(i)}
                      aria-label={tr("questionForm.markOptionCorrect", { v: i + 1 })}
                    />
                    <Input
                      value={o.text}
                      onChange={(e) => setOptions((prev) => prev.map((p, idx) => (idx === i ? { ...p, text: e.target.value } : p)))}
                      placeholder={tr("questionForm.option", { v: i + 1 })}
                      aria-label={tr("questionForm.optionText", { v: i + 1 })}
                    />
                    {options.length > 2 && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="btn-icon"
                        aria-label={tr("questionForm.removeOption")}
                        onClick={() => setOptions((prev) => prev.filter((_, idx) => idx !== i))}
                      >
                        <Icon.Close size={16} />
                      </Button>
                    )}
                  </div>
                  <div style={{ paddingLeft: "var(--s-6)" }}>
                    <QuestionImagePicker
                      institutionId={institutionId}
                      value={o.image}
                      onChange={(next) => setOptions((prev) => prev.map((p, idx) => (idx === i ? { ...p, image: next } : p)))}
                      label={tr("questionImage.optionImage", { v: i + 1 })}
                    />
                  </div>
                </div>
              ))}
              <div>
                <Button type="button" variant="ghost" size="sm" icon={<Icon.Plus size={16} />} onClick={() => setOptions((o) => [...o, { text: "", is_correct: false, image: null }])}>
                  {tr("questionForm.addOption")}
                </Button>
              </div>
            </div>
          </Field>
        )}

        {type === "true_false" && (
          <Field label={tr("questionForm.correctAnswer")}>
            <Select value={tfCorrect} onChange={(e) => setTfCorrect(e.target.value as "True" | "False")} aria-label={tr("questionForm.correctAnswer")}>
              <option value="True">{tr("questionForm.true")}</option>
              <option value="False">{tr("questionForm.false")}</option>
            </Select>
          </Field>
        )}

        {type === "numerical" && (
          <div className="row gap-3 wrap">
            <Field label={tr("questionForm.correctValue")}>
              <Input value={numAnswer} onChange={(e) => setNumAnswer(e.target.value)} placeholder="e.g. 42" inputMode="decimal" aria-label={tr("questionForm.correctValue")} required />
            </Field>
            <Field label={tr("questionForm.tolerance")} hint={tr("questionForm.optionalAbsoluteTolerance")}>
              <Input value={numTolerance} onChange={(e) => setNumTolerance(e.target.value)} placeholder="e.g. 0.5" inputMode="decimal" aria-label={tr("questionForm.tolerance2")} />
            </Field>
          </div>
        )}

        {isWritten && (
          <Field
            label={tr("descriptive.modelAnswerOptional")}
            hint={type === "essay" ? tr("descriptive.modelAnswerHintEssay") : tr("descriptive.modelAnswerHintShort")}
            htmlFor="model-answer"
          >
            <Textarea id="model-answer" rows={4} maxLength={10000} value={modelAnswer} onChange={(e) => setModelAnswer(e.target.value)} />
          </Field>
        )}

        <Field label={tr("questionForm.explanationOptional")} hint={tr("questionForm.shownToStaffOnlyNever")}>
          <Textarea value={explanation} onChange={(e) => setExplanation(e.target.value)} aria-label={tr("questionForm.explanation")} />
        </Field>

        {!editId && !isWritten && difficulty !== "hard" && (
          <div>
            <label className="row gap-2">
              <input type="checkbox" checked={forPractice} onChange={(e) => setForPractice(e.target.checked)} />
              <span>{tr("practice.keep")}</span>
            </label>
            <p className="muted text-sm" style={{ margin: 0 }}>{tr("practice.keepHint")}</p>
          </div>
        )}

        {error && <Alert tone="error">{error}</Alert>}
      </form>
    </Dialog>
  );
}
