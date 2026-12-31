"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { BLOOM_LEVELS } from "@/lib/outcomes";
import { QuestionCard, type QuestionVersion } from "./QuestionView";
import { Alert, Badge, Button, Dialog, EmptyState, Field, Input, LoadingState, Select } from "./ui";
import { Icon } from "./icons";

export type ChosenQuestion = Pick<QuestionVersion, "question_id" | "text" | "marks" | "unavailable" | "allowed_in_practice">;
type Page = { total: number; page_size: number; questions: QuestionVersion[] };

/** The server refuses more (backend MAX_CHOSEN). */
const MAX = 200;

/** US-115: tick approved questions of the exam's course. The order of ticking is the order in the paper. */
export function ExamQuestionPicker({
  institutionId,
  offeringId,
  examId,
  practice,
  outcomes,
  chosen,
  onClose,
  onDone,
}: {
  institutionId: number;
  offeringId: number;
  examId?: number;
  practice: boolean;
  outcomes: { id: number; code: string; description: string }[];
  chosen: ChosenQuestion[];
  onClose: () => void;
  onDone: (chosen: ChosenQuestion[]) => void;
}) {
  const [picked, setPicked] = useState(chosen);
  // US-124: students may have seen the answers of these.
  const practised = practice ? 0 : picked.filter((q) => q.allowed_in_practice).length;
  const [text, setText] = useState("");
  const [filters, setFilters] = useState({ text: "", type: "", difficulty: "", bloom: "", co: "", unused: false });
  const [page, setPage] = useState(1);
  const [found, setFound] = useState<Page | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  function filter(change: Partial<typeof filters>) {
    setFilters((f) => ({ ...f, ...change }));
    setPage(1);
  }

  useEffect(() => {
    let active = true;
    setLoading(true);
    api<Page>(`/institutions/${institutionId}/exams/question-choices`, {
      method: "POST",
      body: {
        course_offering_id: offeringId,
        practice,
        page,
        ...(examId ? { exam_id: examId } : {}),
        ...(filters.text ? { text: filters.text } : {}),
        ...(filters.type ? { type: filters.type } : {}),
        ...(filters.difficulty ? { difficulty: filters.difficulty } : {}),
        ...(filters.bloom ? { bloom_level: filters.bloom } : {}),
        ...(filters.co ? { co_id: Number(filters.co) } : {}),
        ...(filters.unused ? { unused: true } : {}),
      },
    })
      .then((res) => {
        if (!active) return;
        setFound(res);
        setError(null);
      })
      .catch((err) => { if (active) setError(err instanceof Error ? err.message : tr("examChoice.couldNotLoad")); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [institutionId, offeringId, examId, practice, page, filters]);

  const ids = new Set(picked.map((q) => q.question_id));
  const marks = picked.reduce((n, q) => n + q.marks, 0);
  const pages = found ? Math.max(1, Math.ceil(found.total / found.page_size)) : 1;

  function toggle(q: QuestionVersion) {
    if (ids.has(q.question_id)) setPicked(picked.filter((x) => x.question_id !== q.question_id));
    else if (picked.length < MAX) setPicked([...picked, q]);
  }

  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={tr("examChoice.choose")}
      actions={
        <>
          <span className="text-sm" style={{ marginInlineEnd: "auto" }} aria-live="polite">
            {tr("examChoice.picked", { n: picked.length, marks })}
          </span>
          <Button variant="secondary" onClick={onClose}>{tr("examForm.cancel")}</Button>
          <Button onClick={() => onDone(picked)}>{tr("examChoice.use")}</Button>
        </>
      }
    >
      <div className="stack gap-4">
        <form
          className="row gap-3 wrap"
          style={{ alignItems: "flex-end" }}
          onSubmit={(e) => {
            e.preventDefault();
            filter({ text: text.trim() });
          }}
        >
          <Field label={tr("examChoice.searchText")}>
            <Input type="search" maxLength={200} value={text} onChange={(e) => setText(e.target.value)} aria-label={tr("examChoice.searchText")} />
          </Field>
          <Field label={tr("adminQuestions.type")}>
            <Select value={filters.type} onChange={(e) => filter({ type: e.target.value })} aria-label={tr("adminQuestions.type")}>
              <option value="">{tr("examForm.anyType")}</option>
              <option value="single_mcq">{tr("examForm.singleChoice")}</option>
              <option value="multi_mcq">{tr("examForm.multiSelect")}</option>
              <option value="true_false">{tr("examForm.trueFalse")}</option>
              <option value="numerical">{tr("examForm.numerical")}</option>
              {!practice && <option value="short_answer">{tr("descriptive.shortAnswer")}</option>}
              {!practice && <option value="essay">{tr("descriptive.essay")}</option>}
            </Select>
          </Field>
          <Field label={tr("adminQuestions.difficulty")}>
            <Select value={filters.difficulty} onChange={(e) => filter({ difficulty: e.target.value })} aria-label={tr("adminQuestions.difficulty")}>
              <option value="">{tr("examForm.anyLevel")}</option>
              <option value="easy">{tr("examForm.easy")}</option>
              <option value="medium">{tr("examForm.medium")}</option>
              <option value="hard">{tr("examForm.hard")}</option>
            </Select>
          </Field>
          <Field label={tr("adminQuestions.bloomsLevel")}>
            <Select value={filters.bloom} onChange={(e) => filter({ bloom: e.target.value })} aria-label={tr("adminQuestions.bloomsLevel")}>
              <option value="">{tr("examForm.anyBloomsLevel")}</option>
              {BLOOM_LEVELS.map((b) => (
                <option key={b.value} value={b.value}>{b.label}</option>
              ))}
            </Select>
          </Field>
          {outcomes.length > 0 && (
            <Field label={tr("adminQuestions.courseOutcome")}>
              <Select value={filters.co} onChange={(e) => filter({ co: e.target.value })} aria-label={tr("adminQuestions.courseOutcome")}>
                <option value="">{tr("examForm.anyOutcome")}</option>
                {outcomes.map((o) => (
                  <option key={o.id} value={o.id} title={o.description}>{o.code}</option>
                ))}
              </Select>
            </Field>
          )}
          <Button type="submit" variant="secondary" icon={<Icon.Search size={16} />}>{tr("adminQuestions.search")}</Button>
          <label className="row gap-2 text-sm">
            <input type="checkbox" checked={filters.unused} onChange={(e) => filter({ unused: e.target.checked })} /> {tr("examChoice.unused")}
          </label>
        </form>

        {error && <Alert tone="error">{error}</Alert>}
        {practised > 0 && <Alert tone="warning">{tr("examChoice.practiceWarning", { n: practised })}</Alert>}
        {!found ? (
          loading && <LoadingState label={tr("adminQuestions.searchingQuestions")} />
        ) : found.total === 0 ? (
          <EmptyState icon={<Icon.Search size={24} />} title={tr("examChoice.noneFound")}>
            {practice ? tr("examChoice.noneFoundPractice") : tr("examChoice.noneFoundHint")}
          </EmptyState>
        ) : (
          <div className="stack gap-4" aria-busy={loading} style={loading ? { opacity: 0.6 } : undefined}>
            <p className="muted text-sm" style={{ margin: 0 }}>{tr("examChoice.found", { n: found.total })}</p>
            {found.questions.map((q) => (
              <div key={q.version_id} className="stack gap-2">
                <QuestionCard q={q} selectable selected={ids.has(q.question_id)} onToggle={() => toggle(q)} />
                {(q.shared || !q.course_id || (q.used_in?.length ?? 0) > 0 || (!practice && q.allowed_in_practice)) && (
                  <div className="row gap-2 wrap">
                    {q.shared && <Badge tone="neutral">{tr("examChoice.shared")}</Badge>}
                    {!q.shared && !q.course_id && <Badge tone="warning">{tr("setCourse.none")}</Badge>}
                    {!practice && q.allowed_in_practice && <Badge tone="warning">{tr("examChoice.inPractice")}</Badge>}
                    {q.used_in && q.used_in.length > 0 && (
                      <span className="muted text-sm">{tr("examChoice.usedIn", { titles: q.used_in.slice(0, 3).join(", ") })}{q.used_in.length > 3 ? ` +${q.used_in.length - 3}` : ""}</span>
                    )}
                  </div>
                )}
              </div>
            ))}
            {pages > 1 && (
              <nav className="row gap-3 between" aria-label={tr("examChoice.pages")}>
                <Button variant="secondary" size="sm" disabled={page <= 1 || loading} onClick={() => setPage(page - 1)}>{tr("examChoice.previous")}</Button>
                <span className="muted text-sm">{tr("examChoice.pageOf", { page, pages })}</span>
                <Button variant="secondary" size="sm" disabled={page >= pages || loading} onClick={() => setPage(page + 1)}>{tr("examChoice.next")}</Button>
              </nav>
            )}
          </div>
        )}
      </div>
    </Dialog>
  );
}
