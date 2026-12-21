"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { api } from "@/lib/api";
import { formatInZone } from "@/lib/zonedTime";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { ExamForm } from "@/components/ExamForm";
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
  useAsync,
  useToast,
} from "@/components/ui";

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
  const exams = useAsync<ExamListRow[]>(
    () => (institutionId ? api(`/institutions/${institutionId}/exams`) : Promise.resolve([])),
    [institutionId],
  );

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (exams.data ?? []).filter(
      (e) =>
        // Archived exams are hidden unless asked for explicitly.
        (status ? e.status === status : e.status !== "archived") &&
        (!q || e.title.toLowerCase().includes(q) || (e.offering_name ?? e.class_group_name ?? "").toLowerCase().includes(q)),
    );
  }, [exams.data, query, status]);

  if (!institutionId) {
    return (
      <>
        <PageHeader title="Exams" />
        <Card>
          <p className="muted">No institution is linked to your account.</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Exams"
        subtitle="Draft, submit, approve, schedule and manage the full exam lifecycle."
        actions={
          <Button icon={<Icon.Plus size={16} />} onClick={() => setCreating(true)}>
            Create exam
          </Button>
        }
      />

      <Card pad={false}>
        <CardHeader
          title="All exams"
          action={
            <div className="row gap-2 wrap">
              <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search title or class" aria-label="Search exams" style={{ width: 200 }} />
              <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status filter" style={{ width: 170 }}>
                <option value="">All except archived</option>
                {["draft", "awaiting_approval", "approved", "scheduled", "live", "closed", "published", "cancelled", "archived"].map((s) => (
                  <option key={s} value={s}>{s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}</option>
                ))}
              </Select>
            </div>
          }
        />
        <AsyncView
          state={exams}
          isEmpty={() => visible.length === 0}
          empty={
            <EmptyState icon={<Icon.ClipboardCheck size={24} />} title={exams.data?.length ? "No exams match" : "No exams yet"}>
              {exams.data?.length ? "Try a different search or status." : "Create an exam to get started."}
            </EmptyState>
          }
        >
          {() => (
            <Table columns={["Title", "Course offering", "Type", "Status", "Window", ""]}>
              {visible.map((ex) => (
                <tr key={ex.id}>
                  <td className="strong">{ex.title}</td>
                  <td>{ex.offering_name ?? ex.class_group_name ?? <span className="muted">None</span>}</td>
                  <td className="text-sm">
                    {ex.exam_type ? `${ex.exam_type}${ex.weightage != null ? ` · ${ex.weightage}%` : ""}` : <span className="muted">Not set</span>}
                  </td>
                  <td><StatusBadge status={ex.status} /></td>
                  <td className="text-sm">
                    {ex.start_at ? `${formatInZone(ex.start_at, ex.timezone)} – ${formatInZone(ex.end_at, ex.timezone)}` : <span className="muted">Not scheduled</span>}
                  </td>
                  <td style={{ textAlign: "right" }}>
                    <Link href={`/admin/exams/${ex.id}`} className="btn btn-secondary btn-sm">
                      Open <Icon.ArrowRight size={14} />
                    </Link>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </AsyncView>
      </Card>

      {creating && (
        <ExamForm
          institutionId={institutionId}
          onClose={() => setCreating(false)}
          onCreated={(exam) => {
            setCreating(false);
            toast.push("Exam draft created.", "success");
            router.push(`/admin/exams/${exam.id}`);
          }}
        />
      )}
    </>
  );
}
