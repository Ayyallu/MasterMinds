"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { GenerateForm, JobResult, type Job } from "@/components/AiGenerate";
import { Icon } from "@/components/icons";
import { Card, CardHeader, PageHeader, Stat } from "@/components/ui";

type LibraryStats = {
  reused_from_library: number;
  ai_generated: number;
  shared_to_library: number;
};

export default function AiGenerationPage() {
  const me = useMe();
  const institutionId = me.institution_ids[0];
  const [job, setJob] = useState<Job | null>(null);
  const [stats, setStats] = useState<LibraryStats | null>(null);

  const loadStats = useCallback(() => {
    if (!institutionId) return;
    api<LibraryStats>(`/institutions/${institutionId}/library/stats`)
      .then(setStats)
      .catch(() => setStats(null));
  }, [institutionId]);

  useEffect(loadStats, [loadStats]);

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
          onJob={(j) => {
            setJob(j);
            loadStats();
          }}
          onReused={loadStats}
        />
        {job && <JobResult job={job} reviewHref="/admin/questions" />}
      </div>
    </>
  );
}
