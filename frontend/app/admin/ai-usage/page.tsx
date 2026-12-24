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
import { tr } from "@/lib/i18n";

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
  history: { month: string; spent_inr: string; topup_inr: string; job_count: number; chat_inr?: string }[];
  month: string;
  by_faculty: FacultyRow[];
  by_course: CourseRow[];
  unpriced_jobs: number;
  /** US-63: missing while the server has no chatbot. */
  chatbot?: {
    questions: number;
    spent_inr: string;
    by_course: { course_id: number | null; code: string | null; name: string | null; questions: number; spent_inr: string }[];
  } | null;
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

const BUDGET_MSG = () => tr("adminAiUsage.enterABudgetBetween0");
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
            title={tr("adminAiUsage.aiUsage", { name: college.name })}
            subtitle={tr("adminAiUsage.spendAgainstThisCollegesBudget")}
            actions={
              <Button variant="secondary" onClick={() => setCollege(null)}>
                {tr("adminAiUsage.allColleges")}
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
          title={tr("adminAiUsage.aiUsage2")}
          subtitle={tr("adminAiUsage.thisMonthsAiSpendFor")}
        />
        <PlatformView onOpen={(id, name) => setCollege({ id, name })} />
      </>
    );
  }

  const institutionId = me.active_institution_id;
  return (
    <>
      <PageHeader
        title={tr("adminAiUsage.aiUsage2")}
        subtitle={tr("adminAiUsage.whereYourCollegesAiBudget")}
      />
      {institutionId ? (
        <CollegeView institutionId={institutionId} />
      ) : (
        <Card>
          <p className="muted">{tr("adminAiUsage.noCollegeIsLinkedTo")}</p>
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
        const chat = u.chatbot;
        return (
          <div className="stack gap-6">
            {c.warning && (
              <Alert tone={c.used_up ? "error" : "warning"}>
                {c.used_up ? tr("adminAiUsage.thisMonthsAiBudgetIs") : tr("adminAiUsage.n80OfThisMonthsAi")}
              </Alert>
            )}
            <Card pad={false}>
              <CardHeader title={tr("adminAiUsage.thisMonth", { monthLabel: monthLabel(c.month) })} action={<Icon.Sparkles size={18} />} />
              <div className="card-pad grid grid-stats">
                <Stat
                  label={tr("adminAiUsage.spent")}
                  value={rupees(c.spent_inr)}
                  foot={
                    <Badge tone={percentTone(c.percent_used)}>{tr("adminAiUsage.ofBudget", { percent_used: c.percent_used })}</Badge>
                  }
                />
                <Stat
                  label={tr("adminAiUsage.budget")}
                  value={rupees(c.effective_budget_inr)}
                  foot={Number(c.topup_inr) > 0 ? tr("adminAiUsage.includesTopUp", { rupees: rupees(c.topup_inr) }) : tr("adminAiUsage.monthlyBudget")}
                />
                <Stat
                  label={tr("adminAiUsage.remaining")}
                  value={rupees(
                    Math.max(0, Number(c.effective_budget_inr) - Number(c.spent_inr) - Number(c.reserved_inr)),
                  )}
                  foot={Number(c.reserved_inr) > 0 ? tr("adminAiUsage.heldByRunningJobs", { rupees: rupees(c.reserved_inr) }) : undefined}
                />
              </div>
            </Card>

            <Card pad={false}>
              <CardHeader title={tr("adminAiUsage.last6Months")} />
              <Table columns={[tr("adminAiUsage.month"), tr("adminAiUsage.spent"), ...(chat ? [tr("adminAiUsage.ofWhichChatbot")] : []), tr("adminAiUsage.topUps"), tr("adminAiUsage.jobs")]}>
                {[...u.history].reverse().map((h) => (
                  <tr key={h.month}>
                    <td>{monthLabel(h.month)}</td>
                    <td>{rupees(h.spent_inr)}</td>
                    {chat && <td>{rupees(h.chat_inr ?? 0)}</td>}
                    <td>{Number(h.topup_inr) > 0 ? rupees(h.topup_inr) : tr("adminAiUsage.none")}</td>
                    <td>{h.job_count}</td>
                  </tr>
                ))}
              </Table>
            </Card>

            <Card>
              <div className="row between wrap gap-3">
                <span className="strong">{tr("adminAiUsage.breakdownFor", { selected })}</span>
                <Field label={tr("adminAiUsage.month")} htmlFor="usage-month">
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
                  {tr("adminAiUsage.jobRanOnAModel", { unpriced_jobs: u.unpriced_jobs })}
                </p>
              )}
            </Card>

            <Card pad={false}>
              <CardHeader title={tr("adminAiUsage.byFacultyMember")} action={<Icon.Users size={18} />} />
              {u.by_faculty.length === 0 ? (
                <EmptyState icon={<Icon.Users size={24} />} title={tr("adminAiUsage.noAiGeneration")}>
                  {tr("adminAiUsage.noOneGeneratedQuestionsIn", { selected })}
                </EmptyState>
              ) : (
                <Table columns={[tr("adminAiUsage.facultyMember"), tr("adminAiUsage.spent"), tr("adminAiUsage.jobs"), tr("adminAiUsage.questionsStored")]}>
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
              <CardHeader title={tr("adminAiUsage.byCourse")} action={<Icon.Book size={18} />} />
              {u.by_course.length === 0 ? (
                <EmptyState icon={<Icon.Book size={24} />} title={tr("adminAiUsage.noAiGeneration")}>
                  {tr("adminAiUsage.noQuestionsWereGeneratedFor", { selected })}
                </EmptyState>
              ) : (
                <Table columns={[tr("adminAiUsage.course"), tr("adminAiUsage.spent"), tr("adminAiUsage.jobs"), tr("adminAiUsage.questionsStored")]}>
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

            {chat && (
              <Card pad={false}>
                <CardHeader title={tr("adminAiUsage.chatbot")} action={<Icon.Sparkles size={18} />} />
                {chat.by_course.length === 0 ? (
                  <EmptyState icon={<Icon.Sparkles size={24} />} title={tr("adminAiUsage.noChatbot")}>
                    {tr("adminAiUsage.noChatbotIn", { selected })}
                  </EmptyState>
                ) : (
                  <Table columns={[tr("adminAiUsage.course"), tr("adminAiUsage.spent"), tr("adminAiUsage.questionsAsked")]}>
                    {chat.by_course.map((r) => (
                      <tr key={r.course_id ?? "college"}>
                        <td>{r.course_id === null ? tr("adminAiUsage.collegeInformation") : <><span className="mono">{r.code}</span> {r.name}</>}</td>
                        <td>{rupees(r.spent_inr)}</td>
                        <td>{r.questions}</td>
                      </tr>
                    ))}
                    <tr>
                      <td className="strong">{tr("adminAiUsage.chatbotTotal")}</td>
                      <td className="strong">{rupees(chat.spent_inr)}</td>
                      <td className="strong">{chat.questions}</td>
                    </tr>
                  </Table>
                )}
              </Card>
            )}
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
              <CardHeader title={tr("adminAiUsage.overview")} action={<Icon.Chart size={18} />} />
              <div className="card-pad grid grid-stats">
                <Stat label={tr("adminAiUsage.collegesSpendThisMonth")} value={rupees(u.colleges_spent_inr)} />
                <Stat
                  label={tr("adminAiUsage.collegesAtOrAbove80")}
                  value={hot.length}
                  foot={hot.length ? hot.map((c) => c.name).join(", ") : tr("adminAiUsage.none")}
                />
                <Stat
                  label={tr("adminAiUsage.globalLibrary", { monthLabel: monthLabel(g.month) })}
                  value={rupees(g.spent_inr)}
                  foot={
                    g.budget_inr === null ? (
                      tr("adminAiUsage.noPlatformBudgetSet")
                    ) : (
                      <Badge tone={percentTone(g.percent_used ?? 0)}>
                        {tr("adminAiUsage.of", { percent_used: g.percent_used, rupees: rupees(g.budget_inr) })}
                      </Badge>
                    )
                  }
                />
              </div>
              <div className="card-pad row between wrap gap-3">
                <span className="muted text-sm">
                  {tr("adminAiUsage.thePlatformBudgetCoversGlobal")}
                  {g.unpriced_jobs > 0 && tr("adminAiUsage.globalJobSHadNo", { unpriced_jobs: g.unpriced_jobs })}
                </span>
                <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>
                  <Icon.Pencil size={14} />{" "}{tr("adminAiUsage.setPlatformBudget")}
                </Button>
              </div>
            </Card>

            <Card pad={false}>
              <CardHeader title={tr("adminAiUsage.spendPerCollegeThisMonth")} />
              {u.colleges.length === 0 ? (
                <EmptyState icon={<Icon.Building size={24} />} title={tr("adminAiUsage.noCollegesYet")}>
                  {tr("adminAiUsage.collegesAppearHereOnceThey")}
                </EmptyState>
              ) : (
                <Table columns={[tr("adminAiUsage.college"), tr("adminAiUsage.spent"), tr("adminAiUsage.budget"), tr("adminAiUsage.used"), tr("adminAiUsage.jobs"), tr("adminAiUsage.actions")]}>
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
                          aria-label={tr("adminAiUsage.viewUsageFor", { name: c.name })}
                        >
                          {tr("adminAiUsage.viewUsage")}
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
                  toast.push(tr("adminAiUsage.platformBudgetSaved"), "success");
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
      setError(BUDGET_MSG());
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
      setError(err instanceof Error ? err.message : tr("adminAiUsage.couldNotSave"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("adminAiUsage.platformBudgetForTheGlobal")}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            {tr("adminAiUsage.cancel")}
          </Button>
          <Button onClick={() => submit()} loading={saving}>
            {tr("adminAiUsage.save")}
          </Button>
        </>
      }
    >
      <form onSubmit={submit} noValidate>
        <Field label={tr("adminAiUsage.monthlyBudget2")} htmlFor="global-budget" error={error} hint={tr("adminAiUsage.leaveEmptyForNoBudget")}>
          <Input id="global-budget" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
        </Field>
      </form>
    </Dialog>
  );
}
