"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { QuestionCard, SendBackDialog, type QuestionVersion } from "@/components/QuestionView";
import { GenerateForm, type Job } from "@/components/AiGenerate";
import { JobList } from "@/components/AiJobs";
import {
  Alert,
  Button,
  Card,
  Dialog,
  EmptyState,
  Badge,
  Field,
  Input,
  LoadingState,
  PageHeader,
  Select,
  Spinner,
  Tabs,
  useToast,
} from "@/components/ui";
import { useCourseOptions } from "@/lib/outcomes";
import { hasRole } from "@/lib/session";
import { tr } from "@/lib/i18n";

export default function GlobalLibraryPage() {
  const me = useMe();
  const toast = useToast();
  const canReview = hasRole(me, "central_academic_reviewer");
  const [tab, setTab] = useState<"browse" | "generate">("browse");

  const [type, setType] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [status, setStatus] = useState("");
  const [results, setResults] = useState<QuestionVersion[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [tries, setTries] = useState(0);
  const [actionId, setActionId] = useState<number | null>(null);
  const [subject, setSubject] = useState("");
  // Institution staff can adopt approved global questions into their own pool.
  const institutionId = me.active_institution_id;
  // Version id -> the course it is used for (US-114), null when not chosen yet.
  const [adopted, setAdopted] = useState<Map<number, number | null>>(new Map());
  const courses = useCourseOptions(institutionId);
  const [placing, setPlacing] = useState<number | null>(null);
  const [placeCourse, setPlaceCourse] = useState("");

  const loadAdopted = useCallback(async () => {
    if (!institutionId) return;
    try {
      const rows = await api<QuestionVersion[]>(`/institutions/${institutionId}/library/adopted`);
      setAdopted(new Map(rows.map((r) => [r.version_id, r.course_id ?? null])));
    } catch {
      setAdopted(new Map());
    }
  }, [institutionId]);

  useEffect(() => {
    void loadAdopted();
  }, [loadAdopted]);

  async function changePool(versionId: number, courseId: number | null) {
    if (!institutionId) return;
    setActionId(versionId);
    try {
      if (courseId === null) {
        await api(`/institutions/${institutionId}/library/adopted/${versionId}`, { method: "DELETE" });
        toast.push(tr("adminGlobal.removedFromYourExamPool"), "info");
      } else {
        await api(`/institutions/${institutionId}/library/adopt`, { method: "POST", body: { version_ids: [versionId], course_id: courseId } });
        setPlacing(null);
        toast.push(tr("adminGlobal.addedToYourExamPool"), "success");
      }
      await loadAdopted();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminGlobal.couldNotUpdateYourPool"), "error");
    } finally {
      setActionId(null);
    }
  }

  // The reviewer's home page links to the questions that wait for a decision.
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("status") !== "in_review") return;
    setStatus("in_review");
    setLoading(true);
    api<QuestionVersion[]>("/global/library/search", { method: "POST", body: { status: "in_review" } })
      .then(setResults)
      .catch((err) => setError(err instanceof Error ? err.message : tr("adminGlobal.searchFailed")))
      .finally(() => setLoading(false));
  }, []);

  async function search(e?: React.FormEvent) {
    e?.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const body = {
        ...(type ? { type } : {}),
        ...(difficulty ? { difficulty } : {}),
        ...(status ? { status } : {}),
        ...(subject.trim() ? { subject: subject.trim() } : {}),
      };
      setResults(await api<QuestionVersion[]>("/global/library/search", { method: "POST", body }));
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminGlobal.searchFailed"));
    } finally {
      setLoading(false);
    }
  }

  const [sendingBack, setSendingBack] = useState<number | null>(null);

  async function review(versionId: number, approve: boolean, reason?: string) {
    setActionId(versionId);
    try {
      await api(`/global/questions/versions/${versionId}/review?approve=${approve}`, { method: "POST", body: approve ? undefined : { reason } });
      setSendingBack(null);
      toast.push(approve ? tr("adminGlobal.approvedForTheGlobalLibrary") : tr("adminGlobal.rejected"), approve ? "success" : "info");
      await search();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminGlobal.reviewFailed"), "error");
    } finally {
      setActionId(null);
    }
  }

  return (
    <>
      <PageHeader
        title={tr("adminGlobal.globalLibrary")}
        subtitle={
          institutionId
            ? tr("adminGlobal.sharedCentrallyApprovedQuestionsAdd")
            : tr("adminGlobal.sharedCentrallyApprovedQuestionsThat")
        }
      />

      {canReview && (
        <Tabs
          tabs={[
            { id: "browse", label: tr("adminGlobal.browseReview") },
            { id: "generate", label: tr("adminGlobal.generate") },
          ]}
          value={tab}
          onChange={setTab}
        />
      )}

      {tab === "browse" ? (
        <>
          <Card style={{ marginBottom: "var(--s-6)" }}>
            <form className="filters" style={{ margin: 0 }} onSubmit={search}>
              <Field label={tr("adminGlobal.type")}>
                <Select value={type} onChange={(e) => setType(e.target.value)} aria-label={tr("adminGlobal.type")}>
                  <option value="">{tr("adminGlobal.allTypes")}</option>
                  <option value="single_mcq">{tr("adminGlobal.singleChoice")}</option>
                  <option value="multi_mcq">{tr("adminGlobal.multiSelect")}</option>
                  <option value="true_false">{tr("adminGlobal.trueFalse")}</option>
                  <option value="numerical">{tr("adminGlobal.numerical")}</option>
                </Select>
              </Field>
              <Field label={tr("adminGlobal.difficulty")}>
                <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label={tr("adminGlobal.difficulty")}>
                  <option value="">{tr("adminGlobal.any")}</option>
                  <option value="easy">{tr("adminGlobal.easy")}</option>
                  <option value="medium">{tr("adminGlobal.medium")}</option>
                  <option value="hard">{tr("adminGlobal.hard")}</option>
                </Select>
              </Field>
              <Field label={tr("adminGlobal.subject")}>
                <Input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder={tr("adminGlobal.eGPhysics")} aria-label={tr("adminGlobal.subject")} />
              </Field>
              {canReview && (
                <Field label={tr("adminGlobal.status")}>
                  <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label={tr("adminGlobal.status")}>
                    <option value="">{tr("adminGlobal.anyStatus")}</option>
                    <option value="in_review">{tr("adminGlobal.inReview")}</option>
                    <option value="approved">{tr("adminGlobal.approved")}</option>
                    <option value="rejected">{tr("adminGlobal.rejected2")}</option>
                  </Select>
                </Field>
              )}
              <Button type="submit" icon={<Icon.Search size={16} />} loading={loading}>
                {tr("adminGlobal.search")}
              </Button>
            </form>
          </Card>

          {error && <Alert tone="error">{error}</Alert>}

          {loading && results === null ? (
            <LoadingState label={tr("adminGlobal.searchingTheGlobalLibrary")} />
          ) : results === null ? (
            <Card>
              <EmptyState icon={<Icon.Globe size={24} />} title={tr("adminGlobal.searchTheGlobalLibrary")}>
                {tr("adminGlobal.useTheFiltersAboveTo")}
              </EmptyState>
            </Card>
          ) : results.length === 0 ? (
            <Card>
              <EmptyState icon={<Icon.Search size={24} />} title={tr("adminGlobal.noQuestionsMatch")} />
            </Card>
          ) : (
            <div className="stack gap-4">
              {results.map((q) => (
                <div key={q.version_id} className="stack gap-2">
                  <QuestionCard q={q} />
                  {canReview && q.status === "in_review" && (
                    <div className="row gap-2 wrap" style={{ justifyContent: "flex-end" }}>
                      {actionId === q.version_id && <Spinner />}
                      <Button size="sm" variant="success" icon={<Icon.Check size={16} />} disabled={actionId != null} onClick={() => review(q.version_id, true)}>
                        {tr("adminGlobal.approve")}
                      </Button>
                      <Button size="sm" variant="secondary" disabled={actionId != null} onClick={() => setSendingBack(q.version_id)}>
                        {tr("adminGlobal.reject")}
                      </Button>
                    </div>
                  )}
                  {institutionId && q.status === "approved" && (
                    <div className="row gap-2 wrap" style={{ justifyContent: "flex-end" }}>
                      {actionId === q.version_id && <Spinner />}
                      {adopted.has(q.version_id) && <Badge tone="success">{tr("adminGlobal.inYourExamPool")}</Badge>}
                      {adopted.has(q.version_id) && (
                        <>
                          <Badge tone={adopted.get(q.version_id) ? "neutral" : "warning"}>
                            {adopted.get(q.version_id) ? courses.find((c) => c.id === adopted.get(q.version_id))?.label ?? tr("setCourse.other") : tr("setCourse.badge")}
                          </Badge>
                          <Button size="sm" variant="ghost" disabled={actionId != null} onClick={() => { setPlaceCourse(String(adopted.get(q.version_id) ?? "")); setPlacing(q.version_id); }}>
                            {tr("setCourse.set")}
                          </Button>
                        </>
                      )}
                      <Button
                        size="sm"
                        variant={adopted.has(q.version_id) ? "secondary" : "primary"}
                        icon={adopted.has(q.version_id) ? undefined : <Icon.Plus size={16} />}
                        disabled={actionId != null}
                        onClick={() => {
                          if (adopted.has(q.version_id)) void changePool(q.version_id, null);
                          else { setPlaceCourse(""); setPlacing(q.version_id); }
                        }}
                      >
                        {adopted.has(q.version_id) ? tr("adminGlobal.removeFromPool") : tr("adminGlobal.addToMyExamPool")}
                      </Button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        <div className="grid grid-cards" style={{ alignItems: "start" }}>
          <GenerateForm endpoint="/global/ai/generate" global onJob={setJob} onTried={() => setTries((n) => n + 1)} />
          <JobList base="/global/ai" asked={job} tries={tries} />
        </div>
      )}
      <Dialog
        open={placing != null}
        onClose={() => setPlacing(null)}
        title={tr("setCourse.placeTitle")}
        actions={
          <>
            <Button variant="secondary" onClick={() => setPlacing(null)} disabled={actionId != null}>
              {tr("examForm.cancel")}
            </Button>
            <Button loading={actionId != null} disabled={!placeCourse} onClick={() => placing != null && void changePool(placing, Number(placeCourse))}>
              {placing != null && adopted.has(placing) ? tr("setCourse.set") : tr("adminGlobal.addToMyExamPool")}
            </Button>
          </>
        }
      >
        <Field label={tr("adminQuestions.course")} hint={courses.length ? tr("setCourse.placeHint") : tr("setCourse.noCourses")}>
          <Select value={placeCourse} onChange={(e) => setPlaceCourse(e.target.value)} aria-label={tr("adminQuestions.course")}>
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
