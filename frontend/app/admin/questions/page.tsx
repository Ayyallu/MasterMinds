"use client";

import { useCallback, useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import { QuestionCard, type QuestionVersion } from "@/components/QuestionView";
import {
  Alert,
  Button,
  Card,
  Dialog,
  EmptyState,
  Field,
  Input,
  LoadingState,
  PageHeader,
  Select,
  Spinner,
  useToast,
} from "@/components/ui";
import { QuestionForm } from "@/components/QuestionForm";
import { BLOOM_LEVELS, useCourseOptions, useOutcomes } from "@/lib/outcomes";

export default function QuestionBankPage() {
  const me = useMe();
  const toast = useToast();
  const institutionId = me.active_institution_id;
  const isAdmin = me.roles.includes("institution_admin");

  const [type, setType] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [status, setStatus] = useState("");
  const [results, setResults] = useState<QuestionVersion[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [editingQ, setEditingQ] = useState<QuestionVersion | null>(null);
  const [actionId, setActionId] = useState<number | null>(null);
  const [subjectFilter, setSubjectFilter] = useState("");
  const [sharing, setSharing] = useState<QuestionVersion | null>(null);
  const [shareForm, setShareForm] = useState({ subject: "", grade: "", topics: "" });
  const [shareBusy, setShareBusy] = useState(false);
  // US-42: filter by course, Course Outcome and Bloom's level; retag in place.
  const courses = useCourseOptions(institutionId);
  const [courseFilter, setCourseFilter] = useState("");
  const [coFilter, setCoFilter] = useState("");
  const [bloomFilter, setBloomFilter] = useState("");
  const filterOutcomes = useOutcomes(institutionId, courseFilter ? Number(courseFilter) : null);
  const [tagging, setTagging] = useState<QuestionVersion | null>(null);

  const search = useCallback(
    async (e?: React.FormEvent) => {
      e?.preventDefault();
      if (!institutionId) return;
      setLoading(true);
      setError(null);
      try {
        const body = {
          ...(type ? { type } : {}),
          ...(difficulty ? { difficulty } : {}),
          ...(status ? { status } : {}),
          ...(subjectFilter.trim() ? { subject: subjectFilter.trim() } : {}),
          ...(courseFilter ? { course_id: Number(courseFilter) } : {}),
          ...(coFilter ? { co_id: Number(coFilter) } : {}),
          ...(bloomFilter ? { bloom_level: bloomFilter } : {}),
        };
        setResults(await api<QuestionVersion[]>(`/institutions/${institutionId}/questions/search`, { method: "POST", body }));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Search failed.");
      } finally {
        setLoading(false);
      }
    },
    [institutionId, type, difficulty, status, subjectFilter, courseFilter, coFilter, bloomFilter],
  );

  async function submitForReview(versionId: number) {
    setActionId(versionId);
    try {
      await api(`/institutions/${institutionId}/versions/${versionId}/submit`, { method: "POST" });
      toast.push("Submitted for review.", "success");
      await search();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : "Could not submit.", "error");
    } finally {
      setActionId(null);
    }
  }

  async function review(versionId: number, approve: boolean) {
    setActionId(versionId);
    try {
      await api(`/institutions/${institutionId}/versions/${versionId}/review?approve=${approve}`, { method: "POST" });
      toast.push(approve ? "Version approved." : "Version rejected.", approve ? "success" : "info");
      await search();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : "Review failed.", "error");
    } finally {
      setActionId(null);
    }
  }

  function openShare(q: QuestionVersion) {
    setShareForm({ subject: q.subject ?? "", grade: q.grade ?? "", topics: (q.topics ?? []).join(", ") });
    setSharing(q);
  }

  async function share() {
    if (!sharing) return;
    setShareBusy(true);
    try {
      await api(`/institutions/${institutionId}/versions/${sharing.version_id}/share-global`, {
        method: "POST",
        body: {
          subject: shareForm.subject.trim() || null,
          grade: shareForm.grade.trim() || null,
          topics: shareForm.topics.split(",").map((t) => t.trim()).filter(Boolean),
        },
      });
      toast.push("Shared. It becomes visible to other institutions after central review.", "success");
      setSharing(null);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : "Could not share.", "error");
    } finally {
      setShareBusy(false);
    }
  }

  if (!institutionId) {
    return (
      <>
        <PageHeader title="Question bank" />
        <Card>
          <p className="muted">No institution is linked to your account.</p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Question bank"
        subtitle="Institution-private questions. Editing creates a new immutable version; only approved versions are exam-selectable."
        actions={
          <Button icon={<Icon.Plus size={16} />} onClick={() => setCreating(true)}>
            New question
          </Button>
        }
      />

      <Card style={{ marginBottom: "var(--s-6)" }}>
        <form className="filters" style={{ margin: 0 }} onSubmit={search}>
          <Field label="Type">
            <Select value={type} onChange={(e) => setType(e.target.value)} aria-label="Type">
              <option value="">All types</option>
              <option value="single_mcq">Single choice</option>
              <option value="multi_mcq">Multi select</option>
              <option value="true_false">True / False</option>
              <option value="numerical">Numerical</option>
            </Select>
          </Field>
          <Field label="Difficulty">
            <Select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} aria-label="Difficulty">
              <option value="">Any</option>
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </Select>
          </Field>
          <Field label="Status">
            <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
              <option value="">Any status</option>
              <option value="draft">Draft</option>
              <option value="in_review">In review</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
            </Select>
          </Field>
          <Field label="Subject">
            <Input value={subjectFilter} onChange={(e) => setSubjectFilter(e.target.value)} placeholder="e.g. Physics" aria-label="Subject" />
          </Field>
          <Field label="Course">
            <Select
              value={courseFilter}
              onChange={(e) => {
                setCourseFilter(e.target.value);
                setCoFilter("");
              }}
              aria-label="Course filter"
            >
              <option value="">Any course</option>
              {courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Course outcome">
            <Select value={coFilter} onChange={(e) => setCoFilter(e.target.value)} aria-label="Course outcome filter" disabled={!courseFilter}>
              <option value="">Any outcome</option>
              {(filterOutcomes.data?.outcomes ?? []).map((o) => (
                <option key={o.id} value={o.id}>
                  {o.code}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Bloom's level">
            <Select value={bloomFilter} onChange={(e) => setBloomFilter(e.target.value)} aria-label="Bloom's level filter">
              <option value="">Any level</option>
              {BLOOM_LEVELS.map((b) => (
                <option key={b.value} value={b.value}>
                  {b.label}
                </option>
              ))}
            </Select>
          </Field>
          <Button type="submit" icon={<Icon.Search size={16} />} loading={loading}>
            Search
          </Button>
        </form>
      </Card>

      {error && <Alert tone="error">{error}</Alert>}

      {loading && results === null ? (
        <LoadingState label="Searching questions…" />
      ) : results === null ? (
        <Card>
          <EmptyState icon={<Icon.FileText size={24} />} title="Search the question bank">
            Use the filters above to find questions, or create your first question.
          </EmptyState>
        </Card>
      ) : results.length === 0 ? (
        <Card>
          <EmptyState icon={<Icon.Search size={24} />} title="No questions match">
            Try widening your filters, or create a new question.
          </EmptyState>
        </Card>
      ) : (
        <div className="stack gap-4">
          {results.map((q) => (
            <div key={q.version_id} className="stack gap-2">
              <QuestionCard q={q} />
              <div className="row gap-2 wrap" style={{ justifyContent: "flex-end" }}>
                {actionId === q.version_id && <Spinner />}
                <Button size="sm" variant="ghost" icon={<Icon.Pencil size={16} />} disabled={actionId != null} onClick={() => setEditingQ(q)}>
                  Edit
                </Button>
                {(isAdmin || q.status === "draft" || q.status === "rejected") && (
                  <Button size="sm" variant="ghost" icon={<Icon.Layers size={16} />} disabled={actionId != null} onClick={() => setTagging(q)}>
                    Tags
                  </Button>
                )}
                {q.status === "draft" && (
                  <Button size="sm" variant="secondary" disabled={actionId != null} onClick={() => submitForReview(q.version_id)}>
                    Submit for review
                  </Button>
                )}
                {q.status === "in_review" && (q.can_review ?? isAdmin) && (
                  <>
                    <Button size="sm" variant="success" icon={<Icon.Check size={16} />} disabled={actionId != null} onClick={() => review(q.version_id, true)}>
                      Approve
                    </Button>
                    <Button size="sm" variant="secondary" disabled={actionId != null} onClick={() => review(q.version_id, false)}>
                      Reject
                    </Button>
                  </>
                )}
                {q.status === "approved" && q.ai_generated && isAdmin && (
                  <Button size="sm" variant="secondary" icon={<Icon.Globe size={16} />} disabled={actionId != null} onClick={() => openShare(q)}>
                    Share to global library
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      <Dialog
        open={sharing != null}
        onClose={() => setSharing(null)}
        title="Share to global library"
        actions={
          <>
            <Button variant="secondary" onClick={() => setSharing(null)} disabled={shareBusy}>
              Cancel
            </Button>
            <Button icon={<Icon.Globe size={16} />} onClick={share} loading={shareBusy} disabled={!shareForm.subject.trim()}>
              Share
            </Button>
          </>
        }
      >
        <div className="stack gap-3">
          <p className="muted text-sm" style={{ margin: 0 }}>
            An anonymous copy goes to the shared library. Your institution&apos;s name is not shown, and other
            institutions can use it only after a Central Academic Reviewer approves it. Your own copy is unchanged.
          </p>
          <Field label="Subject" hint="Required — used to match the same subject in other institutions.">
            <Input value={shareForm.subject} onChange={(e) => setShareForm({ ...shareForm, subject: e.target.value })} aria-label="Share subject" />
          </Field>
          <Field label="Level (optional)">
            <Input value={shareForm.grade} onChange={(e) => setShareForm({ ...shareForm, grade: e.target.value })} aria-label="Share level" />
          </Field>
          <Field label="Topics (optional)" hint="Comma-separated.">
            <Input value={shareForm.topics} onChange={(e) => setShareForm({ ...shareForm, topics: e.target.value })} aria-label="Share topics" />
          </Field>
        </div>
      </Dialog>

      {tagging && (
        <TagsDialog
          institutionId={institutionId}
          q={tagging}
          onClose={() => setTagging(null)}
          onSaved={(updated) => {
            setTagging(null);
            toast.push("Tags saved.", "success");
            setResults((rows) => rows && rows.map((r) => (r.version_id === updated.version_id ? updated : r)));
          }}
        />
      )}

      {editingQ && (
        <QuestionForm
          institutionId={institutionId}
          initial={editingQ}
          onClose={() => setEditingQ(null)}
          oncreated={() => {
            setEditingQ(null);
            toast.push("Saved as a new draft version. Submit it for review to use it in exams.", "success");
            void search();
          }}
        />
      )}

      {creating && (
        <QuestionForm
          institutionId={institutionId}
          onClose={() => setCreating(false)}
          oncreated={() => {
            setCreating(false);
            toast.push("Question created as draft.", "success");
            void search();
          }}
        />
      )}
    </>
  );
}


/** US-42: change a version's Bloom's level and Course Outcome without a new version. */
function TagsDialog({
  institutionId,
  q,
  onClose,
  onSaved,
}: {
  institutionId: number;
  q: QuestionVersion;
  onClose: () => void;
  onSaved: (q: QuestionVersion) => void;
}) {
  const outcomes = useOutcomes(institutionId, q.course_id ?? null);
  const [bloom, setBloom] = useState(q.bloom_level ?? "");
  const [coId, setCoId] = useState(q.co_id ? String(q.co_id) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const updated = await api<QuestionVersion>(`/institutions/${institutionId}/versions/${q.version_id}/tags`, {
        method: "PUT",
        body: { bloom_level: bloom || null, co_id: coId ? Number(coId) : null },
      });
      onSaved(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save tags.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title="Bloom's level and course outcome"
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={() => void save()} loading={busy}>
            Save tags
          </Button>
        </>
      }
    >
      <div className="stack gap-3">
        <Field label="Bloom's level">
          <Select value={bloom} onChange={(e) => setBloom(e.target.value)} aria-label="Tag Bloom's level">
            <option value="">Not tagged</option>
            {BLOOM_LEVELS.map((b) => (
              <option key={b.value} value={b.value}>
                {b.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field
          label="Course outcome"
          hint={q.course_id ? undefined : "This question has no course. Edit it to choose one, then pick an outcome."}
        >
          <Select value={coId} onChange={(e) => setCoId(e.target.value)} aria-label="Tag course outcome" disabled={!q.course_id}>
            <option value="">Not tagged</option>
            {(outcomes.data?.outcomes ?? []).map((o) => (
              <option key={o.id} value={o.id}>
                {o.code}: {o.description.length > 60 ? `${o.description.slice(0, 60)}...` : o.description}
              </option>
            ))}
          </Select>
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
