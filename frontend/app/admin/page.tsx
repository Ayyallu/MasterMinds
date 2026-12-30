"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { InstitutionProfileCard, useInstitutionProfile } from "@/components/Institution";
import { AsyncView, Badge, Card, CardHeader, PageHeader, StatusBadge, useAsync } from "@/components/ui";
import { hasRole, primaryRoleLabel, type Me } from "@/lib/session";
import { tr } from "@/lib/i18n";

/* US-52: each role's dashboard is one request to a summary endpoint. */

type ExamBrief = {
  id: number;
  title: string;
  status: string;
  offering_name: string | null;
  exam_type: string | null;
  start_at: string | null;
  end_at: string | null;
};
type Offering = {
  id: number;
  name: string;
  course_code: string | null;
  course_name: string | null;
  term_name: string | null;
  students: number;
};
type AiBudget = {
  month: string;
  effective_budget_inr: string;
  spent_inr: string;
  reserved_inr: string;
  percent_used: number;
  warning: boolean;
  used_up: boolean;
};
type CollegeDashboard = {
  role: "admin" | "faculty";
  is_hod: boolean;
  exams_by_status: Record<string, number>;
  live_exams: ExamBrief[];
  upcoming_exams: ExamBrief[];
  awaiting_approval: ExamBrief[];
  /** Awaiting exams this person may decide (US-82). */
  to_decide: ExamBrief[];
  draft_exams: ExamBrief[];
  questions_in_review: number;
  /** Versions this person may approve or send back (HoD, College Admin). */
  questions_to_review?: number;
  /** US-119: this person's AI requests that finished since they last looked. */
  ai_finished?: number;
  offerings: Offering[];
  ai_usage: { month: string; jobs: number; questions: number; spent_inr: string; unpriced_jobs: number };
  pending_registrations?: number;
  deletion_requests?: number;
  ai_budget?: AiBudget;
};
type PlatformDashboard = {
  colleges_by_status: Record<string, number>;
  pending_registrations: number;
  new_suggestions?: number;
  pending_requests: { id: number; institution_name: string; requested_code: string; created_at: string }[];
  above_80: { institution_id: number; name: string; code: string; percent_used: number }[];
  recent_events: { id: number; event_type: string; institution_code: string | null; actor_name: string | null; created_at: string }[];
};

export default function AdminOverview() {
  const me = useMe();
  return me.is_super_admin ? <SuperAdminOverview me={me} /> : <CollegeOverview me={me} />;
}

function Tile({ label, value, href }: { label: string; value: ReactNode; href?: string }) {
  const body = (
    <>
      <span className="dash-tile-value">{value}</span>
      <span className="muted text-sm">{label}</span>
    </>
  );
  return href ? (
    <Link className="dash-tile" href={href}>
      {body}
    </Link>
  ) : (
    <div className="dash-tile">{body}</div>
  );
}

function AiFinishedTile({ n }: { n?: number }) {
  return n ? <Tile label={tr("aiJobs.finishedTile")} value={n} href="/admin/ai" /> : null;
}

function Meter({ percent, label }: { percent: number; label: string }) {
  const tone = percent >= 100 ? "danger" : percent >= 80 ? "warn" : "";
  return (
    <div className={`meter ${tone}`} role="meter" aria-label={label} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
      <span style={{ width: `${Math.min(100, percent)}%` }} />
    </div>
  );
}

function when(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
}

function ExamList({ title, exams, empty }: { title: string; exams: ExamBrief[]; empty: string }) {
  return (
    <Card pad={false}>
      <CardHeader title={title} action={<Link href="/admin/exams" className="text-sm">{tr("admin.allExams")}</Link>} />
      {exams.length === 0 ? (
        <p className="card-pad muted text-sm" style={{ margin: 0 }}>{empty}</p>
      ) : (
        <ul className="dash-list">
          {exams.map((e) => (
            <li key={e.id} className="dash-row">
              <div className="stack" style={{ minWidth: 0 }}>
                <Link href={`/admin/exams/${e.id}`} className="strong">{e.title}</Link>
                <span className="muted text-sm">
                  {[e.offering_name, e.exam_type, e.status === "live" ? (e.end_at ? `ends ${when(e.end_at)}` : "") : when(e.start_at)]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </div>
              <StatusBadge status={e.status} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function SuperAdminOverview({ me }: { me: Me }) {
  const state = useAsync(() => api<PlatformDashboard>("/admin/dashboard"), []);
  return (
    <>
      <PageHeader
        title={tr("admin.welcome", { v: me.full_name.split(" ")[0] })}
        subtitle={tr("admin.platformOverviewCollegesRegistrationsAi")}
      />
      <AsyncView state={state}>
        {(d) => !d?.colleges_by_status ? null : (
          <div className="stack gap-6">
            <div className="dash-tiles">
              <Tile label={tr("admin.activeColleges")} value={d.colleges_by_status.active ?? 0} href="/admin/institutions" />
              <Tile label={tr("admin.disabledColleges")} value={d.colleges_by_status.disabled ?? 0} href="/admin/institutions" />
              <Tile label={tr("admin.pendingRegistrations")} value={d.pending_registrations} href="/admin/registrations" />
              {Boolean(d.new_suggestions) && (
                <Tile label={tr("ideas.newOnes")} value={d.new_suggestions} href="/admin/suggestions" />
              )}
              <Tile label={tr("admin.above80AiBudget")} value={d.above_80.length} href="/admin/ai-usage" />
            </div>
            <div className="dash-grid">
              <Card pad={false}>
                <CardHeader title={tr("admin.recentPlatformActivity")} action={<Link href="/admin/audit" className="text-sm">{tr("admin.auditLog")}</Link>} />
                {d.recent_events.length === 0 ? (
                  <p className="card-pad muted text-sm" style={{ margin: 0 }}>{tr("admin.noPlatformActivityYet")}</p>
                ) : (
                  <ul className="dash-list">
                    {d.recent_events.map((e) => (
                      <li key={e.id} className="dash-row">
                        <div className="stack" style={{ minWidth: 0 }}>
                          <span className="strong">{e.event_type}</span>
                          <span className="muted text-sm">
                            {[e.actor_name ?? tr("admin.system"), e.institution_code].filter(Boolean).join(" · ")}
                          </span>
                        </div>
                        <span className="muted text-sm">{when(e.created_at)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              <div className="stack gap-6">
                <Card pad={false}>
                  <CardHeader title={tr("admin.registrationRequests")} action={<Link href="/admin/registrations" className="text-sm">{tr("admin.review")}</Link>} />
                  {d.pending_requests.length === 0 ? (
                    <p className="card-pad muted text-sm" style={{ margin: 0 }}>{tr("admin.noRequestsWaiting")}</p>
                  ) : (
                    <ul className="dash-list">
                      {d.pending_requests.map((r) => (
                        <li key={r.id} className="dash-row">
                          <span className="strong">{r.institution_name}</span>
                          <Badge tone="neutral">{r.requested_code}</Badge>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>
                <Card pad={false}>
                  <CardHeader title={tr("admin.collegesAbove80AiBudget")} action={<Link href="/admin/ai-usage" className="text-sm">{tr("admin.aiUsage")}</Link>} />
                  {d.above_80.length === 0 ? (
                    <p className="card-pad muted text-sm" style={{ margin: 0 }}>{tr("admin.everyCollegeIsUnder80")}</p>
                  ) : (
                    <ul className="dash-list">
                      {d.above_80.map((c) => (
                        <li key={c.institution_id} className="dash-row" style={{ flexDirection: "column", alignItems: "stretch" }}>
                          <div className="row between">
                            <span className="strong">{c.name}</span>
                            <span className="text-sm">{c.percent_used}%</span>
                          </div>
                          <Meter percent={c.percent_used} label={tr("admin.aiBudgetUsed", { name: c.name })} />
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>
              </div>
            </div>
          </div>
        )}
      </AsyncView>
    </>
  );
}

/** A Central Academic Reviewer works for the shared library, not for a college. */
function ReviewerOverview({ me }: { me: Me }) {
  const waiting = useAsync(() => api<unknown[]>("/global/library/search", { method: "POST", body: { status: "in_review" } }), []);
  return (
    <>
      <PageHeader title={tr("admin.welcome", { v: me.full_name.split(" ")[0] })} subtitle={tr("admin.reviewerSubtitle")} />
      <AsyncView state={waiting}>
        {(rows) => (
          <div className="dash-tiles">
            <Tile label={tr("admin.questionsToReview")} value={rows.length} href="/admin/global?status=in_review" />
          </div>
        )}
      </AsyncView>
      <div style={{ marginTop: "var(--s-6)" }}>
        <Link href="/admin/global" className="btn btn-primary">{tr("admin.openLibrary")}</Link>
      </div>
    </>
  );
}

function CollegeOverview({ me }: { me: Me }) {
  const institutionId = me.active_institution_id;
  const isAdmin = me.roles.includes("institution_admin");
  const profile = useInstitutionProfile(institutionId);
  const state = useAsync(
    () =>
      institutionId
        ? api<CollegeDashboard>(`/institutions/${institutionId}/dashboard`)
        : Promise.resolve(null as CollegeDashboard | null),
    [institutionId],
  );

  if (!institutionId && hasRole(me, "central_academic_reviewer")) return <ReviewerOverview me={me} />;
  if (!institutionId) {
    return (
      <>
        <PageHeader title={tr("admin.welcome", { v: me.full_name.split(" ")[0] })} />
        <Card>
          <p className="muted">
            {tr("admin.noCollegeIsLinkedTo")}
          </p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title={tr("admin.welcome", { v: me.full_name.split(" ")[0] })}
        subtitle={
          isAdmin
            ? tr("admin.collegeOverviewApprovalsLiveExams")
            : tr("admin.overviewYourCoursesExamsQuestions", { primaryRoleLabel: primaryRoleLabel(me) })
        }
      />
      <AsyncView state={state}>
        {(d) => (d?.exams_by_status ? isAdmin ? <AdminBody d={d} /> : <FacultyBody d={d} /> : null)}
      </AsyncView>
      {profile.data && (
        <div style={{ marginTop: "var(--s-8)" }}>
          <InstitutionProfileCard profile={profile.data} canEditLogo={isAdmin} onChanged={() => void profile.reload()} />
        </div>
      )}
    </>
  );
}

function AdminBody({ d }: { d: CollegeDashboard }) {
  const b = d.ai_budget;
  return (
    <div className="stack gap-6">
      <div className="dash-tiles">
        <Tile label={tr("admin.awaitingApproval")} value={d.exams_by_status.awaiting_approval ?? 0} href="/admin/exams" />
        <Tile label={tr("admin.liveNow")} value={d.exams_by_status.live ?? 0} href="/admin/exams" />
        <Tile label={tr("admin.pendingRegistrations")} value={d.pending_registrations ?? 0} href="/admin/people" />
        {Boolean(d.deletion_requests) && (
          <Tile label={tr("deletionAdmin.title")} value={d.deletion_requests ?? 0} href="/admin/deletion-requests" />
        )}
        <Tile label={tr("admin.questionsInReview")} value={d.questions_in_review} href="/admin/questions?status=in_review" />
        <AiFinishedTile n={d.ai_finished} />
        {b && <Tile label={tr("admin.aiBudgetUsed2")} value={`${b.percent_used}%`} href="/admin/ai-usage" />}
      </div>
      <div className="dash-grid">
        <div className="stack gap-6">
          <ExamList title={tr("admin.examsAwaitingApproval")} exams={d.awaiting_approval} empty={tr("admin.nothingIsWaitingForApproval")} />
          <ExamList title={tr("admin.liveExams")} exams={d.live_exams} empty={tr("admin.noExamIsLiveRight")} />
          <ExamList title={tr("admin.comingUp")} exams={d.upcoming_exams} empty={tr("admin.noExamsAreScheduled")} />
        </div>
        <div className="stack gap-6">
          {b && (
            <Card pad={false}>
              <CardHeader title={tr("admin.aiBudgetThisMonth")} action={<Link href="/admin/ai-usage" className="text-sm">{tr("admin.details")}</Link>} />
              <div className="card-pad stack gap-3">
                <div className="row between">
                  <span className="strong">
                    {tr("admin.of", { spent_inr: b.spent_inr, effective_budget_inr: b.effective_budget_inr })}
                  </span>
                  <span className="text-sm">{b.percent_used}%</span>
                </div>
                <Meter percent={b.percent_used} label={tr("admin.aiBudgetUsed2")} />
                {b.used_up ? (
                  <Badge tone="danger">{tr("admin.usedUpGenerationIsPaused")}</Badge>
                ) : b.warning ? (
                  <Badge tone="warning">{tr("admin.above80")}</Badge>
                ) : (
                  <span className="muted text-sm">{tr("admin.reservedForRunningJobs", { reserved_inr: b.reserved_inr })}</span>
                )}
              </div>
            </Card>
          )}
          {d.pending_registrations ? (
            <Card>
              <div className="row between">
                <span>
                  <span className="strong">{tr("admin.studentRegistrationWaiting", { n: d.pending_registrations })}</span>
                </span>
                <Link href="/admin/people">{tr("admin.review")}</Link>
              </div>
            </Card>
          ) : null}
          {d.offerings.length > 0 && <OfferingsCard offerings={d.offerings} />}
        </div>
      </div>
    </div>
  );
}

function OfferingsCard({ offerings }: { offerings: Offering[] }) {
  return (
    <Card pad={false}>
      <CardHeader title={tr("admin.myCourseOfferings")} action={<Link href="/admin/courses" className="text-sm">{tr("admin.courses")}</Link>} />
      {offerings.length === 0 ? (
        <p className="card-pad muted text-sm" style={{ margin: 0 }}>{tr("admin.youAreNotTeachingAny")}</p>
      ) : (
        <ul className="dash-list">
          {offerings.map((o) => (
            <li key={o.id} className="dash-row">
              <div className="stack" style={{ minWidth: 0 }}>
                <span className="strong">{o.course_code ? `${o.course_code} ${o.course_name ?? ""}` : o.name}</span>
                <span className="muted text-sm">{[o.term_name, o.name].filter(Boolean).join(" · ")}</span>
              </div>
              <span className="muted text-sm">{tr("admin.students", { students: o.students })}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function FacultyBody({ d }: { d: CollegeDashboard }) {
  const s = d.exams_by_status;
  return (
    <div className="stack gap-6">
      <div className="dash-tiles">
        <Tile label={tr("admin.drafts")} value={s.draft ?? 0} href="/admin/exams" />
        <Tile label={tr("admin.awaitingApproval")} value={s.awaiting_approval ?? 0} href="/admin/exams" />
        <Tile label={tr("admin.scheduled")} value={s.scheduled ?? 0} href="/admin/exams" />
        <Tile label={tr("admin.live")} value={s.live ?? 0} href="/admin/exams" />
        {d.is_hod && (
          <Tile label={tr("admin.questionsToReview")} value={d.questions_to_review ?? 0} href="/admin/questions?status=in_review" />
        )}
        <Tile label={tr("admin.myQuestionsInReview")} value={d.questions_in_review} href="/admin/questions" />
        <AiFinishedTile n={d.ai_finished} />
      </div>
      <div className="dash-grid">
        <div className="stack gap-6">
          <OfferingsCard offerings={d.offerings} />
          <ExamList title={tr("admin.liveExams")} exams={d.live_exams} empty={tr("admin.noneOfYourExamsIs")} />
          <ExamList title={tr("admin.comingUp")} exams={d.upcoming_exams} empty={tr("admin.noExamsAreScheduled")} />
          {d.is_hod && (
            <ExamList title={tr("admin.waitingForYourApproval")} exams={d.to_decide} empty={tr("admin.nothingIsWaitingForApproval")} />
          )}
        </div>
        <Card pad={false}>
          <CardHeader title={tr("admin.aiUseThisMonth")} action={<Link href="/admin/ai" className="text-sm">{tr("admin.aiGeneration")}</Link>} />
          <div className="card-pad stack gap-2">
            <span className="dash-tile-value">₹{d.ai_usage.spent_inr}</span>
            <span className="muted text-sm">
              {tr("admin.jobQuestionGeneratedForYour", { jobs: d.ai_usage.jobs, questions: d.ai_usage.questions })}
            </span>
            {d.ai_usage.unpriced_jobs > 0 && (
              <span className="muted text-sm">{tr("admin.jobSOnAModel", { unpriced_jobs: d.ai_usage.unpriced_jobs })}</span>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
