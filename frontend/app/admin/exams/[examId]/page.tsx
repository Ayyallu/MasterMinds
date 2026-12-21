"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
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
  const [confirmArchive, setConfirmArchive] = useState(false);

  const base = `/institutions/${institutionId}/exams/${examId}`;

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api<Exam>(base);
      setExam(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load exam.");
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
      toast.push(err instanceof Error ? err.message : "Action failed.", "error");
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
      toast.push(err instanceof Error ? err.message : "Could not load preview.", "error");
    } finally {
      setPreviewLoading(false);
    }
  }

  if (loading) return <LoadingState label="Loading exam…" />;
  if (!exam) {
    return (
      <>
        <PageHeader title="Exam" />
        <Alert tone="error">{error ?? "Exam not found."}</Alert>
        <div style={{ marginTop: "var(--s-4)" }}>
          <Link href="/admin/exams" className="btn btn-secondary">
            <Icon.ChevronLeft size={16} /> Back to exams
          </Link>
        </div>
      </>
    );
  }

  const s = exam.status;
  // US-33: a Head of Department may approve/reject exams of their department.
  const canDecide =
    isAdmin || (exam.department_id !== null && (me.hod_department_ids ?? []).includes(exam.department_id));
  return (
    <>
      <div style={{ marginBottom: "var(--s-4)" }}>
        <Link href="/admin/exams" className="row gap-1 text-sm muted" style={{ width: "fit-content" }}>
          <Icon.ChevronLeft size={16} /> Exams
        </Link>
      </div>
      <PageHeader
        title={exam.title}
        subtitle={
          <span className="row gap-2">
            <span className="mono">#{exam.id}</span> · <StatusBadge status={exam.status} />
            {exam.frozen && <span className="badge badge-neutral">Frozen</span>}
          </span>
        }
        actions={
          <div className="row gap-2 wrap">
            {acting && <Spinner />}
            {s === "draft" && (
              <>
                <Button variant="secondary" icon={<Icon.Pencil size={16} />} disabled={acting} onClick={() => setEditing(true)}>Edit</Button>
                <Button disabled={acting} onClick={() => act("/submit", "Submitted for approval.")}>Submit for approval</Button>
              </>
            )}
            {s === "awaiting_approval" && canDecide && (
              <>
                <Button variant="success" icon={<Icon.Check size={16} />} disabled={acting} onClick={() => act("/approve", "Exam approved.")}>Approve</Button>
                <Button variant="secondary" disabled={acting} onClick={() => act("/reject", "Exam rejected.")}>Reject</Button>
              </>
            )}
            {s === "approved" && isAdmin && <Button disabled={acting} icon={<Icon.Calendar size={16} />} onClick={() => setScheduling(true)}>Schedule</Button>}
            {isAdmin && ["approved", "scheduled"].includes(s) && (
              <Button variant="ghost" disabled={acting} onClick={() => act("/reopen", "Exam reopened.")}>Reopen</Button>
            )}
            {isAdmin && ["scheduled", "live"].includes(s) && (
              <Button variant="danger" disabled={acting} onClick={() => setConfirmClose(true)}>Close exam now</Button>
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
                Cancel exam
              </Button>
            )}
            {isAdmin && s === "published" && (
              <Button variant="secondary" disabled={acting} onClick={() => setConfirmArchive(true)}>Archive</Button>
            )}
          </div>
        }
      />

      <div className="grid grid-stats" style={{ marginBottom: "var(--s-6)" }}>
        <Stat label="Questions" value={exam.num_questions} icon={<Icon.FileText size={18} />} />
        <Stat label="Duration" value={`${exam.duration_minutes}m`} icon={<Icon.Clock size={18} />} />
        <Stat label="Attempts" value={exam.attempt_limit} icon={<Icon.ClipboardCheck size={18} />} />
        <Stat label="Release" value={exam.result_release_rule === "manual" ? "Manual" : "Auto, after close"} icon={<Icon.Chart size={18} />} />
      </div>

      <div className="grid grid-cards" style={{ alignItems: "start", marginBottom: "var(--s-6)" }}>
        <Card pad={false}>
          <CardHeader title="Configuration" />
          <div className="card-pad stack gap-3 text-sm">
            <Row label="Randomize per student" value={exam.randomize ? "Yes" : "No"} />
            <Row label="Course offering" value={exam.offering_name ?? exam.class_group_name ?? "None"} />
            <Row label="Exam type" value={exam.exam_type ?? "Not set"} />
            <Row label="Weightage" value={exam.weightage != null ? `${exam.weightage}%` : "Not set"} />
            <Row label="Time zone" value={exam.timezone} />
            <Row label="Starts" value={exam.start_at ? formatInZone(exam.start_at, exam.timezone) : "Not scheduled"} />
            <Row label="Ends" value={exam.end_at ? formatInZone(exam.end_at, exam.timezone) : "Not scheduled"} />
          </div>
        </Card>
        <Card pad={false}>
          <CardHeader title="Next steps" />
          <div className="card-pad stack gap-3">
            <p className="muted text-sm" style={{ margin: 0 }}>
              {s === "draft" && "Edit the blueprint if needed, then submit the exam for Institution Admin approval. A rejected exam comes back here as a draft so it can be corrected."}
              {s === "awaiting_approval" && "Awaiting Institution Admin approval. Approval selects and freezes the question pool."}
              {s === "approved" && "Approved and frozen. Schedule a window to make it available to students."}
              {s === "scheduled" && "Scheduled. Students can attempt it within the window."}
              {s === "live" &&
                (exam.result_release_rule === "after_close"
                  ? "Live now. When it closes — at the end time, or when you close it — every attempt is scored and results are published automatically."
                  : "Live now. Results can be published once the exam closes — at the end time, or when you close it.")}
              {["closed", "results_pending"].includes(s) &&
                "Manage scoring and result release from Results & reports."}
              {s === "published" &&
                "Results are published. Archive the exam to hide it from the default exam list — students keep their results."}
              {s === "archived" && "Archived. Students keep access to their released results."}
              {s === "cancelled" && "Cancelled. Students no longer see this exam. The reason is kept in the audit log."}
            </p>
            <div>
              <Link href={`/admin/results?exam=${exam.id}`} className="btn btn-secondary btn-sm">
                Results & reports <Icon.ArrowRight size={14} />
              </Link>
            </div>
          </div>
        </Card>
      </div>

      <Card pad={false}>
        <CardHeader
          title="Question preview"
          action={
            <Button size="sm" variant="secondary" onClick={loadPreview} loading={previewLoading} icon={<Icon.Search size={16} />}>
              {preview ? "Refresh" : "Load preview"}
            </Button>
          }
        />
        <div className="card-pad">
          <Alert tone="info">Preview never shows answer keys — exactly as students will see the questions.</Alert>
          {coverage && coverage.questions > 0 && (
            <div style={{ marginTop: "var(--s-4)" }}>
              <ExamCoverage coverage={coverage} />
            </div>
          )}
          {preview && (
            <div className="stack gap-4" style={{ marginTop: "var(--s-4)" }}>
              {preview.length === 0 ? (
                <p className="muted text-sm">No questions pinned yet. Questions are selected on approval.</p>
              ) : (
                preview.map((q, i) => <QuestionCard key={q.version_id} q={q} index={i} />)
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
            toast.push("Draft saved.", "success");
            void load();
          }}
        />
      )}

      <ConfirmDialog
        open={confirmClose}
        onClose={() => setConfirmClose(false)}
        onConfirm={async () => {
          setConfirmClose(false);
          await act("/close", "Exam closed.");
        }}
        title="Close this exam now?"
        message="Students can no longer start or continue it. Attempts in progress are submitted with the answers already saved. This cannot be undone."
        confirmLabel="Close exam"
        tone="danger"
        loading={acting}
      />

      <Dialog
        open={cancelling}
        onClose={() => setCancelling(false)}
        title="Cancel this exam?"
        actions={
          <>
            <Button variant="secondary" onClick={() => setCancelling(false)} disabled={acting}>Keep exam</Button>
            <Button
              variant="danger"
              loading={acting}
              disabled={cancelReason.trim().length < 3}
              onClick={async () => {
                await act("/cancel", "Exam cancelled.", { reason: cancelReason.trim() });
                setCancelling(false);
              }}
            >
              Cancel exam
            </Button>
          </>
        }
      >
        <div className="stack gap-3">
          <p className="muted text-sm" style={{ margin: 0 }}>
            Students will no longer see this exam, and it can&apos;t be scheduled again. This cannot be undone.
          </p>
          <Field label="Reason" hint="Kept in the audit log. At least 3 characters." htmlFor="cancel-reason">
            <Textarea
              id="cancel-reason"
              rows={3}
              maxLength={500}
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="e.g. Exam moved to next term"
            />
          </Field>
        </div>
      </Dialog>

      <ConfirmDialog
        open={confirmArchive}
        onClose={() => setConfirmArchive(false)}
        onConfirm={async () => {
          setConfirmArchive(false);
          await act("/archive", "Exam archived.");
        }}
        title="Archive this exam?"
        message="It moves out of the default exam list (use the Archived filter to find it). Students keep access to their released results."
        confirmLabel="Archive"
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
            toast.push("Exam scheduled.", "success");
          }}
        />
      )}
    </>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="row between">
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
      setError(err instanceof Error ? err.message : "Could not schedule exam.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title="Schedule exam"
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" form="schedule-form" loading={busy} disabled={!start || !end}>
            Schedule
          </Button>
        </>
      }
    >
      <form id="schedule-form" className="stack gap-4" onSubmit={submit}>
        <p className="muted text-sm">
          Enter times in the exam&apos;s time zone, <strong>{timezone}</strong>. Students see the same window.
        </p>
        <Field label="Time zone">
          <Select
            value={timezone}
            onChange={(e) => {
              setTouchedZone(true);
              setTimezone(e.target.value);
            }}
            aria-label="Time zone"
          >
            {timeZones(timezone).map((z) => (
              <option key={z} value={z}>{z}</option>
            ))}
          </Select>
        </Field>
        <Field label="Start">
          <Input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} aria-label="Start time" required />
        </Field>
        <Field label="End">
          <Input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} aria-label="End time" required />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </form>
    </Dialog>
  );
}
