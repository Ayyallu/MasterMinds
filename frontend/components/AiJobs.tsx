"use client";

/* US-119 and US-120: requests for AI questions and how far they are. */
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { JobDetails, type Job } from "./AiGenerate";
import { Icon } from "./icons";
import { Alert, Badge, Button, Card, CardHeader, ConfirmDialog, EmptyState, LoadingState, useToast, type BadgeTone } from "./ui";

const LOOK_EVERY_MS = 5000;

const isOpen = (j: Job) => j.status === "pending" || j.status === "running";

function state(j: Job): { text: string; tone: BadgeTone } {
  switch (j.status) {
    case "pending":
      return { text: tr("aiJobs.waiting"), tone: "warning" };
    case "running":
      return j.cancelling ? { text: tr("aiJobs.cancelling"), tone: "neutral" } : { text: tr("aiJobs.making"), tone: "accent" };
    case "completed":
      return j.partial ? { text: tr("aiJobs.partlyReady"), tone: "warning" } : { text: tr("aiJobs.ready"), tone: "success" };
    case "cancelled":
      return { text: tr("aiJobs.cancelled"), tone: "neutral" };
    default:
      return { text: tr("aiJobs.failed"), tone: "danger" };
  }
}

/** `base` is ".../ai"; `asked` is the request just sent from this page and
    `tries` changes with every attempt to send one. */
export function JobList({
  base,
  asked,
  tries,
  questionsHref,
  onFinished,
}: {
  base: string;
  asked: Job | null;
  tries: number;
  questionsHref?: (job: Job) => string;
  onFinished?: () => void;
}) {
  const toast = useToast();
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [cancelling, setCancelling] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [retried, setRetried] = useState<number | null>(null);
  const openBefore = useRef(0);
  const told = useRef(onFinished);
  told.current = onFinished;

  const load = useCallback(async () => {
    try {
      const rows = await api<Job[]>(`${base}/jobs`);
      setJobs(rows);
      setFailed(false);
      const open = rows.filter(isOpen).length;
      if (open < openBefore.current) told.current?.();
      openBefore.current = open;
    } catch {
      setFailed(true); // the last list stays; the next look may work
    }
  }, [base]);

  useEffect(() => {
    void load();
  }, [load, tries]);

  const waiting = failed || (jobs ?? []).some(isOpen) || (asked != null && isOpen(asked) && !jobs?.some((j) => j.id === asked.id));
  useEffect(() => {
    if (!waiting) return;
    const look = () => {
      if (document.visibilityState === "visible") void load();
    };
    const timer = window.setInterval(look, LOOK_EVERY_MS);
    document.addEventListener("visibilitychange", look);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [waiting, load]);

  async function change(job: Job, step: "cancel" | "retry") {
    setBusy(true);
    try {
      const now = await api<Job>(`${base}/jobs/${job.id}/${step}`, { method: "POST" });
      if (step === "retry") {
        setRetried(now.id);
        toast.push(tr("aiJobs.inQueue"), "success");
      }
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("ui.somethingWentWrong"), "error");
    } finally {
      setBusy(false);
      setCancelling(null);
      await load();
    }
  }

  if (jobs === null && !asked) return failed ? <Alert tone="error">{tr("aiJobs.couldNotLoad")}</Alert> : <LoadingState />;
  const rows = asked && !(jobs ?? []).some((j) => j.id === asked.id) ? [asked, ...(jobs ?? [])] : jobs ?? [];
  const newest = retried ?? asked?.id;

  return (
    <Card pad={false}>
      <CardHeader title={tr("aiJobs.title")} action={<Icon.Clock size={18} />} />
      {failed && (
        <div className="card-pad" style={{ paddingBottom: 0 }}>
          <Alert tone="warning">{tr("aiJobs.couldNotLoad")}</Alert>
        </div>
      )}
      {rows.length === 0 ? (
        <EmptyState icon={<Icon.Sparkles size={24} />} title={tr("aiJobs.none")}>{tr("aiJobs.noneHint")}</EmptyState>
      ) : (
        <ul className="dash-list" aria-live="polite">
          {rows.map((j) => (
            <li key={j.id} className="job-row" data-testid={`job-${j.id}`}>
              <JobRow
                job={j}
                open={j.id === newest}
                busy={busy}
                href={j.stored_count > 0 ? questionsHref?.(j) : undefined}
                onCancel={() => setCancelling(j)}
                onRetry={() => void change(j, "retry")}
              />
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={cancelling != null}
        onClose={() => setCancelling(null)}
        onConfirm={() => cancelling && void change(cancelling, "cancel")}
        title={tr("aiJobs.cancelTitle")}
        message={tr(cancelling?.parts_total ? "chapterAi.cancel" : cancelling?.status === "running" ? "aiJobs.cancelRunning" : "aiJobs.cancelWaiting")}
        confirmLabel={tr("aiJobs.cancelConfirm")}
        tone="danger"
        loading={busy}
      />
    </Card>
  );
}

function JobRow({ job, open, busy, href, onCancel, onRetry }: {
  job: Job; open: boolean; busy: boolean; href?: string; onCancel: () => void; onRetry: () => void;
}) {
  const now = state(job);
  const done = Math.min(job.done_count ?? 0, job.requested_count);
  const parts = job.parts_total
    ? tr("chapterAi.parts", { done: job.parts_done ?? 0, total: job.parts_total })
    : null;
  const line =
    job.status === "pending"
      ? job.ahead ? tr("aiJobs.ahead", { n: job.ahead }) : tr("aiJobs.next")
      : job.status === "running"
        ? tr("aiJobs.progress", { done, total: job.requested_count })
        : job.status === "completed" || job.stored_count > 0
          ? tr("aiJobs.stored", { stored: job.stored_count, total: job.requested_count })
          : null;
  return (
    <div className="stack gap-2">
      <div className="row between wrap gap-2">
        <span className="strong break-any">
          {job.subject || tr("aiJobs.general")} · {tr("aiJobs.questions", { n: job.requested_count })}
        </span>
        <Badge tone={now.tone} dot>{now.text}</Badge>
      </div>
      <span className="muted text-sm">
        {[
          job.created_at && new Date(job.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }),
          job.mine === false && job.requested_by_name,
          line,
          job.status !== "pending" && parts,
        ].filter(Boolean).join(" · ")}
      </span>
      {job.status === "running" && (
        <div
          className="meter" role="progressbar" aria-label={tr("aiJobs.making")}
          aria-valuenow={done} aria-valuemin={0} aria-valuemax={job.requested_count}
        >
          <span style={{ width: `${Math.round((100 * done) / Math.max(1, job.requested_count))}%` }} />
        </div>
      )}
      {job.error && <Alert tone={job.status === "completed" ? "warning" : "error"}>{job.error}</Alert>}
      <div className="row wrap gap-2">
        {href && (
          <Link href={href} className="btn btn-secondary btn-sm">
            {tr("aiGenerate.reviewNewCandidates")}{" "}<Icon.ArrowRight size={16} />
          </Link>
        )}
        {job.can_cancel && <Button size="sm" variant="secondary" onClick={onCancel}>{tr("aiJobs.cancel")}</Button>}
        {job.can_retry && <Button size="sm" variant="secondary" disabled={busy} onClick={onRetry}>{tr(job.stored_count > 0 ? "chapterAi.rest" : "aiJobs.retry")}</Button>}
      </div>
      {job.status === "completed" && (
        <details open={open}>
          <summary className="text-sm">{tr("aiJobs.details")}</summary>
          <JobDetails job={job} />
        </details>
      )}
    </div>
  );
}
