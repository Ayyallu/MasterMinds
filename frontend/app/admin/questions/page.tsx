"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { QuestionCard, SendBackDialog, type QuestionVersion } from "@/components/QuestionView";
import {
  Alert,
  Button,
  Badge,
  Card,
  ConfirmDialog,
  Dialog,
  EmptyState,
  Field,
  Input,
  LoadingState,
  PageHeader,
  Select,
  Spinner,
  useToast,
} from "@/components/ui";
import { QuestionForm } from "@/components/QuestionForm";
import { BLOOM_LEVELS, useCourseOptions, useOutcomes } from "@/lib/outcomes";
import { tr } from "@/lib/i18n";

/** US-110: how many questions one approval or submission takes (backend VersionIds). */
const MAX_TOGETHER = 50;

type ManyResult = { done: number[]; refused: { version_id: number; reason: string }[] };

export default function QuestionBankPage() {
  const me = useMe();
  const toast = useToast();
  const institutionId = me.active_institution_id;
  const isAdmin = me.roles.includes("institution_admin");

  const [type, setType] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [status, setStatus] = useState("");
  const [results, setResults] = useState<QuestionVersion[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [editingQ, setEditingQ] = useState<QuestionVersion | null>(null);
  const [actionId, setActionId] = useState<number | null>(null);
  const [subjectFilter, setSubjectFilter] = useState("");
  const [sharing, setSharing] = useState<QuestionVersion | null>(null);
  const [shareForm, setShareForm] = useState({ subject: "", grade: "", topics: "" });
  const [shareBusy, setShareBusy] = useState(false);
  // US-42: filter by course, Course Outcome and Bloom's level; retag in place.
  const courses = useCourseOptions(institutionId);
  const [courseFilter, setCourseFilter] = useState("");
  const [coFilter, setCoFilter] = useState("");
  const [bloomFilter, setBloomFilter] = useState("");
  // US-13: "active" (default) or "retired" questions.
  const [show, setShow] = useState<"active" | "retired">("active");
  const [retiring, setRetiring] = useState<QuestionVersion | null>(null);
  // US-106: "", "yes" or "no" for "Allowed in practice".
  const [practiceFilter, setPracticeFilter] = useState("");
  const filterOutcomes = useOutcomes(institutionId, courseFilter && courseFilter !== "none" ? Number(courseFilter) : null);
  const [tagging, setTagging] = useState<QuestionVersion | null>(null);
  // US-110: questions ticked to approve or submit together.
  const [ticked, setTicked] = useState<Set<number>>(new Set());
  const [confirmMany, setConfirmMany] = useState(false);
  const [manyBusy, setManyBusy] = useState(false);
  // US-119: only the questions of one AI request ("?job=12").
  const [jobId, setJobId] = useState<number | null>(null);
  // US-129: only one question ("?question=12"), from Reported questions.
  const [onlyId, setOnlyId] = useState<number | null>(null);
  const [notDone, setNotDone] = useState<{ id: number; text: string; reason: string }[]>([]);

  const search = useCallback(
    async (e?: React.FormEvent) => {
      e?.preventDefault();
      if (!institutionId) return;
      setLoading(true);
      setError(null);
      setTicked(new Set());
      setNotDone([]);
      try {
        const body = {
          ...(type ? { type } : {}),
          ...(difficulty ? { difficulty } : {}),
          ...(status ? { status } : {}),
          ...(subjectFilter.trim() ? { subject: subjectFilter.trim() } : {}),
          ...(courseFilter === "none" ? { no_course: true } : courseFilter ? { course_id: Number(courseFilter) } : {}),
          ...(coFilter ? { co_id: Number(coFilter) } : {}),
          ...(bloomFilter ? { bloom_level: bloomFilter } : {}),
          ...(show === "retired" ? { retired: true } : {}),
          ...(practiceFilter ? { practice: practiceFilter === "yes" } : {}),
          ...(jobId ? { job_id: jobId } : {}),
          ...(onlyId ? { question_id: onlyId } : {}),
        };
        setResults(await api<QuestionVersion[]>(`/institutions/${institutionId}/questions/search`, { method: "POST", body }));
      } catch (err) {
        setError(err instanceof Error ? err.message : tr("adminQuestions.searchFailed"));
      } finally {
        setLoading(false);
      }
    },
    [institutionId, type, difficulty, status, subjectFilter, courseFilter, coFilter, bloomFilter, show, practiceFilter, jobId, onlyId],
  );

  // "?status=draft" (from the import) opens the list with that filter.
  const [openWith, setOpenWith] = useState<string | null>(null);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const job = Number(params.get("job"));
    if (Number.isInteger(job) && job > 0) setJobId(job);
    const only = Number(params.get("question"));
    if (Number.isInteger(only) && only > 0) setOnlyId(only);
    const wanted = params.get("status");
    if (wanted && ["draft", "in_review", "approved", "rejected"].includes(wanted)) {
      setStatus(wanted);
      setOpenWith(wanted);
    }
  }, []);
  useEffect(() => {
    if (openWith && status === openWith) {
      setOpenWith(null);
      void search();
    }
  }, [openWith, status, search]);

  const searchNow = useRef(search);
  searchNow.current = search;
  const before = useRef("");
  useEffect(() => {
    const narrowed = jobId || onlyId ? `${jobId} ${onlyId}` : "";
    if (narrowed === before.current) return;
    before.current = narrowed;
    void searchNow.current();
  }, [jobId, onlyId]);

  const canApprove = (q: QuestionVersion) => !q.retired && q.status === "in_review" && (q.can_review ?? isAdmin);
  const canSubmit = (q: QuestionVersion) => !q.retired && q.status === "draft";
  // US-114: exams draw only questions of their course, so older ones need one.
  const canSetCourse = (q: QuestionVersion) => !q.retired && !q.course_id && (isAdmin || !!q.mine);
  const canTick = (q: QuestionVersion) => canApprove(q) || canSubmit(q) || canSetCourse(q);
  const tickedRows = (results ?? []).filter((q) => ticked.has(q.version_id));
  const toApprove = tickedRows.filter(canApprove);
  const toSubmit = tickedRows.filter(canSubmit);
  const toCourse = tickedRows.filter(canSetCourse);
  const myDrafts = (results ?? []).filter((q) => q.mine && canSubmit(q)).slice(0, MAX_TOGETHER);

  function toggle(versionId: number) {
    const next = new Set(ticked);
    if (next.has(versionId)) next.delete(versionId);
    else if (next.size >= MAX_TOGETHER) {
      toast.push(tr("many.atMost", { max: MAX_TOGETHER }), "info");
      return;
    } else next.add(versionId);
    setTicked(next);
  }

  const [settingCourse, setSettingCourse] = useState(false);
  const [newCourse, setNewCourse] = useState("");

  async function changeMany(rows: QuestionVersion[], action: "approve" | "submit" | "course") {
    setManyBusy(true);
    try {
      const res = await api<ManyResult>(`/institutions/${institutionId}/versions/${action === "course" ? "set-course" : `${action}-many`}`, {
        method: "POST",
        body: { version_ids: rows.map((q) => q.version_id), ...(action === "course" ? { course_id: Number(newCourse) } : {}) },
      });
      setConfirmMany(false);
      setSettingCourse(false);
      if (res.done.length) {
        toast.push(tr(action === "approve" ? "many.approved" : action === "submit" ? "many.submitted" : "setCourse.done", { n: res.done.length }), "success");
      }
      const text = new Map(rows.map((q) => [q.version_id, q.text]));
      await search();
      setNotDone(res.refused.map((r) => ({ id: r.version_id, text: text.get(r.version_id) ?? "", reason: r.reason })));
    } catch (err) {
      setConfirmMany(false);
      setSettingCourse(false);
      toast.push(err instanceof Error ? err.message : tr("adminQuestions.reviewFailed"), "error");
    } finally {
      setManyBusy(false);
    }
  }

  async function setPractice(q: QuestionVersion, allowed: boolean) {
    setActionId(q.version_id);
    try {
      await api(`/institutions/${institutionId}/questions/${q.question_id}/practice`, { method: "PUT", body: { allowed } });
      // The flag is on the question, so every listed version of it changes.
      setResults((rows) => rows && rows.map((r) => (r.question_id === q.question_id ? { ...r, allowed_in_practice: allowed } : r)));
      toast.push(allowed ? tr("practice.allowedSaved") : tr("practice.notAllowedSaved"), "success");
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("retireQuestion.failed"), "error");
    } finally {
      setActionId(null);
    }
  }

  async function setRetired(q: QuestionVersion, retire: boolean) {
    setActionId(q.version_id);
    try {
      await api(`/institutions/${institutionId}/questions/${q.question_id}/${retire ? "retire" : "restore"}`, { method: "POST" });
      setRetiring(null);
      toast.push(retire ? tr("retireQuestion.retired") : tr("retireQuestion.restored"), "success");
      await search();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("retireQuestion.failed"), "error");
    } finally {
      setActionId(null);
    }
  }

  async function submitForReview(versionId: number) {
    setActionId(versionId);
    try {
      await api(`/institutions/${institutionId}/versions/${versionId}/submit`, { method: "POST" });
      toast.push(tr("adminQuestions.submittedForReview"), "success");
      await search();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminQuestions.couldNotSubmit"), "error");
    } finally {
      setActionId(null);
    }
  }

  const [sendingBack, setSendingBack] = useState<number | null>(null);

  async function review(versionId: number, approve: boolean, reason?: string) {
    setActionId(versionId);
    try {
      await api(`/institutions/${institutionId}/versions/${versionId}/review?approve=${approve}`, { method: "POST", body: approve ? undefined : { reason } });
      setSendingBack(null);
      toast.push(approve ? tr("adminQuestions.versionApproved") : tr("adminQuestions.versionRejected"), approve ? "success" : "info");
      await search();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminQuestions.reviewFailed"), "error");
    } finally {
      setActionId(null);
    }
  }

  function openShare(q: QuestionVersion) {
    setShareForm({ subject: q.subject ?? "", grade: q.grade ?? "", topics: (q.topics ?? []).join(", ") });
    setSharing(q);
  }

  async function share() {
    if (!sharing) return;
    setShareBusy(true);
    try {
      await api(`/institutions/${institutionId}/versions/${sharing.version_id}/share-global`, {
        method: "POST",
        body: {
          subject: shareForm.subject.trim() || null,
          grade: shareForm.grade.trim() || null,
          topics: shareForm.topics.split(",").map((t) => t.trim()).filter(Boolean),
        },
      });
      toast.push(tr("adminQuestions.sharedItBecomesVisibleTo"), "success");
      setSharing(null);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminQuestions.couldNotShare"), "error");
    } finally {
      setShareBusy(false);
    }
  }

  if (!institutionId) {
    return (
      <>
        <PageHeader title={tr("adminQuestions.questionBank")} />
        <Card>
          <p className="muted">{tr("adminQuestions.noInstitutionIsLinkedTo")}</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title={tr("adminQuestions.questionBank")}
        subtitle={tr("adminQuestions.institutionPrivateQuestionsEditingCreate")}
        actions={
          <>
            <Link href="/admin/questions/paper" className="btn btn-secondary">
              <Icon.FileText size={16} /> {tr("paper.title")}
            </Link>
            <Link href="/admin/questions/import" className="btn btn-secondary">
              <Icon.Upload size={16} /> {tr("questionImport.title")}
            </Link>
            <Button icon={<Icon.Plus size={16} />} onClick={() => setCreating(true)}>
              {tr("adminQuestions.newQuestion")}
            </Button>
          </>
        }
      />

      <Card style={{ marginBottom: "var(--s-6)" }}>
        <form className="filters" style={{ margin: 0 }} onSubmit={search}>
          <Field label={tr("adminQuestions.type")}>
            <Select value={type} onChange={(e) => setType(e.target.value)} aria-label={tr("adminQuestions.type")}>
              <option value="">{tr("adminQuestions.allTypes")}</option>
              <option value="single_mcq">{tr("adminQuestions.singleChoice")}</option>
              <option value="multi_mcq">{tr("adminQuestions.multiSelect")}</option>
              <option value="true_false">{tr("adminQuestions.trueFalse")}</option>
              <option value="numerical">{tr("adminQuestions.numerical")}</option>
              <option value="short_answer">{tr("descriptive.shortAnswer")}</option>
              <option value="essay">{tr("descriptive.essay")}</option>
            </Select>
          </Field>
          <Field label={tr("adminQuestions.difficulty")}>
            <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label={tr("adminQuestions.difficulty")}>
              <option value="">{tr("adminQuestions.any")}</option>
              <option value="easy">{tr("adminQuestions.easy")}</option>
              <option value="medium">{tr("adminQuestions.medium")}</option>
              <option value="hard">{tr("adminQuestions.hard")}</option>
            </Select>
          </Field>
          <Field label={tr("adminQuestions.status")}>
            <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label={tr("adminQuestions.status")}>
              <option value="">{tr("adminQuestions.anyStatus")}</option>
              <option value="draft">{tr("adminQuestions.draft")}</option>
              <option value="in_review">{tr("adminQuestions.inReview")}</option>
              <option value="approved">{tr("adminQuestions.approved")}</option>
              <option value="rejected">{tr("adminQuestions.rejected")}</option>
            </Select>
          </Field>
          <Field label={tr("adminQuestions.subject")}>
            <Input value={subjectFilter} onChange={(e) => setSubjectFilter(e.target.value)} placeholder={tr("adminQuestions.eGPhysics")} aria-label={tr("adminQuestions.subject")} />
          </Field>
          <Field label={tr("adminQuestions.course")}>
            <Select
              value={courseFilter}
              onChange={(e) => {
                setCourseFilter(e.target.value);
                setCoFilter("");
              }}
              aria-label={tr("adminQuestions.courseFilter")}
            >
              <option value="">{tr("adminQuestions.anyCourse")}</option>
              <option value="none">{tr("setCourse.none")}</option>
              {courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("adminQuestions.courseOutcome")}>
            <Select value={coFilter} onChange={(e) => setCoFilter(e.target.value)} aria-label={tr("adminQuestions.courseOutcomeFilter")} disabled={!courseFilter || courseFilter === "none"}>
              <option value="">{tr("adminQuestions.anyOutcome")}</option>
              {(filterOutcomes.data?.outcomes ?? []).map((o) => (
                <option key={o.id} value={o.id}>
                  {o.code}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("adminQuestions.bloomsLevel")}>
            <Select value={bloomFilter} onChange={(e) => setBloomFilter(e.target.value)} aria-label={tr("adminQuestions.bloomsLevelFilter")}>
              <option value="">{tr("adminQuestions.anyLevel")}</option>
              {BLOOM_LEVELS.map((b) => (
                <option key={b.value} value={b.value}>
                  {b.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={tr("retireQuestion.show")}>
            <Select value={show} onChange={(e) => setShow(e.target.value as "active" | "retired")} aria-label={tr("retireQuestion.show")}>
              <option value="active">{tr("retireQuestion.activeQuestions")}</option>
              <option value="retired">{tr("retireQuestion.retiredQuestions")}</option>
            </Select>
          </Field>
          <Field label={tr("practice.allowedInPractice")}>
            <Select value={practiceFilter} onChange={(e) => setPracticeFilter(e.target.value)} aria-label={tr("practice.filter")}>
              <option value="">{tr("adminQuestions.any")}</option>
              <option value="yes">{tr("practice.filterYes")}</option>
              <option value="no">{tr("practice.filterNo")}</option>
            </Select>
          </Field>
          <Button type="submit" icon={<Icon.Search size={16} />} loading={loading}>
            {tr("adminQuestions.search")}
          </Button>
        </form>
      </Card>

      {onlyId != null && (
        <div style={{ marginBottom: "var(--s-4)" }}>
          <Alert tone="info">
            {tr("adminQuestions.onlyThis")}{" "}
            <Button size="sm" variant="ghost" onClick={() => setOnlyId(null)}>{tr("aiJobs.showAll")}</Button>
          </Alert>
        </div>
      )}
      {jobId != null && (
        <div style={{ marginBottom: "var(--s-4)" }}>
          <Alert tone="info">
            {tr("aiJobs.onlyThese", { id: jobId })}{" "}
            <Button size="sm" variant="ghost" onClick={() => setJobId(null)}>{tr("aiJobs.showAll")}</Button>
          </Alert>
        </div>
      )}
      {error && <Alert tone="error">{error}</Alert>}
      {notDone.length > 0 && (
        <div style={{ marginBottom: "var(--s-4)" }}>
          <Alert tone="warning">
            <strong>{tr("many.notDone", { n: notDone.length })}</strong>
            <ul style={{ margin: "var(--s-2) 0 0", paddingInlineStart: "var(--s-5)" }}>
              {notDone.map((r) => (
                <li key={r.id}>
                  {r.text.length > 100 ? `${r.text.slice(0, 100)}...` : r.text}: {r.reason}
                </li>
              ))}
            </ul>
          </Alert>
        </div>
      )}

      {loading && results === null ? (
        <LoadingState label={tr("adminQuestions.searchingQuestions")} />
      ) : results === null ? (
        <Card>
          <EmptyState icon={<Icon.FileText size={24} />} title={tr("adminQuestions.searchTheQuestionBank")}>
            {tr("adminQuestions.useTheFiltersAboveTo")}
          </EmptyState>
        </Card>
      ) : results.length === 0 ? (
        <Card>
          <EmptyState icon={<Icon.Search size={24} />} title={tr("adminQuestions.noQuestionsMatch")}>
            {tr("adminQuestions.tryWideningYourFiltersOr")}
          </EmptyState>
        </Card>
      ) : (
        <div className="stack gap-4">
          {results.some(canTick) && (
            <div className="card card-pad row between gap-3 wrap many-bar" role="region" aria-label={tr("many.region")}>
              <span className="text-sm" aria-live="polite">
                {ticked.size ? tr("many.ticked", { n: ticked.size }) : tr("many.hint")}
              </span>
              <div className="row gap-2 wrap">
                {ticked.size > 0 && (
                  <Button size="sm" variant="ghost" disabled={manyBusy} onClick={() => setTicked(new Set())}>
                    {tr("many.clear")}
                  </Button>
                )}
                {myDrafts.length > 1 && (
                  <Button size="sm" variant="ghost" disabled={manyBusy} onClick={() => setTicked(new Set(myDrafts.map((q) => q.version_id)))}>
                    {tr("many.tickMyDrafts", { n: myDrafts.length })}
                  </Button>
                )}
                {toSubmit.length > 0 && (
                  <Button size="sm" variant="secondary" loading={manyBusy && !confirmMany} disabled={manyBusy || actionId != null} onClick={() => void changeMany(toSubmit, "submit")}>
                    {tr("many.submitN", { n: toSubmit.length })}
                  </Button>
                )}
                {toCourse.length > 0 && (
                  <Button size="sm" variant="secondary" disabled={manyBusy || actionId != null} onClick={() => { setNewCourse(""); setSettingCourse(true); }}>
                    {tr("setCourse.setN", { n: toCourse.length })}
                  </Button>
                )}
                {toApprove.length > 0 && (
                  <Button size="sm" variant="success" icon={<Icon.Check size={16} />} disabled={manyBusy || actionId != null} onClick={() => setConfirmMany(true)}>
                    {tr("many.approveN", { n: toApprove.length })}
                  </Button>
                )}
              </div>
            </div>
          )}
          {results.map((q) => (
            <div key={q.version_id} className="stack gap-2">
              <QuestionCard
                q={q}
                selectable={canTick(q)}
                selected={ticked.has(q.version_id)}
                onToggle={() => toggle(q.version_id)}
              />
              <div className="row gap-2 wrap" style={{ justifyContent: "flex-end" }}>
                {actionId === q.version_id && <Spinner />}
                {!q.course_id && !q.retired && <Badge tone="warning">{tr("setCourse.badge")}</Badge>}
                {q.retired ? (
                  <>
                    <Badge tone="warning">{tr("retireQuestion.retiredBadge")}</Badge>
                    {isAdmin && (
                      <Button size="sm" variant="secondary" disabled={actionId != null} onClick={() => setRetired(q, false)}>
                        {tr("retireQuestion.restore")}
                      </Button>
                    )}
                  </>
                ) : (<>
                {/* US-11: short-answer and essay questions need marking, so they are never practice questions, and neither are hard ones (US-133); an old flag can still be cleared. */}
                {(q.allowed_in_practice || (q.type !== "short_answer" && q.type !== "essay" && q.difficulty !== "hard")) && (
                <label className="row gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={!!q.allowed_in_practice}
                    disabled={actionId != null}
                    onChange={(e) => void setPractice(q, e.target.checked)}
                  />{" "}{tr("practice.allowedInPractice")}
                </label>
                )}
                <Button size="sm" variant="ghost" icon={<Icon.Pencil size={16} />} disabled={actionId != null} onClick={() => setEditingQ(q)}>
                  {tr("adminQuestions.edit")}
                </Button>
                {(isAdmin || q.status === "draft" || q.status === "rejected") && (
                  <Button size="sm" variant="ghost" icon={<Icon.Layers size={16} />} disabled={actionId != null} onClick={() => setTagging(q)}>
                    {tr("adminQuestions.tags")}
                  </Button>
                )}
                {q.status === "draft" && (
                  <Button size="sm" variant="secondary" disabled={actionId != null} onClick={() => submitForReview(q.version_id)}>
                    {tr("adminQuestions.submitForReview")}
                  </Button>
                )}
                {q.status === "in_review" && (q.can_review ?? isAdmin) && (
                  <>
                    <Button size="sm" variant="success" icon={<Icon.Check size={16} />} disabled={actionId != null} onClick={() => review(q.version_id, true)}>
                      {tr("adminQuestions.approve")}
                    </Button>
                    <Button size="sm" variant="secondary" disabled={actionId != null} onClick={() => setSendingBack(q.version_id)}>
                      {tr("adminQuestions.reject")}
                    </Button>
                  </>
                )}
                {q.status === "approved" && q.ai_generated && isAdmin && (
                  <Button size="sm" variant="secondary" icon={<Icon.Globe size={16} />} disabled={actionId != null} onClick={() => openShare(q)}>
                    {tr("adminQuestions.shareToGlobalLibrary")}
                  </Button>
                )}
                {isAdmin && (
                  <Button size="sm" variant="ghost" disabled={actionId != null} onClick={() => setRetiring(q)}>
                    {tr("retireQuestion.retire")}
                  </Button>
                )}
                </>)}
              </div>
            </div>
          ))}
        </div>
      )}

      <Dialog
        open={sharing != null}
        onClose={() => setSharing(null)}
        title={tr("adminQuestions.shareToGlobalLibrary")}
        actions={
          <>
            <Button variant="secondary" onClick={() => setSharing(null)} disabled={shareBusy}>
              {tr("adminQuestions.cancel")}
            </Button>
            <Button icon={<Icon.Globe size={16} />} onClick={share} loading={shareBusy} disabled={!shareForm.subject.trim()}>
              {tr("adminQuestions.share")}
            </Button>
          </>
        }
      >
        <div className="stack gap-3">
          <p className="muted text-sm" style={{ margin: 0 }}>
            {tr("adminQuestions.anAnonymousCopyGoesTo")}
          </p>
          <Field label={tr("adminQuestions.subject")} hint={tr("adminQuestions.requiredUsedToMatchThe")}>
            <Input value={shareForm.subject} onChange={(e) => setShareForm({ ...shareForm, subject: e.target.value })} aria-label={tr("adminQuestions.shareSubject")} />
          </Field>
          <Field label={tr("adminQuestions.levelOptional")}>
            <Input value={shareForm.grade} onChange={(e) => setShareForm({ ...shareForm, grade: e.target.value })} aria-label={tr("adminQuestions.shareLevel")} />
          </Field>
          <Field label={tr("adminQuestions.topicsOptional")} hint={tr("adminQuestions.commaSeparated")}>
            <Input value={shareForm.topics} onChange={(e) => setShareForm({ ...shareForm, topics: e.target.value })} aria-label={tr("adminQuestions.shareTopics")} />
          </Field>
        </div>
      </Dialog>

      {tagging && (
        <TagsDialog
          institutionId={institutionId}
          q={tagging}
          onClose={() => setTagging(null)}
          onSaved={(updated) => {
            setTagging(null);
            toast.push(tr("adminQuestions.tagsSaved"), "success");
            setResults((rows) => rows && rows.map((r) => (r.version_id === updated.version_id ? updated : r)));
          }}
        />
      )}

      {editingQ && (
        <QuestionForm
          institutionId={institutionId}
          initial={editingQ}
          onClose={() => setEditingQ(null)}
          oncreated={() => {
            setEditingQ(null);
            toast.push(tr("adminQuestions.savedAsANewDraft"), "success");
            void search();
          }}
        />
      )}

      {creating && (
        <QuestionForm
          institutionId={institutionId}
          onClose={() => setCreating(false)}
          oncreated={() => {
            setCreating(false);
            toast.push(tr("adminQuestions.questionCreatedAsDraft"), "success");
            void search();
          }}
        />
      )}
      <ConfirmDialog
        open={retiring != null}
        onClose={() => setRetiring(null)}
        onConfirm={() => retiring && void setRetired(retiring, true)}
        title={tr("retireQuestion.confirmTitle")}
        message={tr("retireQuestion.confirmMessage")}
        confirmLabel={tr("retireQuestion.retire")}
        tone="danger"
        loading={actionId != null}
      />
      <ConfirmDialog
        open={confirmMany}
        onClose={() => setConfirmMany(false)}
        onConfirm={() => void changeMany(toApprove, "approve")}
        title={tr("many.confirmTitle", { n: toApprove.length })}
        message={tr("many.confirmMessage")}
        confirmLabel={tr("many.approveN", { n: toApprove.length })}
        tone="success"
        loading={manyBusy}
      />
      <Dialog
        open={settingCourse}
        onClose={() => setSettingCourse(false)}
        title={tr("setCourse.title")}
        actions={
          <>
            <Button variant="secondary" onClick={() => setSettingCourse(false)} disabled={manyBusy}>
              {tr("adminQuestions.cancel")}
            </Button>
            <Button onClick={() => void changeMany(toCourse, "course")} loading={manyBusy} disabled={!newCourse}>
              {tr("setCourse.setN", { n: toCourse.length })}
            </Button>
          </>
        }
      >
        <Field label={tr("adminQuestions.course")} hint={tr("setCourse.hint")}>
          <Select value={newCourse} onChange={(e) => setNewCourse(e.target.value)} aria-label={tr("adminQuestions.course")}>
            <option value="">{tr("setCourse.choose")}</option>
            {courses.map((c) => (
              <option key={c.id} value={c.id}>{c.label}</option>
            ))}
          </Select>
        </Field>
      </Dialog>
      <SendBackDialog
        open={sendingBack != null}
        busy={actionId != null}
        onClose={() => setSendingBack(null)}
        onConfirm={(reason) => sendingBack != null && void review(sendingBack, false, reason)}
      />
    </>
  );
}


/** US-42: change a version's Bloom's level and Course Outcome without a new version. */
function TagsDialog({
  institutionId,
  q,
  onClose,
  onSaved,
}: {
  institutionId: number;
  q: QuestionVersion;
  onClose: () => void;
  onSaved: (q: QuestionVersion) => void;
}) {
  const outcomes = useOutcomes(institutionId, q.course_id ?? null);
  const [bloom, setBloom] = useState(q.bloom_level ?? "");
  const [coId, setCoId] = useState(q.co_id ? String(q.co_id) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const updated = await api<QuestionVersion>(`/institutions/${institutionId}/versions/${q.version_id}/tags`, {
        method: "PUT",
        body: { bloom_level: bloom || null, co_id: coId ? Number(coId) : null },
      });
      onSaved(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminQuestions.couldNotSaveTags"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("adminQuestions.bloomsLevelAndCourseOutcome")}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            {tr("adminQuestions.cancel")}
          </Button>
          <Button onClick={() => void save()} loading={busy}>
            {tr("adminQuestions.saveTags")}
          </Button>
        </>
      }
    >
      <div className="stack gap-3">
        <Field label={tr("adminQuestions.bloomsLevel")}>
          <Select value={bloom} onChange={(e) => setBloom(e.target.value)} aria-label={tr("adminQuestions.tagBloomsLevel")}>
            <option value="">{tr("adminQuestions.notTagged")}</option>
            {BLOOM_LEVELS.map((b) => (
              <option key={b.value} value={b.value}>
                {b.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field
          label={tr("adminQuestions.courseOutcome")}
          hint={q.course_id ? undefined : tr("adminQuestions.thisQuestionHasNoCourse")}
        >
          <Select value={coId} onChange={(e) => setCoId(e.target.value)} aria-label={tr("adminQuestions.tagCourseOutcome")} disabled={!q.course_id}>
            <option value="">{tr("adminQuestions.notTagged")}</option>
            {(outcomes.data?.outcomes ?? []).map((o) => (
              <option key={o.id} value={o.id}>
                {o.code}: {o.description.length > 60 ? `${o.description.slice(0, 60)}...` : o.description}
              </option>
            ))}
          </Select>
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
