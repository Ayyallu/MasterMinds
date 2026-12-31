"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { QuestionCard, type QuestionVersion } from "@/components/QuestionView";
import { ExamForm, type EditableExam } from "@/components/ExamForm";
import { ExamCoverage, type Coverage } from "@/components/ExamCoverage";
import { timeZones, useInstitutionProfile } from "@/components/Institution";
import { formatInZone, isoToZonedLocal, zonedLocalToIso } from "@/lib/zonedTime";
import {
  Alert,
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  Dialog,
  Field,
  Input,
  Select,
  LoadingState,
  PageHeader,
  Spinner,
  Stat,
  StatusBadge,
  Textarea,
  useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";
import { bloomLabel } from "@/lib/outcomes";

type Exam = EditableExam & {
  department_id: number | null;
  status: string;
  num_questions: number;
  frozen: boolean;
  start_at: string | null;
  end_at: string | null;
  class_group_name: string | null;
  offering_name: string | null;
  results_published: boolean;
  rejection_reason: string | null;
  rejected_at: string | null;
  original_exam_title?: string | null;
  audience_count?: number | null;
};

const CANCELLABLE = ["draft", "awaiting_approval", "approved", "scheduled"];

export default function ExamDetailPage() {
  const params = useParams<{ examId: string }>();
  const examId = params.examId;
  const me = useMe();
  const toast = useToast();
  const institutionId = me.active_institution_id;
  const isAdmin = me.roles.includes("institution_admin") || me.is_super_admin;

  const [exam, setExam] = useState<Exam | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [acting, setActing] = useState(false);
  const [preview, setPreview] = useState<QuestionVersion[] | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [scheduling, setScheduling] = useState(false);
  const [editing, setEditing] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [confirmArchive, setConfirmArchive] = useState(false);

  const base = `/institutions/${institutionId}/exams/${examId}`;

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api<Exam>(base);
      setExam(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminExamsExamId.couldNotLoadExam"));
    } finally {
      setLoading(false);
    }
  }, [base]);

  useEffect(() => {
    void load();
  }, [load]);

  async function act(path: string, label: string, body?: unknown) {
    setActing(true);
    try {
      const data = await api<Exam>(`${base}${path}`, { method: "POST", body });
      setExam(data);
      toast.push(label, "success");
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminExamsExamId.actionFailed"), "error");
    } finally {
      setActing(false);
    }
  }

  async function loadPreview() {
    setPreviewLoading(true);
    try {
      const [questions, cov] = await Promise.all([
        api<QuestionVersion[]>(`${base}/preview`),
        api<Coverage>(`${base}/coverage`),
      ]);
      setPreview(questions);
      setCoverage(cov);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminExamsExamId.couldNotLoadPreview"), "error");
    } finally {
      setPreviewLoading(false);
    }
  }

  if (loading) return <LoadingState label={tr("adminExamsExamId.loadingExam")} />;
  if (!exam) {
    return (
      <>
        <PageHeader title={tr("adminExamsExamId.exam")} />
        <Alert tone="error">{error ?? tr("adminExamsExamId.examNotFound")}</Alert>
        <div style={{ marginTop: "var(--s-4)" }}>
          <Link href="/admin/exams" className="btn btn-secondary">
            <Icon.ChevronLeft size={16} />{" "}{tr("adminExamsExamId.backToExams")}
          </Link>
        </div>
      </>
    );
  }

  const s = exam.status;
  const practice = exam.exam_type === "Practice";
  const rules = exam.distribution ?? [];
  const planned = rules.reduce((n, r) => n + r.count, 0) + (exam.chosen_question_ids?.length ?? 0);
  // US-33: a Head of Department may approve/reject exams of their department.
  const canDecide =
    isAdmin || (exam.department_id !== null && (me.hod_department_ids ?? []).includes(exam.department_id));
  return (
    <>
      <div style={{ marginBottom: "var(--s-4)" }}>
        <Link href="/admin/exams" className="row gap-1 text-sm muted" style={{ width: "fit-content" }}>
          <Icon.ChevronLeft size={16} />{" "}{tr("adminExamsExamId.exams")}
        </Link>
      </div>
      <PageHeader
        title={exam.title}
        subtitle={
          <span className="row gap-2">
            <span className="mono">#{exam.id}</span> · <StatusBadge status={exam.status} />
            {exam.frozen && <span className="badge badge-neutral">{tr("adminExamsExamId.frozen")}</span>}
          </span>
        }
        actions={
          <div className="row gap-2 wrap">
            {acting && <Spinner />}
            {s === "draft" && (
              <>
                <Button variant="secondary" icon={<Icon.Pencil size={16} />} disabled={acting} onClick={() => setEditing(true)}>{tr("adminExamsExamId.edit")}</Button>
                <Button disabled={acting} onClick={() => act(tr("adminExamsExamId.submit"), tr("adminExamsExamId.submittedForApproval"))}>{tr("adminExamsExamId.submitForApproval")}</Button>
              </>
            )}
            {s === "awaiting_approval" && canDecide && (
              <>
                <Button variant="success" icon={<Icon.Check size={16} />} disabled={acting} onClick={() => act(tr("adminExamsExamId.approve2"), tr("adminExamsExamId.examApproved"))}>{tr("adminExamsExamId.approve")}</Button>
                <Button variant="secondary" disabled={acting} onClick={() => {
                  setRejectReason("");
                  setRejecting(true);
                }}>{tr("adminExamsExamId.reject")}</Button>
              </>
            )}
            {s === "approved" && isAdmin && <Button disabled={acting} icon={<Icon.Calendar size={16} />} onClick={() => setScheduling(true)}>{tr("adminExamsExamId.schedule")}</Button>}
            {isAdmin && ["approved", "scheduled"].includes(s) && (
              <Button variant="ghost" disabled={acting} onClick={() => act(tr("adminExamsExamId.reopen2"), tr("adminExamsExamId.examReopened"))}>{tr("adminExamsExamId.reopen")}</Button>
            )}
            {isAdmin && ["scheduled", "live"].includes(s) && (
              <Button variant="danger" disabled={acting} onClick={() => setConfirmClose(true)}>{tr("adminExamsExamId.closeExamNow")}</Button>
            )}
            {isAdmin && CANCELLABLE.includes(s) && (
              <Button
                variant="ghost"
                disabled={acting}
                icon={<Icon.Close size={16} />}
                onClick={() => {
                  setCancelReason("");
                  setCancelling(true);
                }}
              >
                {tr("adminExamsExamId.cancelExam")}
              </Button>
            )}
            {isAdmin && s === "published" && (
              <Button variant="secondary" disabled={acting} onClick={() => setConfirmArchive(true)}>{tr("adminExamsExamId.archive")}</Button>
            )}
          </div>
        }
      />

      {exam.rejection_reason && ["draft", "awaiting_approval"].includes(s) && (
        <div style={{ marginBottom: "var(--s-6)" }}>
          <Alert tone="warning">
            <strong>{tr("reviewReason.examSentBack")}</strong> {exam.rejection_reason}
            {exam.rejected_at && (
              <div className="faint text-sm">{formatInZone(exam.rejected_at, exam.timezone)}</div>
            )}
          </Alert>
        </div>
      )}

      <div className="grid grid-stats" style={{ marginBottom: "var(--s-6)" }}>
        <Stat label={exam.num_questions ? tr("adminExamsExamId.questions") : tr("adminExamsExamId.questionsPlanned")} value={exam.num_questions || planned} icon={<Icon.FileText size={18} />} />
        <Stat label={tr("adminExamsExamId.duration")} value={`${exam.duration_minutes}m`} icon={<Icon.Clock size={18} />} />
        <Stat label={tr("adminExamsExamId.attempts")} value={practice ? tr("adminExamsExamId.unlimited") : exam.attempt_limit} icon={<Icon.ClipboardCheck size={18} />} />
        <Stat label={tr("adminExamsExamId.release")} value={practice ? tr("adminExamsExamId.afterEachTry") : exam.result_release_rule === "manual" ? tr("adminExamsExamId.manual") : tr("adminExamsExamId.autoAfterClose")} icon={<Icon.Chart size={18} />} />
      </div>

      <div className="grid grid-cards" style={{ alignItems: "start", marginBottom: "var(--s-6)" }}>
        <Card pad={false}>
          <CardHeader title={tr("adminExamsExamId.configuration")} />
          <div className="card-pad stack gap-3 text-sm">
            <Row label={tr("adminExamsExamId.randomizePerStudent")} value={exam.randomize ? tr("adminExamsExamId.yes") : tr("adminExamsExamId.no")} />
            <Row label={tr("adminExamsExamId.courseOffering")} value={exam.offering_name ?? exam.class_group_name ?? tr("adminExamsExamId.none")} />
            <Row label={tr("adminExamsExamId.examType")} value={exam.exam_type ?? tr("adminExamsExamId.notSet")} />
            {exam.original_exam_id ? (
              <>
                <Row label={tr("adminExamsExamId.supplements")} value={exam.original_exam_title ?? tr("adminExamsExamId.none")} />
                <Row label={tr("adminExamsExamId.passMark")} value={exam.pass_mark != null ? String(exam.pass_mark) : tr("adminExamsExamId.notSet")} />
                <Row label={tr("adminExamsExamId.reaches")} value={tr("adminExamsExamId.studentCount", { n: exam.audience_count ?? 0 })} />
              </>
            ) : (
              <Row label={tr("adminExamsExamId.weightage")} value={exam.weightage != null ? `${exam.weightage}%` : tr("adminExamsExamId.notSet")} />
            )}
            {exam.skill_name && (
              <>
                <Row label={tr("examForm.skillName")} value={exam.skill_name} />
                <Row label={tr("adminExamsExamId.passMark")} value={`${exam.pass_percent}%`} />
              </>
            )}
            {exam.chosen_question_ids && exam.chosen_question_ids.length > 0 && (
              <Row label={tr("examChoice.title")} value={String(exam.chosen_question_ids.length)} />
            )}
            {rules.length > 0 && (
              <Row
                label={tr("adminExamsExamId.questionRules")}
                value={
                  <span className="stack gap-1" data-testid="exam-rules">
                    {rules.map((r, i) => <span key={i}>{ruleText(r)}</span>)}
                  </span>
                }
              />
            )}
            <Row label={tr("adminExamsExamId.timeZone")} value={exam.timezone} />
            <Row label={tr("adminExamsExamId.starts")} value={exam.start_at ? formatInZone(exam.start_at, exam.timezone) : tr("adminExamsExamId.notScheduled")} />
            <Row label={tr("adminExamsExamId.ends")} value={exam.end_at ? formatInZone(exam.end_at, exam.timezone) : tr("adminExamsExamId.notScheduled")} />
          </div>
        </Card>
        <Card pad={false}>
          <CardHeader title={tr("adminExamsExamId.nextSteps")} />
          <div className="card-pad stack gap-3">
            <p className="muted text-sm" style={{ margin: 0 }}>
              {s === "draft" && tr("adminExamsExamId.editTheBlueprintIfNeeded")}
              {s === "awaiting_approval" && tr("adminExamsExamId.awaitingInstitutionAdminApprovalApproval")}
              {s === "approved" && tr("adminExamsExamId.approvedAndFrozenScheduleA")}
              {s === "scheduled" && tr("adminExamsExamId.scheduledStudentsCanAttemptIt")}
              {s === "live" &&
                (exam.result_release_rule === "after_close"
                  ? tr("adminExamsExamId.liveNowWhenItCloses")
                  : tr("adminExamsExamId.liveNowResultsCanBe"))}
              {["closed", "results_pending"].includes(s) &&
                tr("adminExamsExamId.manageScoringAndResultRelease")}
              {s === "published" &&
                tr("adminExamsExamId.resultsArePublishedArchiveThe")}
              {s === "archived" && tr("adminExamsExamId.archivedStudentsKeepAccessTo")}
              {s === "cancelled" && tr("adminExamsExamId.cancelledStudentsNoLongerSee")}
            </p>
            <div className="row gap-2 wrap">
              {s === "live" && (
                <Link href={`/admin/exams/live?exam=${exam.id}`} className="btn btn-primary btn-sm">
                  {tr("live.title")}
                </Link>
              )}
              <Link href={`/admin/results?exam=${exam.id}`} className="btn btn-secondary btn-sm">
                {tr("adminExamsExamId.resultsReports")}{" "}<Icon.ArrowRight size={14} />
              </Link>
            </div>
          </div>
        </Card>
      </div>

      <Card pad={false}>
        <CardHeader
          title={tr("adminExamsExamId.questionPreview")}
          action={
            <Button size="sm" variant="secondary" onClick={loadPreview} loading={previewLoading} icon={<Icon.Search size={16} />}>
              {preview ? tr("adminExamsExamId.refresh") : tr("adminExamsExamId.loadPreview")}
            </Button>
          }
        />
        <div className="card-pad">
          <Alert tone="info">{tr("adminExamsExamId.previewNeverShowsAnswerKeys")}</Alert>
          {coverage && coverage.questions > 0 && (
            <div style={{ marginTop: "var(--s-4)" }}>
              <ExamCoverage coverage={coverage} />
            </div>
          )}
          {preview && (
            <div className="stack gap-4" style={{ marginTop: "var(--s-4)" }}>
              {preview.length === 0 ? (
                <p className="muted text-sm">{tr("adminExamsExamId.noQuestionsPinnedYetQuestions")}</p>
              ) : (
                <>
                  {!exam.frozen && <Alert tone="info">{tr("examChoice.previewBefore")}</Alert>}
                  {preview.map((q, i) => (
                    <div key={q.version_id} className="stack gap-2">
                      {q.unavailable && <Alert tone="warning">{tr("examChoice.unavailableHint")}</Alert>}
                      <QuestionCard q={q} index={i} />
                    </div>
                  ))}
                </>
              )}
            </div>
          )}
        </div>
      </Card>

      {editing && institutionId && (
        <ExamForm
          institutionId={institutionId}
          initial={exam}
          onClose={() => setEditing(false)}
          onCreated={() => {
            setEditing(false);
            toast.push(tr("adminExamsExamId.draftSaved"), "success");
            void load();
          }}
        />
      )}

      <ConfirmDialog
        open={confirmClose}
        onClose={() => setConfirmClose(false)}
        onConfirm={async () => {
          setConfirmClose(false);
          await act(tr("adminExamsExamId.close"), tr("adminExamsExamId.examClosed"));
        }}
        title={tr("adminExamsExamId.closeThisExamNow")}
        message={tr("adminExamsExamId.studentsCanNoLongerStart")}
        confirmLabel={tr("adminExamsExamId.closeExam")}
        tone="danger"
        loading={acting}
      />

      <Dialog
        open={rejecting}
        onClose={() => setRejecting(false)}
        title={tr("reviewReason.sendBackExam")}
        actions={
          <>
            <Button variant="secondary" onClick={() => setRejecting(false)} disabled={acting}>{tr("reviewReason.cancel")}</Button>
            <Button
              loading={acting}
              disabled={rejectReason.trim().length < 3}
              onClick={async () => {
                await act(tr("adminExamsExamId.reject2"), tr("adminExamsExamId.examRejected"), { reason: rejectReason.trim() });
                setRejecting(false);
              }}
            >
              {tr("reviewReason.sendBack")}
            </Button>
          </>
        }
      >
        <Field label={tr("reviewReason.reason")} hint={tr("reviewReason.shownToAuthor")} htmlFor="reject-reason">
          <Textarea
            id="reject-reason"
            rows={3}
            maxLength={500}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
            placeholder={tr("reviewReason.examPlaceholder")}
          />
        </Field>
      </Dialog>

      <Dialog
        open={cancelling}
        onClose={() => setCancelling(false)}
        title={tr("adminExamsExamId.cancelThisExam")}
        actions={
          <>
            <Button variant="secondary" onClick={() => setCancelling(false)} disabled={acting}>{tr("adminExamsExamId.keepExam")}</Button>
            <Button
              variant="danger"
              loading={acting}
              disabled={cancelReason.trim().length < 3}
              onClick={async () => {
                await act(tr("adminExamsExamId.cancel"), tr("adminExamsExamId.examCancelled"), { reason: cancelReason.trim() });
                setCancelling(false);
              }}
            >
              {tr("adminExamsExamId.cancelExam")}
            </Button>
          </>
        }
      >
        <div className="stack gap-3">
          <p className="muted text-sm" style={{ margin: 0 }}>
            {tr("adminExamsExamId.studentsWillNoLongerSee")}
          </p>
          <Field label={tr("adminExamsExamId.reason")} hint={tr("adminExamsExamId.keptInTheAuditLog")} htmlFor="cancel-reason">
            <Textarea
              id="cancel-reason"
              rows={3}
              maxLength={500}
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder={tr("adminExamsExamId.eGExamMovedTo")}
            />
          </Field>
        </div>
      </Dialog>

      <ConfirmDialog
        open={confirmArchive}
        onClose={() => setConfirmArchive(false)}
        onConfirm={async () => {
          setConfirmArchive(false);
          await act(tr("adminExamsExamId.archive2"), tr("adminExamsExamId.examArchived"));
        }}
        title={tr("adminExamsExamId.archiveThisExam")}
        message={tr("adminExamsExamId.itMovesOutOfThe")}
        confirmLabel={tr("adminExamsExamId.archive")}
        tone="primary"
        loading={acting}
      />

      {scheduling && (
        <ScheduleDialog
          base={base}
          institutionId={institutionId}
          timezone={exam.timezone}
          initialStart={exam.start_at}
          initialEnd={exam.end_at}
          onClose={() => setScheduling(false)}
          onScheduled={(data) => {
            setExam(data);
            setScheduling(false);
            toast.push(tr("adminExamsExamId.examScheduled"), "success");
          }}
        />
      )}
    </>
  );
}

const TYPE_KEYS = {
  single_mcq: "examForm.singleChoice",
  multi_mcq: "examForm.multiSelect",
  true_false: "examForm.trueFalse",
  numerical: "examForm.numerical",
  short_answer: "descriptive.shortAnswer",
  essay: "descriptive.essay",
} as const;
const LEVEL_KEYS = { easy: "examForm.easy", medium: "examForm.medium", hard: "examForm.hard" } as const;

/** One blueprint rule as text, for the person who approves (US-33). */
function ruleText(r: Exam["distribution"][number]): string {
  return [
    `${r.count} × ${tr(TYPE_KEYS[r.type as keyof typeof TYPE_KEYS] ?? "examForm.anyType")}`,
    r.difficulty ? tr(LEVEL_KEYS[r.difficulty as keyof typeof LEVEL_KEYS]) : null,
    bloomLabel(r.bloom_level) || null,
    r.co_code ?? null,
    r.topic || (r.topic_id ? tr("questionForm.topic") : null),
  ].filter(Boolean).join(" · ");
}

function Row({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="row between gap-3">
      <span className="muted">{label}</span>
      <span className="strong">{value}</span>
    </div>
  );
}

function ScheduleDialog({
  base,
  institutionId,
  timezone: examZone,
  initialStart,
  initialEnd,
  onClose,
  onScheduled,
}: {
  base: string;
  institutionId: number | undefined;
  timezone: string;
  initialStart: string | null;
  initialEnd: string | null;
  onClose: () => void;
  onScheduled: (exam: Exam) => void;
}) {
  const profile = useInstitutionProfile(institutionId);
  const [timezone, setTimezone] = useState(examZone);
  const [touchedZone, setTouchedZone] = useState(Boolean(initialStart));
  // Unscheduled exams default to the institution's time zone.
  useEffect(() => {
    if (!touchedZone && profile.data?.time_zone) setTimezone(profile.data.time_zone);
  }, [profile.data, touchedZone]);
  const [start, setStart] = useState(initialStart ? isoToZonedLocal(initialStart, examZone) : "");
  const [end, setEnd] = useState(initialEnd ? isoToZonedLocal(initialEnd, examZone) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const data = await api<Exam>(`${base}/schedule`, {
        method: "POST",
        body: {
          start_at: zonedLocalToIso(start, timezone),
          end_at: zonedLocalToIso(end, timezone),
          timezone,
        },
      });
      onScheduled(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminExamsExamId.couldNotScheduleExam"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("adminExamsExamId.scheduleExam")}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            {tr("adminExamsExamId.cancel2")}
          </Button>
          <Button type="submit" form="schedule-form" loading={busy} disabled={!start || !end}>
            {tr("adminExamsExamId.schedule")}
          </Button>
        </>
      }
    >
      <form id="schedule-form" className="stack gap-4" onSubmit={submit}>
        <p className="muted text-sm">
          {tr("adminExamsExamId.enterTimesInTheExams")}{" "}<strong>{timezone}</strong>{tr("adminExamsExamId.studentsSeeTheSameWindow")}
        </p>
        <Field label={tr("adminExamsExamId.timeZone")}>
          <Select
            value={timezone}
            onChange={(e) => {
              setTouchedZone(true);
              setTimezone(e.target.value);
            }}
            aria-label={tr("adminExamsExamId.timeZone")}
          >
            {timeZones(timezone).map((z) => (
              <option key={z} value={z}>{z}</option>
            ))}
          </Select>
        </Field>
        <Field label={tr("adminExamsExamId.start")}>
          <Input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} aria-label={tr("adminExamsExamId.startTime")} required />
        </Field>
        <Field label={tr("adminExamsExamId.end")}>
          <Input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} aria-label={tr("adminExamsExamId.endTime")} required />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </form>
    </Dialog>
  );
}
