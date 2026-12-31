"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { usePaged } from "@/lib/paging";
import { formatInZone } from "@/lib/zonedTime";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { ExamForm } from "@/components/ExamForm";
import { Pager } from "@/components/Pager";
import {
  AsyncView,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Input,
  PageHeader,
  Select,
  StatusBadge,
  Table,
  useToast,
} from "@/components/ui";
import { tr } from "@/lib/i18n";

type ExamListRow = {
  id: number;
  title: string;
  status: string;
  class_group_name: string | null;
  offering_name: string | null;
  exam_type: string | null;
  weightage: number | null;
  num_questions: number;
  start_at: string | null;
  end_at: string | null;
  timezone: string;
  results_published: boolean;
};

export default function ExamsPage() {
  const me = useMe();
  const router = useRouter();
  const toast = useToast();
  const institutionId = me.active_institution_id;
  const [creating, setCreating] = useState(false);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  // Archived exams are hidden unless asked for explicitly.
  const exams = usePaged<ExamListRow>(institutionId ? `/institutions/${institutionId}/exams?archived=false` : null, {
    status,
    q: query.trim(),
  });
  const filtered = Boolean(status || query.trim());

  if (!institutionId) {
    return (
      <>
        <PageHeader title={tr("adminExams.exams")} />
        <Card>
          <p className="muted">{tr("adminExams.noInstitutionIsLinkedTo")}</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title={tr("adminExams.exams")}
        subtitle={tr("adminExams.draftSubmitApproveScheduleAnd")}
        actions={
          <Button icon={<Icon.Plus size={16} />} onClick={() => setCreating(true)}>
            {tr("adminExams.createExam")}
          </Button>
        }
      />

      <Card pad={false}>
        <CardHeader
          title={tr("adminExams.allExams")}
          action={
            <div className="row gap-2 wrap">
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={tr("adminExams.searchTitleOrClass")} aria-label={tr("adminExams.searchExams")} style={{ width: 200 }} />
              <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label={tr("adminExams.statusFilter")} style={{ width: 170 }}>
                <option value="">{tr("adminExams.allExceptArchived")}</option>
                {["draft", "awaiting_approval", "approved", "scheduled", "live", "closed", "published", "cancelled", "archived"].map((s) => (
                  <option key={s} value={s}>{s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}</option>
                ))}
              </Select>
            </div>
          }
        />
        <AsyncView
          state={exams}
          isEmpty={(d) => d.items.length === 0}
          empty={
            <EmptyState icon={<Icon.ClipboardCheck size={24} />} title={filtered ? tr("adminExams.noExamsMatch") : tr("adminExams.noExamsYet")}>
              {filtered ? tr("adminExams.tryADifferentSearchOr") : tr("adminExams.createAnExamToGet")}
            </EmptyState>
          }
        >
          {(d) => (
            <>
            <Table columns={[tr("adminExams.title"), tr("adminExams.courseOffering"), tr("adminExams.type"), tr("adminExams.status"), tr("adminExams.window"), ""]}>
              {d.items.map((ex) => (
                <tr key={ex.id}>
                  <td className="strong">{ex.title}</td>
                  <td>{ex.offering_name ?? ex.class_group_name ?? <span className="muted">{tr("adminExams.none")}</span>}</td>
                  <td className="text-sm">
                    {ex.exam_type ? `${ex.exam_type}${ex.weightage != null ? ` · ${ex.weightage}%` : ""}` : <span className="muted">{tr("adminExams.notSet")}</span>}
                  </td>
                  <td><StatusBadge status={ex.status} /></td>
                  <td className="text-sm date-range">
                    {ex.start_at ? `${formatInZone(ex.start_at, ex.timezone)} – ${formatInZone(ex.end_at, ex.timezone)}` : <span className="muted">{tr("adminExams.notScheduled")}</span>}
                  </td>
                  <td style={{ textAlign: "right" }}>
                    <Link href={`/admin/exams/${ex.id}`} className="btn btn-secondary btn-sm">
                      {tr("adminExams.open")}{" "}<Icon.ArrowRight size={14} />
                    </Link>
                  </td>
                </tr>
              ))}
            </Table>
            <Pager page={d} busy={exams.loading} onPage={exams.setPage} />
            </>
          )}
        </AsyncView>
      </Card>

      {creating && (
        <ExamForm
          institutionId={institutionId}
          onClose={() => setCreating(false)}
          onCreated={(exam) => {
            setCreating(false);
            toast.push(tr("adminExams.examDraftCreated"), "success");
            router.push(tr("adminExams.adminExams", { id: exam.id }));
          }}
        />
      )}
    </>
  );
}
