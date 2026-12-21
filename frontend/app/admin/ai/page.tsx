"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { GenerateForm, JobResult, type Job } from "@/components/AiGenerate";
import { Icon } from "@/components/icons";
import { Alert, Card, CardHeader, PageHeader, Stat } from "@/components/ui";

type BudgetStatus = {
  month: string;
  effective_budget_inr: string;
  topup_inr: string;
  spent_inr: string;
  reserved_inr: string;
  percent_used: number;
  warning: boolean;
  used_up: boolean;
};

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const rupees = (v: string) => inr.format(Number(v));

type LibraryStats = {
  reused_from_library: number;
  ai_generated: number;
  shared_to_library: number;
};

export default function AiGenerationPage() {
  const me = useMe();
  const institutionId = me.active_institution_id;
  const [job, setJob] = useState<Job | null>(null);
  const [stats, setStats] = useState<LibraryStats | null>(null);
  const [budget, setBudget] = useState<BudgetStatus | null>(null);

  const loadStats = useCallback(() => {
    if (!institutionId) return;
    api<LibraryStats>(`/institutions/${institutionId}/library/stats`)
      .then(setStats)
      .catch(() => setStats(null));
  }, [institutionId]);

  const loadBudget = useCallback(() => {
    if (!institutionId) return;
    api<BudgetStatus>(`/institutions/${institutionId}/ai/budget`)
      .then(setBudget)
      .catch(() => setBudget(null));
  }, [institutionId]);

  useEffect(loadStats, [loadStats]);
  useEffect(loadBudget, [loadBudget]);

  if (!institutionId) {
    return (
      <>
        <PageHeader title="AI generation" />
        <Card>
          <p className="muted">No institution is linked to your account.</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="AI generation"
        subtitle="Generate reviewed question candidates before an exam. The shared library is checked first so approved questions are reused instead of regenerated."
      />
      {budget?.warning && (
        <div style={{ marginBottom: "var(--s-6)" }}>
          <Alert tone={budget.used_up ? "error" : "warning"}>
            <strong>{budget.used_up ? "This month's AI budget is used up." : "80% of this month's AI budget is used."}</strong>{" "}
            {rupees(budget.spent_inr)} of {rupees(budget.effective_budget_inr)} spent ({budget.percent_used}% including requests in progress).
            {budget.used_up
              ? " New AI generation is paused until next month or until the Super Admin adds a top-up."
              : " Reuse questions from the library where you can, or ask the Super Admin for a top-up."}
          </Alert>
        </div>
      )}
      {stats && (
        <Card pad={false} style={{ marginBottom: "var(--s-6)" }}>
          <CardHeader title="Library reuse" action={<Icon.Layers size={18} />} />
          <div className="card-pad grid grid-stats">
            <Stat label="Reused from library (no AI)" value={stats.reused_from_library} icon={<Icon.Globe size={18} />} />
            <Stat label="Generated with AI" value={stats.ai_generated} icon={<Icon.Sparkles size={18} />} />
            <Stat label="Shared to library" value={stats.shared_to_library} icon={<Icon.CheckCircle size={18} />} />
          </div>
        </Card>
      )}
      <div className="grid grid-cards" style={{ alignItems: "start" }}>
        <GenerateForm
          endpoint={`/institutions/${institutionId}/ai/generate`}
          libraryBase={`/institutions/${institutionId}/library`}
          offeringsPath={`/institutions/${institutionId}/offerings`}
          onJob={(j) => {
            setJob(j);
            loadStats();
            loadBudget();
          }}
          onReused={loadStats}
        />
        {job && <JobResult job={job} reviewHref="/admin/questions" />}
      </div>
    </>
  );
}
