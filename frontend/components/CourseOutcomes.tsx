"use client";

/* US-42: Course Outcomes (CO1, CO2, ...) of a catalogue course. Faculty who
   teach the course, its Head of Department and College Admins can change them;
   other staff see them read-only. */
import { useState } from "react";
import { api } from "@/lib/api";
import { useOutcomes, type Outcome } from "@/lib/outcomes";
import { Icon } from "@/components/icons";
import { Alert, Button, Card, CardHeader, Dialog, Field, Input, Spinner, Table, Textarea, useToast } from "@/components/ui";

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
      toast.push(`${o.code} deleted.`, "success");
      setDeleting(null);
      reload();
    } catch (err) {
      toast.push(msg(err, "Could not delete the outcome."), "error");
    } finally {
      setBusy(false);
    }
  }

  const canManage = data?.can_manage ?? false;
  return (
    <Card pad={false}>
      <CardHeader
        title={data ? `Course outcomes: ${data.course_code}` : "Course outcomes"}
        action={
          canManage ? (
            <Button size="sm" icon={<Icon.Plus size={14} />} onClick={() => setEditing("new")}>
              Add outcome
            </Button>
          ) : undefined
        }
      />
      <div className="card-pad stack gap-3">
        {error && <Alert tone="error">{error}</Alert>}
        {!data && !error && <Spinner />}
        {data && data.outcomes.length === 0 && (
          <p className="muted" style={{ margin: 0 }}>
            No course outcomes yet.{canManage ? " Add CO1, CO2 and so on to tag questions and see CO coverage on exams." : ""}
          </p>
        )}
        {data && data.outcomes.length > 0 && (
          <Table columns={["Code", "Description", "Questions", ...(canManage ? [""] : [])]}>
            {data.outcomes.map((o) => (
              <tr key={o.id}>
                <td className="strong">{o.code}</td>
                <td>{o.description}</td>
                <td>{o.question_count}</td>
                {canManage && (
                  <td>
                    <div className="row gap-2">
                      <Button size="sm" variant="ghost" onClick={() => setEditing(o)} aria-label={`Edit ${o.code}`}>
                        Edit
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setDeleting(o)} aria-label={`Delete ${o.code}`}>
                        Delete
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
            toast.push(`${code} saved.`, "success");
            setEditing(null);
            reload();
          }}
        />
      )}
      {deleting && (
        <Dialog
          open
          onClose={() => setDeleting(null)}
          title={`Delete ${deleting.code}?`}
          actions={
            <>
              <Button variant="secondary" onClick={() => setDeleting(null)} disabled={busy}>
                Cancel
              </Button>
              <Button variant="danger" loading={busy} onClick={() => void remove(deleting)}>
                Delete
              </Button>
            </>
          }
        >
          <p style={{ margin: 0 }}>Outcomes still used by questions or exam blueprints cannot be deleted.</p>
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
      setError(msg(err, "Could not save the outcome."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={outcome ? `Edit ${outcome.code}` : "Add course outcome"}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" form="outcome-form" loading={busy}>
            Save
          </Button>
        </>
      }
    >
      <form id="outcome-form" className="stack gap-4" onSubmit={submit}>
        <Field label="Code" hint="For example CO1.">
          <Input value={code} onChange={(e) => setCode(e.target.value)} required maxLength={16} aria-label="Code" />
        </Field>
        <Field label="Description">
          <Textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            required
            maxLength={1000}
            aria-label="Description"
            placeholder="Students will be able to..."
          />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </form>
    </Dialog>
  );
}
