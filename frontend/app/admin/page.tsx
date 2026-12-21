"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { InstitutionProfileCard, useInstitutionProfile } from "@/components/Institution";
import { AsyncView, Badge, Card, CardHeader, PageHeader, StatusBadge, useAsync } from "@/components/ui";
import { primaryRoleLabel, type Me } from "@/lib/session";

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
  draft_exams: ExamBrief[];
  questions_in_review: number;
  offerings: Offering[];
  ai_usage: { month: string; jobs: number; questions: number; spent_inr: string; unpriced_jobs: number };
  pending_registrations?: number;
  ai_budget?: AiBudget;
};
type PlatformDashboard = {
  colleges_by_status: Record<string, number>;
  pending_registrations: number;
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
      <CardHeader title={title} action={<Link href="/admin/exams" className="text-sm">All exams</Link>} />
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
        title={`Welcome, ${me.full_name.split(" ")[0]}`}
        subtitle="Platform overview: colleges, registrations, AI budgets and recent platform activity."
      />
      <AsyncView state={state}>
        {(d) => !d?.colleges_by_status ? null : (
          <div className="stack gap-6">
            <div className="dash-tiles">
              <Tile label="Active colleges" value={d.colleges_by_status.active ?? 0} href="/admin/institutions" />
              <Tile label="Disabled colleges" value={d.colleges_by_status.disabled ?? 0} href="/admin/institutions" />
              <Tile label="Pending registrations" value={d.pending_registrations} href="/admin/registrations" />
              <Tile label="Above 80% AI budget" value={d.above_80.length} href="/admin/ai-usage" />
            </div>
            <div className="dash-grid">
              <Card pad={false}>
                <CardHeader title="Recent platform activity" action={<Link href="/admin/audit" className="text-sm">Audit log</Link>} />
                {d.recent_events.length === 0 ? (
                  <p className="card-pad muted text-sm" style={{ margin: 0 }}>No platform activity yet.</p>
                ) : (
                  <ul className="dash-list">
                    {d.recent_events.map((e) => (
                      <li key={e.id} className="dash-row">
                        <div className="stack" style={{ minWidth: 0 }}>
                          <span className="strong">{e.event_type}</span>
                          <span className="muted text-sm">
                            {[e.actor_name ?? "System", e.institution_code].filter(Boolean).join(" · ")}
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
                  <CardHeader title="Registration requests" action={<Link href="/admin/registrations" className="text-sm">Review</Link>} />
                  {d.pending_requests.length === 0 ? (
                    <p className="card-pad muted text-sm" style={{ margin: 0 }}>No requests waiting.</p>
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
                  <CardHeader title="Colleges above 80% AI budget" action={<Link href="/admin/ai-usage" className="text-sm">AI usage</Link>} />
                  {d.above_80.length === 0 ? (
                    <p className="card-pad muted text-sm" style={{ margin: 0 }}>Every college is under 80% this month.</p>
                  ) : (
                    <ul className="dash-list">
                      {d.above_80.map((c) => (
                        <li key={c.institution_id} className="dash-row" style={{ flexDirection: "column", alignItems: "stretch" }}>
                          <div className="row between">
                            <span className="strong">{c.name}</span>
                            <span className="text-sm">{c.percent_used}%</span>
                          </div>
                          <Meter percent={c.percent_used} label={`${c.name} AI budget used`} />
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

  if (!institutionId) {
    return (
      <>
        <PageHeader title={`Welcome, ${me.full_name.split(" ")[0]}`} />
        <Card>
          <p className="muted">
            No college is linked to your account yet. Ask your Super Admin to add you to your college.
          </p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title={`Welcome, ${me.full_name.split(" ")[0]}`}
        subtitle={
          isAdmin
            ? "College overview: approvals, live exams, registrations and the AI budget."
            : `${primaryRoleLabel(me)} overview: your courses, exams, questions in review and AI use.`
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
        <Tile label="Awaiting approval" value={d.exams_by_status.awaiting_approval ?? 0} href="/admin/exams" />
        <Tile label="Live now" value={d.exams_by_status.live ?? 0} href="/admin/exams" />
        <Tile label="Pending registrations" value={d.pending_registrations ?? 0} href="/admin/people" />
        <Tile label="Questions in review" value={d.questions_in_review} href="/admin/questions" />
        {b && <Tile label="AI budget used" value={`${b.percent_used}%`} href="/admin/ai-usage" />}
      </div>
      <div className="dash-grid">
        <div className="stack gap-6">
          <ExamList title="Exams awaiting approval" exams={d.awaiting_approval} empty="Nothing is waiting for approval." />
          <ExamList title="Live exams" exams={d.live_exams} empty="No exam is live right now." />
          <ExamList title="Coming up" exams={d.upcoming_exams} empty="No exams are scheduled." />
        </div>
        <div className="stack gap-6">
          {b && (
            <Card pad={false}>
              <CardHeader title="AI budget this month" action={<Link href="/admin/ai-usage" className="text-sm">Details</Link>} />
              <div className="card-pad stack gap-3">
                <div className="row between">
                  <span className="strong">
                    ₹{b.spent_inr} of ₹{b.effective_budget_inr}
                  </span>
                  <span className="text-sm">{b.percent_used}%</span>
                </div>
                <Meter percent={b.percent_used} label="AI budget used" />
                {b.used_up ? (
                  <Badge tone="danger">Used up: generation is paused</Badge>
                ) : b.warning ? (
                  <Badge tone="warning">Above 80%</Badge>
                ) : (
                  <span className="muted text-sm">₹{b.reserved_inr} reserved for running jobs.</span>
                )}
              </div>
            </Card>
          )}
          {d.pending_registrations ? (
            <Card>
              <div className="row between">
                <span>
                  <span className="strong">{d.pending_registrations}</span> student registration
                  {d.pending_registrations === 1 ? "" : "s"} waiting
                </span>
                <Link href="/admin/people">Review</Link>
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
      <CardHeader title="My course offerings" action={<Link href="/admin/courses" className="text-sm">Courses</Link>} />
      {offerings.length === 0 ? (
        <p className="card-pad muted text-sm" style={{ margin: 0 }}>You are not teaching any course offering yet.</p>
      ) : (
        <ul className="dash-list">
          {offerings.map((o) => (
            <li key={o.id} className="dash-row">
              <div className="stack" style={{ minWidth: 0 }}>
                <span className="strong">{o.course_code ? `${o.course_code} ${o.course_name ?? ""}` : o.name}</span>
                <span className="muted text-sm">{[o.term_name, o.name].filter(Boolean).join(" · ")}</span>
              </div>
              <span className="muted text-sm">{o.students} students</span>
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
        <Tile label="Drafts" value={s.draft ?? 0} href="/admin/exams" />
        <Tile label="Awaiting approval" value={s.awaiting_approval ?? 0} href="/admin/exams" />
        <Tile label="Scheduled" value={s.scheduled ?? 0} href="/admin/exams" />
        <Tile label="Live" value={s.live ?? 0} href="/admin/exams" />
        <Tile label="My questions in review" value={d.questions_in_review} href="/admin/questions" />
      </div>
      <div className="dash-grid">
        <div className="stack gap-6">
          <OfferingsCard offerings={d.offerings} />
          <ExamList title="Live exams" exams={d.live_exams} empty="None of your exams is live." />
          <ExamList title="Coming up" exams={d.upcoming_exams} empty="No exams are scheduled." />
          {d.is_hod && (
            <ExamList title="Waiting for your approval" exams={d.awaiting_approval} empty="Nothing is waiting for approval." />
          )}
        </div>
        <Card pad={false}>
          <CardHeader title="AI use this month" action={<Link href="/admin/ai" className="text-sm">AI generation</Link>} />
          <div className="card-pad stack gap-2">
            <span className="dash-tile-value">₹{d.ai_usage.spent_inr}</span>
            <span className="muted text-sm">
              {d.ai_usage.jobs} job{d.ai_usage.jobs === 1 ? "" : "s"}, {d.ai_usage.questions} question
              {d.ai_usage.questions === 1 ? "" : "s"} generated for your courses
            </span>
            {d.ai_usage.unpriced_jobs > 0 && (
              <span className="muted text-sm">{d.ai_usage.unpriced_jobs} job(s) on a model without a price are not counted.</span>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
