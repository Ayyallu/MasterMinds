"use client";

/* US-42: Course Outcomes (CO1, CO2, ...) of a catalogue course. Faculty who
   teach the course, its Head of Department and College Admins can change them;
   other staff see them read-only. */
import { useState } from "react";
import { api } from "@/lib/api";
import { useOutcomes, type Outcome } from "@/lib/outcomes";
import { Icon } from "@/components/icons";
import { Alert, Button, Card, CardHeader, Dialog, Field, Input, Spinner, Table, Textarea, useToast } from "@/components/ui";
import { tr } from "@/lib/i18n";

const msg = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);

export function CourseOutcomes({ institutionId, courseId }: { institutionId: number; courseId: number }) {
  const { data, error, reload } = useOutcomes(institutionId, courseId);
  const toast = useToast();
  const [editing, setEditing] = useState<Outcome | "new" | null>(null);
  const [deleting, setDeleting] = useState<Outcome | null>(null);
  const [busy, setBusy] = useState(false);
  const base = `/institutions/${institutionId}/courses/${courseId}/outcomes`;

  async function remove(o: Outcome) {
    setBusy(true);
    try {
      await api(`${base}/${o.id}`, { method: "DELETE" });
      toast.push(tr("courseOutcomes.deleted", { code: o.code }), "success");
      setDeleting(null);
      reload();
    } catch (err) {
      toast.push(msg(err, tr("courseOutcomes.couldNotDeleteTheOutcome")), "error");
    } finally {
      setBusy(false);
    }
  }

  const canManage = data?.can_manage ?? false;
  return (
    <Card pad={false}>
      <CardHeader
        title={data ? tr("courseOutcomes.courseOutcomes", { course_code: data.course_code }) : tr("courseOutcomes.courseOutcomes2")}
        action={
          canManage ? (
            <Button size="sm" icon={<Icon.Plus size={14} />} onClick={() => setEditing("new")}>
              {tr("courseOutcomes.addOutcome")}
            </Button>
          ) : undefined
        }
      />
      <div className="card-pad stack gap-3">
        {error && <Alert tone="error">{error}</Alert>}
        {!data && !error && <Spinner />}
        {data && data.outcomes.length === 0 && (
          <p className="muted" style={{ margin: 0 }}>
            {tr("courseOutcomes.noCourseOutcomesYet")}{canManage ? tr("courseOutcomes.addCo1Co2AndSo") : ""}
          </p>
        )}
        {data && data.outcomes.length > 0 && (
          <Table columns={[tr("courseOutcomes.code"), tr("courseOutcomes.description"), tr("courseOutcomes.questions"), ...(canManage ? [""] : [])]}>
            {data.outcomes.map((o) => (
              <tr key={o.id}>
                <td className="strong">{o.code}</td>
                <td>{o.description}</td>
                <td>{o.question_count}</td>
                {canManage && (
                  <td>
                    <div className="row gap-2">
                      <Button size="sm" variant="ghost" onClick={() => setEditing(o)} aria-label={tr("courseOutcomes.edit2", { code: o.code })}>
                        {tr("courseOutcomes.edit")}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setDeleting(o)} aria-label={tr("courseOutcomes.delete2", { code: o.code })}>
                        {tr("courseOutcomes.delete")}
                      </Button>
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </Table>
        )}
      </div>
      {editing !== null && (
        <OutcomeDialog
          base={base}
          outcome={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(code) => {
            toast.push(tr("courseOutcomes.saved", { code }), "success");
            setEditing(null);
            reload();
          }}
        />
      )}
      {deleting && (
        <Dialog
          open
          onClose={() => setDeleting(null)}
          title={tr("courseOutcomes.delete3", { code: deleting.code })}
          actions={
            <>
              <Button variant="secondary" onClick={() => setDeleting(null)} disabled={busy}>
                {tr("courseOutcomes.cancel")}
              </Button>
              <Button variant="danger" loading={busy} onClick={() => void remove(deleting)}>
                {tr("courseOutcomes.delete")}
              </Button>
            </>
          }
        >
          <p style={{ margin: 0 }}>{tr("courseOutcomes.outcomesStillUsedByQuestions")}</p>
        </Dialog>
      )}
    </Card>
  );
}

function OutcomeDialog({
  base,
  outcome,
  onClose,
  onSaved,
}: {
  base: string;
  outcome: Outcome | null;
  onClose: () => void;
  onSaved: (code: string) => void;
}) {
  const [code, setCode] = useState(outcome?.code ?? "");
  const [description, setDescription] = useState(outcome?.description ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const saved = await api<Outcome>(outcome ? `${base}/${outcome.id}` : base, {
        method: outcome ? "PUT" : "POST",
        body: { code: code.trim(), description: description.trim() },
      });
      onSaved(saved.code);
    } catch (err) {
      setError(msg(err, tr("courseOutcomes.couldNotSaveTheOutcome")));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={outcome ? tr("courseOutcomes.edit2", { code: outcome.code }) : tr("courseOutcomes.addCourseOutcome")}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            {tr("courseOutcomes.cancel")}
          </Button>
          <Button type="submit" form="outcome-form" loading={busy}>
            {tr("courseOutcomes.save")}
          </Button>
        </>
      }
    >
      <form id="outcome-form" className="stack gap-4" onSubmit={submit}>
        <Field label={tr("courseOutcomes.code")} hint={tr("courseOutcomes.forExampleCo1")}>
          <Input value={code} onChange={(e) => setCode(e.target.value)} required maxLength={16} aria-label={tr("courseOutcomes.code")} />
        </Field>
        <Field label={tr("courseOutcomes.description")}>
          <Textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            required
            maxLength={1000}
            aria-label={tr("courseOutcomes.description")}
            placeholder={tr("courseOutcomes.studentsWillBeAbleTo")}
          />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </form>
    </Dialog>
  );
}
