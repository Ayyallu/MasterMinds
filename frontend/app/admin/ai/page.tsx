"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { GenerateForm, type Job } from "@/components/AiGenerate";
import { JobList } from "@/components/AiJobs";
import { Icon } from "@/components/icons";
import { Alert, Card, CardHeader, PageHeader, Stat } from "@/components/ui";
import { tr } from "@/lib/i18n";

type BudgetStatus = {
  /** US-59: the college uses its own AI key, so the platform budget does not apply. */
  own_key?: boolean;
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
  const [tries, setTries] = useState(0);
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
        <PageHeader title={tr("adminAi.aiGeneration")} />
        <Card>
          <p className="muted">{tr("adminAi.noInstitutionIsLinkedTo")}</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title={tr("adminAi.aiGeneration")}
        subtitle={tr("adminAi.generateReviewedQuestionCandidatesBefore")}
      />
      {budget?.warning && !budget.own_key && (
        <div style={{ marginBottom: "var(--s-6)" }}>
          <Alert tone={budget.used_up ? "error" : "warning"}>
            <strong>{budget.used_up ? tr("adminAi.thisMonthsAiBudgetIs") : tr("adminAi.n80OfThisMonthsAi")}</strong>{" "}{tr("adminAi.ofSpentIncludingRequestsIn", { rupees: rupees(budget.spent_inr), rupees2: rupees(budget.effective_budget_inr), percent_used: budget.percent_used })}
            {budget.used_up
              ? tr("adminAi.newAiGenerationIsPaused")
              : tr("adminAi.reuseQuestionsFromTheLibrary")}
          </Alert>
        </div>
      )}
      {stats && (
        <Card pad={false} style={{ marginBottom: "var(--s-6)" }}>
          <CardHeader title={tr("adminAi.libraryReuse")} action={<Icon.Layers size={18} />} />
          <div className="card-pad grid grid-stats">
            <Stat label={tr("adminAi.reusedFromLibraryNoAi")} value={stats.reused_from_library} icon={<Icon.Globe size={18} />} />
            <Stat label={tr("adminAi.generatedWithAi")} value={stats.ai_generated} icon={<Icon.Sparkles size={18} />} />
            <Stat label={tr("adminAi.sharedToLibrary")} value={stats.shared_to_library} icon={<Icon.CheckCircle size={18} />} />
          </div>
        </Card>
      )}
      <div className="grid grid-cards" style={{ alignItems: "start" }}>
        <GenerateForm
          endpoint={`/institutions/${institutionId}/ai/generate`}
          libraryBase={`/institutions/${institutionId}/library`}
          institutionId={institutionId}
          offeringsPath={`/institutions/${institutionId}/offerings`}
          onJob={(j) => {
            setJob(j);
            loadBudget();
          }}
          onTried={() => setTries((n) => n + 1)}
          onReused={loadStats}
        />
        <JobList
          base={`/institutions/${institutionId}/ai`}
          asked={job}
          tries={tries}
          questionsHref={(j) => `/admin/questions?job=${j.id}`}
          onFinished={() => {
            loadStats();
            loadBudget();
          }}
        />
      </div>
    </>
  );
}
