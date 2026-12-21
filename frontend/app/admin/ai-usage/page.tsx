"use client";

import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import {
  Alert,
  AsyncView,
  Badge,
  Button,
  Card,
  CardHeader,
  Dialog,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Select,
  Stat,
  Table,
  useAsync,
  useToast,
} from "@/components/ui";

type BudgetStatus = {
  month: string;
  budget_inr: string;
  topup_inr: string;
  effective_budget_inr: string;
  spent_inr: string;
  reserved_inr: string;
  percent_used: number;
  warning: boolean;
  used_up: boolean;
};

type Row = { job_count: number; questions: number; spent_inr: string; unpriced_jobs: number };
type FacultyRow = Row & { user_id: number | null; name: string };
type CourseRow = Row & { course_id: number | null; code: string | null; name: string };

type CollegeUsage = {
  institution_id: number;
  name: string;
  current: BudgetStatus;
  history: { month: string; spent_inr: string; topup_inr: string; job_count: number }[];
  month: string;
  by_faculty: FacultyRow[];
  by_course: CourseRow[];
  unpriced_jobs: number;
};

type PlatformCollege = {
  institution_id: number;
  name: string;
  code: string;
  status: string;
  month: string;
  effective_budget_inr: string;
  spent_inr: string;
  reserved_inr: string;
  job_count: number;
  percent_used: number;
  above_80: boolean;
};

type PlatformUsage = {
  colleges: PlatformCollege[];
  above_80: number[];
  colleges_spent_inr: string;
  global_library: {
    month: string;
    budget_inr: string | null;
    spent_inr: string;
    job_count: number;
    unpriced_jobs: number;
    percent_used: number | null;
  };
};

const BUDGET_MSG = "Enter a budget between 0 and 10000000 rupees, or leave it empty";
const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const rupees = (v: string | number) => inr.format(Number(v));

function monthLabel(iso: string): string {
  const [y, m] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString("en-IN", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

function percentTone(pct: number): "danger" | "warning" | "neutral" {
  return pct >= 100 ? "danger" : pct >= 80 ? "warning" : "neutral";
}

export default function AiUsagePage() {
  const me = useMe();
  const [college, setCollege] = useState<{ id: number; name: string } | null>(null);

  if (me.is_super_admin) {
    if (college) {
      return (
        <>
          <PageHeader
            title={`AI usage: ${college.name}`}
            subtitle="Spend against this college's budget, by month, faculty member and course."
            actions={
              <Button variant="secondary" onClick={() => setCollege(null)}>
                All colleges
              </Button>
            }
          />
          <CollegeView institutionId={college.id} />
        </>
      );
    }
    return (
      <>
        <PageHeader
          title="AI usage"
          subtitle="This month's AI spend for every college and for the global library."
        />
        <PlatformView onOpen={(id, name) => setCollege({ id, name })} />
      </>
    );
  }

  const institutionId = me.active_institution_id;
  return (
    <>
      <PageHeader
        title="AI usage"
        subtitle="Where your college's AI budget goes: by month, faculty member and course."
      />
      {institutionId ? (
        <CollegeView institutionId={institutionId} />
      ) : (
        <Card>
          <p className="muted">No college is linked to your account.</p>
        </Card>
      )}
    </>
  );
}

function CollegeView({ institutionId }: { institutionId: number }) {
  const [month, setMonth] = useState<string>("");
  const usage = useAsync<CollegeUsage>(
    () => api<CollegeUsage>(`/institutions/${institutionId}/ai/usage${month ? `?month=${month}` : ""}`),
    [institutionId, month],
  );

  return (
    <AsyncView state={usage}>
      {(u) => {
        const c = u.current;
        const selected = monthLabel(u.month);
        return (
          <div className="stack gap-6">
            {c.warning && (
              <Alert tone={c.used_up ? "error" : "warning"}>
                {c.used_up ? "This month's AI budget is used up." : "80% of this month's AI budget is used."}
              </Alert>
            )}
            <Card pad={false}>
              <CardHeader title={`This month (${monthLabel(c.month)})`} action={<Icon.Sparkles size={18} />} />
              <div className="card-pad grid grid-stats">
                <Stat
                  label="Spent"
                  value={rupees(c.spent_inr)}
                  foot={
                    <Badge tone={percentTone(c.percent_used)}>{c.percent_used}% of budget</Badge>
                  }
                />
                <Stat
                  label="Budget"
                  value={rupees(c.effective_budget_inr)}
                  foot={Number(c.topup_inr) > 0 ? `includes ${rupees(c.topup_inr)} top-up` : "monthly budget"}
                />
                <Stat
                  label="Remaining"
                  value={rupees(
                    Math.max(0, Number(c.effective_budget_inr) - Number(c.spent_inr) - Number(c.reserved_inr)),
                  )}
                  foot={Number(c.reserved_inr) > 0 ? `${rupees(c.reserved_inr)} held by running jobs` : undefined}
                />
              </div>
            </Card>

            <Card pad={false}>
              <CardHeader title="Last 6 months" />
              <Table columns={["Month", "Spent", "Top-ups", "Jobs"]}>
                {[...u.history].reverse().map((h) => (
                  <tr key={h.month}>
                    <td>{monthLabel(h.month)}</td>
                    <td>{rupees(h.spent_inr)}</td>
                    <td>{Number(h.topup_inr) > 0 ? rupees(h.topup_inr) : "None"}</td>
                    <td>{h.job_count}</td>
                  </tr>
                ))}
              </Table>
            </Card>

            <Card>
              <div className="row between wrap gap-3">
                <span className="strong">Breakdown for {selected}</span>
                <Field label="Month" htmlFor="usage-month">
                  <Select id="usage-month" value={u.month.slice(0, 7)} onChange={(e) => setMonth(e.target.value)}>
                    {[...u.history].reverse().map((h) => (
                      <option key={h.month} value={h.month.slice(0, 7)}>
                        {monthLabel(h.month)}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
              {u.unpriced_jobs > 0 && (
                <p className="muted text-sm">
                  {u.unpriced_jobs} job{u.unpriced_jobs === 1 ? "" : "s"} ran on a model with no price, so
                  {u.unpriced_jobs === 1 ? " its" : " their"} cost is not included.
                </p>
              )}
            </Card>

            <Card pad={false}>
              <CardHeader title="By faculty member" action={<Icon.Users size={18} />} />
              {u.by_faculty.length === 0 ? (
                <EmptyState icon={<Icon.Users size={24} />} title="No AI generation">
                  No one generated questions in {selected}.
                </EmptyState>
              ) : (
                <Table columns={["Faculty member", "Spent", "Jobs", "Questions stored"]}>
                  {u.by_faculty.map((f) => (
                    <tr key={f.user_id ?? "removed"}>
                      <td>{f.name}</td>
                      <td>{rupees(f.spent_inr)}</td>
                      <td>{f.job_count}</td>
                      <td>{f.questions}</td>
                    </tr>
                  ))}
                </Table>
              )}
            </Card>

            <Card pad={false}>
              <CardHeader title="By course" action={<Icon.Book size={18} />} />
              {u.by_course.length === 0 ? (
                <EmptyState icon={<Icon.Book size={24} />} title="No AI generation">
                  No questions were generated for a course in {selected}.
                </EmptyState>
              ) : (
                <Table columns={["Course", "Spent", "Jobs", "Questions stored"]}>
                  {u.by_course.map((r) => (
                    <tr key={r.course_id ?? "none"}>
                      <td>
                        {r.code ? <span className="mono">{r.code}</span> : null}
                        {r.code ? " " : null}
                        {r.name}
                      </td>
                      <td>{rupees(r.spent_inr)}</td>
                      <td>{r.job_count}</td>
                      <td>{r.questions}</td>
                    </tr>
                  ))}
                </Table>
              )}
            </Card>
          </div>
        );
      }}
    </AsyncView>
  );
}

function PlatformView({ onOpen }: { onOpen: (id: number, name: string) => void }) {
  const toast = useToast();
  const usage = useAsync<PlatformUsage>(() => api<PlatformUsage>("/admin/ai/usage"), []);
  const [editing, setEditing] = useState(false);

  return (
    <AsyncView state={usage}>
      {(u) => {
        const g = u.global_library;
        const hot = u.colleges.filter((c) => c.above_80);
        return (
          <div className="stack gap-6">
            <Card pad={false}>
              <CardHeader title="Overview" action={<Icon.Chart size={18} />} />
              <div className="card-pad grid grid-stats">
                <Stat label="Colleges' spend this month" value={rupees(u.colleges_spent_inr)} />
                <Stat
                  label="Colleges at or above 80%"
                  value={hot.length}
                  foot={hot.length ? hot.map((c) => c.name).join(", ") : "None"}
                />
                <Stat
                  label={`Global library (${monthLabel(g.month)})`}
                  value={rupees(g.spent_inr)}
                  foot={
                    g.budget_inr === null ? (
                      "No platform budget set"
                    ) : (
                      <Badge tone={percentTone(g.percent_used ?? 0)}>
                        {g.percent_used}% of {rupees(g.budget_inr)}
                      </Badge>
                    )
                  }
                />
              </div>
              <div className="card-pad row between wrap gap-3">
                <span className="muted text-sm">
                  The platform budget covers global library generation. It is shown here but not enforced yet.
                  {g.unpriced_jobs > 0 && ` ${g.unpriced_jobs} global job(s) had no model price.`}
                </span>
                <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>
                  <Icon.Pencil size={14} /> Set platform budget
                </Button>
              </div>
            </Card>

            <Card pad={false}>
              <CardHeader title="Spend per college this month" />
              {u.colleges.length === 0 ? (
                <EmptyState icon={<Icon.Building size={24} />} title="No colleges yet">
                  Colleges appear here once they are created.
                </EmptyState>
              ) : (
                <Table columns={["College", "Spent", "Budget", "Used", "Jobs", "Actions"]}>
                  {u.colleges.map((c) => (
                    <tr key={c.institution_id}>
                      <td>
                        <div className="stack">
                          <span className="strong">{c.name}</span>
                          <span className="muted text-xs mono">{c.code}</span>
                        </div>
                      </td>
                      <td>{rupees(c.spent_inr)}</td>
                      <td>{rupees(c.effective_budget_inr)}</td>
                      <td>
                        <Badge tone={percentTone(c.percent_used)}>{c.percent_used}%</Badge>
                      </td>
                      <td>{c.job_count}</td>
                      <td>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => onOpen(c.institution_id, c.name)}
                          aria-label={`View usage for ${c.name}`}
                        >
                          View usage
                        </Button>
                      </td>
                    </tr>
                  ))}
                </Table>
              )}
            </Card>

            {editing && (
              <GlobalBudgetDialog
                initial={g.budget_inr ?? ""}
                onClose={() => setEditing(false)}
                onSaved={async () => {
                  toast.push("Platform budget saved.", "success");
                  await usage.reload();
                }}
              />
            )}
          </div>
        );
      }}
    </AsyncView>
  );
}

function GlobalBudgetDialog({
  initial,
  onClose,
  onSaved,
}: {
  initial: string;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const [value, setValue] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    const text = value.replace(/,/g, "").trim();
    if (text && (!/^\d+(\.\d{1,2})?$/.test(text) || Number(text) > 10_000_000)) {
      setError(BUDGET_MSG);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api("/admin/ai/global-budget", {
        method: "PUT",
        body: { global_monthly_budget_inr: text || null },
      });
      await onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title="Platform budget for the global library"
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={() => submit()} loading={saving}>
            Save
          </Button>
        </>
      }
    >
      <form onSubmit={submit} noValidate>
        <Field label="Monthly budget (₹)" htmlFor="global-budget" error={error} hint="Leave empty for no budget.">
          <Input id="global-budget" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
        </Field>
      </form>
    </Dialog>
  );
}
